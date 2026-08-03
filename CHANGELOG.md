# Changelog

All notable changes to this fork are documented here.

This is a local fork of the MLM2PRO-GSPro-Connector. Entries below are on the
branch `fix/gspro-connection-stability` and are **not yet released or pushed
upstream**.

## [Unreleased] — branch `fix/gspro-connection-stability`

Focus: eliminate the recurring "have to reset the connector" problem, and make
the app buildable from a clean clone.

### Fixed — access violations inside Qt6Bluetooth.dll: split thread affinity (NOT yet field-validated)
- A separate, older native crash from the GUI-thread one below, present since
  2026-06-09 and masked by it. Five crashes on 2026-08-02, **all five dumps
  identical**: `EXCEPTION_ACCESS_VIOLATION` at `KERNELBASE.dll +0xc1ada` raised
  from `Qt6Bluetooth.dll +0x39627` / `+0xcb8cc`, with `faulthandler` reporting
  **no `Current thread`** — a native thread with no Python frames. Four of the
  five session logs end mid-BLE traffic.
- **Root cause:** `BluetoothDeviceBase.__init__` moved itself to its own
  `QThread`, but that moved **only that QObject**. `connect_device()` is called
  from the main thread, so the `QLowEnergyController` and the heartbeat timer
  were created there with main affinity, and the three `BluetoothDeviceService`
  wrappers are constructed parentless in `R10Device.__init__` *before* the move,
  so they were never moved either. Every signal between them was then
  cross-thread and auto-resolved to a queued connection, which ran the *work* on
  the BLE thread against *objects* owned by main — `writeCharacteristic` on a
  main-affine service, `createServiceObject()` on a main-affine controller, and
  BLE writes from the notification handler. `QLowEnergyController` and
  `QLowEnergyService` are not thread-safe, so this was unsynchronised concurrent
  access to Qt's WinRT BLE internals.
- **Fix:** drop the `moveToThread` so the device is main-affine like the four Qt
  objects it owns — aligning the one object that was out of place rather than
  moving the four. Nothing in the bluetooth package blocks (no sleeps or waits)
  and `QLowEnergyController` is fully asynchronous, so the GUI thread is not held
  up; shot sending already hops to `send_shot_worker` on its own thread.
- Adds a `BLE-AFFINITY` diagnostic logging each object's owning thread once per
  connect. Success on the next round = every line reports `same_as_gui=True` and
  no new dumps in `%LOCALAPPDATA%\CrashDumps`.

### Fixed — cross-thread GUI access, ACTUAL root cause: name-mangled slots defeat QueuedConnection (supersedes the two sections below)
- The `QueuedConnection` change below was necessary but **could never work on its
  own**, and neither could the `super().__init__()` fix: after both were applied
  the crash still recurred (2026-06-30, 07-12, 07-21) with the same
  access-violation-inside-`__launch_monitor_event` signature, and the THREAD-CHECK
  diagnostic logged **every** GUI-slot call as `on_gui_thread=False`.
- **Root cause:** PySide6 6.11.1 fails to bind the receiver's thread affinity for
  a `QueuedConnection` whose slot is a **name-mangled (`__`-prefixed) bound
  method**, and silently dispatches the slot on the **sender's** thread instead —
  here the BLE worker thread. Every crashing slot was `__`-mangled, so the widget
  writes ran off the main thread no matter how correctly the connection and the
  receiver were set up. Proven with a faithful standalone `QThread` repro that
  bisected to the single variable of the slot **name**: `__name` dispatches on the
  sender's thread, `_name` and public names dispatch on the receiver's.
- **Fix:** rename the five cross-thread device-signal slots in
  `src/device_launch_monitor_bluetooth_base.py` from `__X` to `_X` (both the
  `def` and the `.connect()` target), plus MLM2PRO's `__token_expiry_status`,
  which also gains an explicit `QueuedConnection`.
- Note: `QMetaObject.invokeMethod` is not an alternative here — in PySide6 6.11.1
  it does not accept a Python callable, only a `member` string.
- **Validated 2026-08-02** on real hardware: **1,047 THREAD-CHECK calls across six
  sessions, every one `on_gui_thread=True`** (previously 560/560 `False`), and the
  `_launch_monitor_event`/`_update_battery` frame is **absent from all crash
  dumps**. This class of crash is resolved.
- **Not the whole story.** That same round still crashed 5 times, but with a
  different, older signature: an access violation raised from `Qt6Bluetooth.dll`
  on a native thread with **no Python frames** (`faulthandler` reports no
  `Current thread`). That is the original 2026-06-09 crash, which had been masked
  by the louder GUI-thread bug and is **still open** — see TODO.md.

