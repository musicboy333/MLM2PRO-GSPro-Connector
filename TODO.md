# TODO

Outstanding work for this fork. See `CHANGELOG.md` for what's already done and
`SECURITY_REVIEW.md` for the full security/quality review.

## Validate (highest priority)
- [ ] **Confirm the shared-socket lock fix holds** against real GSPro + Garmin
      R10 over several full rounds — no more spurious timeouts / "have to reset"
      events. This is the real fix; auto-reconnect was reverted (see CHANGELOG).
- [ ] When the connection does drop, confirm the **error dialog appears** (so it
      can be screenshotted) and that the user's manual recovery still works:
      shut down connector → reset API Connect in GSPro → relaunch → connect LM →
      webcam → connect GSPro.
- [ ] **Turn on "keep log history"** in settings before the next session. The app
      deletes `mlm2pro-gspro-connect.log` on every launch (`MainWindow.__setup_logging`
      unlinks it unless history is enabled), so a crash that forces a restart wipes
      its own log. History mode timestamps each file and preserves it.

## Native crash ("has stopped working")

There were **two** distinct native crashes sharing one symptom. The first is
fixed and validated; the second is still open.

### Crash A — off-main-thread GUI writes — FIXED AND VALIDATED (2026-08-02)
- [x] Crash logging + `faulthandler` + WER minidump analysis (`tools/analyze_dump.py`).
- [x] Ruled out, in order: the PySide6 6.7.3 → 6.11.1 upgrade (only changed the
      signature), plain `QueuedConnection` (06-16), and `super().__init__()`
      (07-12) — each necessary or harmless, none sufficient.
- [x] **Root cause:** PySide6 6.11.1 silently dispatches a `QueuedConnection`
      slot on the *sender's* thread when the slot is a name-mangled `__` bound
      method. Bisected with a standalone `QThread` repro.
- [x] **Fixed** by renaming those slots to single underscore (commit `f0c877c`).
- [x] **Validated on hardware 2026-08-02:** 1,047 THREAD-CHECK calls across six
      sessions, all `on_gui_thread=True`; signature absent from all dumps.
- [ ] Once Crash B is closed too, strip the THREAD-CHECK diagnostic from
      `device_launch_monitor_bluetooth_base.py`.

### Crash B — access violation inside Qt6Bluetooth.dll — OPEN
Present since 2026-06-09; was masked by Crash A. Five crashes on 2026-08-02
(pids 25328/23520/12540/25492/31404), **all five dumps identical**:
`EXCEPTION_ACCESS_VIOLATION` at `KERNELBASE.dll +0xc1ada`, raised from
`Qt6Bluetooth.dll +0x39627` / `+0xcb8cc`; `faulthandler` reports **no
`Current thread`**, i.e. a native thread with no Python frames. Four of the
five session logs end mid-BLE traffic.

- [ ] **Leading theory — split thread affinity in the Qt Bluetooth object graph.**
      `BluetoothDeviceBase.__init__` moves the *device* QObject to a BLE thread,
      but the Qt objects it owns stay on main: `connect_device()` is called from
      the main thread (`device_launch_monitor_bluetooth_r10.py`), so
      `QLowEnergyController.createCentral()` and `_heartbeat_timer` get main
      affinity, and the three `BluetoothDeviceService` wrappers are constructed
      parentless in `R10Device.__init__` *before* the `moveToThread`, so they are
      never moved. Every signal between them is then cross-thread and
      auto-resolves to Queued, which runs the *work* on the BLE thread against
      *objects* owned by main:
      - `_heartbeat_timer.timeout` → `_heartbeat` ⇒ `writeCharacteristic` on a
        main-affine service from the BLE thread;
      - `discoveryFinished` → `__connect_to_services` ⇒ `createServiceObject()`
        on a main-affine controller from the BLE thread;
      - `characteristicChanged` → `_interface_handler` ⇒ BLE writes issued from
        the BLE thread.
      `QLowEnergyController`/`QLowEnergyService` are not thread-safe, so this is
      unsynchronised concurrent access to Qt's WinRT BLE internals. Not yet
      proven by a fix.
- [x] **Fix applied 2026-08-03 (commit `a5e5c1d`):** dropped the `moveToThread` in
      `bluetooth_device_base.py` so the device is main-affine like the four Qt
      objects it owns — aligning the one object that was out of place rather than
      moving the four. `QLowEnergyController` is fully async so nothing blocks the
      UI, and shot sending already hops to `send_shot_worker` on its own thread.
      Verified: no sleeps or blocking waits anywhere in `src/bluetooth/`.
- [ ] **VALIDATE over a real round.** Success = every `[BLE-AFFINITY]` line in the
      session log reports `same_as_gui=True`, **and** zero new dumps in
      `%LOCALAPPDATA%\CrashDumps`. If it still crashes, rerun
      `tools/analyze_dump.py` on the newest dump and check whether the faulting
      module is still `Qt6Bluetooth.dll`.
- [ ] Watch for regressions from running BLE on the GUI thread: UI responsiveness
      during shots, and that the mid-round BLE auto-reconnect still works (a
      device-side drop should rescan and recover in ~15 s, as on 06-13).
- [ ] **Secondary suspect:** `BluetoothDeviceRssiScanner` runs a full
      `QBluetoothDeviceDiscoveryAgent` scan **every 5 s** on the main thread for
      the whole session, concurrent with the live connection. Cheap to disable as
      an experiment — it only paints the RSSI label. Note `__update_rssi` logs
      only when the value *changes*, so scan activity is invisible in the logs and
      could not be correlated with the crash times; consider logging each scan.

## Connection architecture (nice to have)
- [ ] Single reader thread for the GSPro socket that dispatches by message code
      (200 ack vs 201 player/club), so shot acks and async messages can't be read
      by the "wrong" consumer. The lock makes the current code correct, but this
      removes the edge case where a club-selection update is occasionally missed.
- [ ] Make socket timeouts (connect 5s / recv 7s) user-configurable in settings.

## Remaining items from SECURITY_REVIEW.md
- [ ] Redact secret logging in `mlm2pro_web_api.py` (review #4).
- [ ] Move the hardcoded API secret out of `settings.py` (review #3).
- [ ] Replace bare `except:` handlers with specific exceptions (review #5).
- [ ] Validate JSON before `json.loads` in `device_launch_monitor_relay_server.py`
      and `bluetooth/mlm2pro_device.py` (review #9 — message worker already done).
- [ ] Add error handling around file writes in `settings_base.py` (review #15).
- [ ] Fix the `grspo_window_name` typo -> `gspro_window_name` (review #13).
- [ ] Add a timeout to the busy-wait file lock in `appdata.py` (review #10).

## Housekeeping
- [ ] Decide whether to contribute these fixes upstream (open a PR to
      springbok/MLM2PRO-GSPro-Connector) or keep them local.
- [ ] Remove dead code: unused `TesserocrCVImage` and `__club_selecion_error`.