### Fixed — QObject initialisation in `DeviceBase`
- `src/device_base.py` called `super(QObject, self).__init__()`, which resolves to
  the class *after* `QObject` in the MRO (`object`) and therefore **skipped
  `QObject.__init__` entirely**, leaving every device controller uninitialised
  with no valid thread affinity. Now `super().__init__()`.
- This was initially believed to be the crash fix; a subsequent round disproved
  that (see above). It is kept because it is strictly correct, and correct
  affinity is a precondition for the rename fix above to do its job.

### Fixed — native crash: cross-thread GUI access (supersedes the PySide6-upgrade theory below)
- The PySide6 6.7.3 → 6.11.1 upgrade did **not** eliminate the native crash — it
  only changed its signature. A round on 2026-06-16 (all on the post-upgrade
  build) crashed **3 times** in ~25 minutes. `tools/analyze_dump.py` on the three
  WER dumps showed the fault had **moved from `Qt6Bluetooth.dll` to `Qt6Core.dll`**
  (two access violations) plus one **`0xC0000374` STATUS_HEAP_CORRUPTION** in
  `ntdll` — the classic signature of memory corruption, not a Python error.
- **Root cause:** the R10 device `QObject` is moved to its own `QThread`
  (`bluetooth_device_base.py`), so BLE notifications and signal `emit`s run on
  that worker thread. `_setup_device_signals` connected `launch_monitor_event`
  and `update_battery` to slots that call `QLabel.setText`/`setStyleSheet`. The
  `faulthandler` stacks show those widget calls executing **inline on the BLE
  worker thread** (as children of `emit`), i.e. Qt GUI mutated off the main
  thread — undefined behaviour, and the direct cause of the heap corruption.
  PySide 6.11.1's signal-wrapper change resolved these auto-connections to
  `DirectConnection`, which is why the crash got worse after the upgrade.
- **Fix:** force `Qt.ConnectionType.QueuedConnection` on the five GUI-touching
  device signals (status_update, error, connected, update_battery,
  launch_monitor_event) in `src/device_launch_monitor_bluetooth_base.py`, so Qt
  marshals every UI update onto the main thread's event loop. The scanners are
  unaffected (they live on the main thread).
- **Validated 2026-06-20:** a full ~2.5-hour round (19:11–21:49) on the fixed
  build with **zero crashes** — no new WER dumps, no `crash.log` faults (the
  faulthandler armed at launch and never fired), no BLE drops, clean shutdown.
  The same build crashed 3 times in 25 minutes before the fix.

### Fixed — connection stability (the resets)
- **Shared-socket race (root cause).** The single GSPro TCP socket was read by
  three threads (shot sender, message poller, R10 relay server) with no
  synchronisation, so threads consumed each other's bytes and produced spurious
  timeouts that tore down the connection. All socket access is now serialised
  through a lock in `GSProConnect`.
- **Stuck "Connecting…" state.** A failed initial connect left the Connect button
  disabled forever (forcing an app restart); the UI is now always restored.
- **100% CPU spin** when GSPro closed the connection (a closed socket reads as
  endlessly "readable") — now turned into a clean disconnect/reconnect.
- **Partial-JSON crash.** Messages split across TCP reads crashed the message
  worker and dropped the connection; reads are now buffered and parsed with
  `json.JSONDecoder().raw_decode`, reassembling split messages.
- **Blocking connect on the GUI thread.** `thread.started.connect(self.worker.run())`
  (called, not referenced) ran the blocking socket connect on the GUI thread and
  connected `None` as the slot. Fixed here and in `RoisForm` / `RoisExPuttForm`.
- Socket recv timeout raised from 2s to 7s and a 5s connect timeout added;
  `terminate_session()` made idempotent with proper cleanup.

### Reverted — automatic reconnect (was commit `1a211e3`)
- An earlier attempt replaced the modal connection-error dialogs with a silent
  auto-reconnect that retried the socket every 3s. **This was reverted.** Field
  testing showed the premise was wrong: when GSPro drops the API connection it
  does **not** recover on its own — the API Connect interface must be **manually
  reset inside GSPro** before any reconnect can succeed. The silent loop could
  therefore never recover, and it removed the dialog that tells the user to do
  the reset, so the app appeared "connected" while silently failing to send
  shots. The actionable error dialogs ("Start/restart API Connect from GSPro,
  press Connect to reconnect") are restored. The shared-socket lock fix above —
  the actual root cause of the resets — is kept.

### Fixed — native crash root cause identified: Qt Bluetooth (PySide6 upgraded)
- With crash logging deployed (see below), the 2026-06-09 round captured the
  native crash twice. `faulthandler` showed **no Python thread faulting** — the
  access violation occurs on a pure native thread. Analysis of the Windows
  WER minidumps (`%LOCALAPPDATA%\CrashDumps`, `tools/analyze_dump.py`) shows
  the identical faulting stack in **all four dumps across 2026-06-01/06/09**:
  an exception raised from **`Qt6Bluetooth.dll`** (frames `+0x37637` /
  `+0xc6548`) on a WinRT Bluetooth callback thread — a bug inside Qt 6.7.3's
  Windows BLE backend used to talk to the Garmin R10, not in this app's code.
- **PySide6/shiboken6 upgraded 6.7.3 → 6.11.1** to pick up two years of Qt
  Bluetooth WinRT fixes. App start, GUI, and all Bluetooth module imports
  verified against 6.11.1.
- Side discovery from the same incident: when the crash dialog is up, the
  app's other threads keep running for ~40s (a putt sent during the crash
  window still reached GSPro), and the "Microsoft .NET Framework" unhandled
  exception dialog + 64 duplicated putts seen in GSPro were **downstream
  effects in GSPro Connect** after our process died — the connector log shows
  every putt was sent exactly once.
- Added `tools/analyze_dump.py` (parses WER minidumps; maps the faulting
  thread's stack to modules) for future native-crash triage.

### Fixed — R10 won't connect after the PySide6 upgrade (regression)
- The 6.11.1 upgrade above fixed the native crash but broke R10 connection at
  service setup. PySide6 6.11.1 made signal `.connect()` stricter: passing a
  `None` slot now raises `TypeError: Expected signal or callable, got "NoneType"`
  (6.7.3 silently tolerated it). `BluetoothDeviceService.connect_to_service`
  connected `characteristicChanged` to `self._notification_handler`
  unconditionally, but the R10's read-only Device Information service (`180a`,
  the first service connected) is created with `notification_handler=None`. So
  every connect attempt died immediately on the main thread, the device closed
  the link (`RemoteHostClosedError`), and the app looped scan→connect→crash.
- Fix: only connect `characteristicChanged` when a notification handler exists,
  mirroring the existing guard for the read handler. One-line change in
  `src/bluetooth/bluetooth_device_service.py`.

### Added — crash diagnostics (native "has stopped working" crash)
- Field testing surfaced a separate failure from the connection resets: the app
  dies with a Windows "MLM2Pro-GSPro-Connector.exe has stopped working" dialog,
  leaving the session log ending abruptly mid-stream with no Python error. The
  Windows Application event log identifies it as a native access violation
  (`KERNELBASE.dll`, `0xC0000005`, identical fault offset across occurrences) —
  i.e. a fault in a C extension (bleak/WinRT BLE or sockets), not a Python
  exception. The windowed (`-w`) build discards stderr, so the trace was lost.
- **New `src/crash_logging.py`**, installed first thing in `main()`. It enables
  `faulthandler` (dumps the Python stack of every thread on a native fault) and
  installs `sys.excepthook` / `threading.excepthook`, all writing to
  `appdata/logs/crash.log`. That file is opened in **append** mode and is never
  truncated on launch (unlike the session log), so the trace survives the restart
  that follows a crash. Purely additive — no existing code path is changed.

### Fixed — buildable from a clean clone
- **`tesserocr` is now optional.** It is only used by screenshot/OCR-based
  monitors (not the Garmin R10). The hard import previously prevented the app
  from starting/building without it. OCR now fails with a clear message only if
  actually used.
- **Missing private `mlm2pro_secret`.** This gitignored maintainer-only module
  is absent from public clones and crashed startup; it is now imported optionally
  with a fallback that errors only if MLM2PRO auth is attempted.
- **`requirements.txt`** re-saved as UTF-8 (was UTF-16, which can break `pip`) and
  the broken local-path `tesserocr` pin removed (documented as optional).

### Documentation
- `SECURITY_REVIEW.md` updated to reflect the fixes (items 6–9 + new stability
  section S1–S3).
- Added this `CHANGELOG.md` and `TODO.md`.

### Notes
- Built with PyInstaller (`--onefile -w`) against a Python 3.12 venv.
- Not validated against live GSPro/R10 hardware in development; the
  connection-stability fixes are validated by unit-level checks and app launch.
