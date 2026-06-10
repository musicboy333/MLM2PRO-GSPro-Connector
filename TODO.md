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

## Native crash ("has stopped working") — ROOT CAUSE FOUND, FIX DEPLOYED FOR TEST
- [x] Reproduced with crash logging enabled (2026-06-09, two crashes captured).
      `faulthandler` showed no Python thread faulting → native thread.
- [x] WER minidumps in `%LOCALAPPDATA%\CrashDumps` analyzed with the new
      `tools/analyze_dump.py`: all four dumps (06-01, 06-06, 06-09 x2) fault at
      the identical spot inside **Qt6Bluetooth.dll** (Qt 6.7.3 WinRT BLE backend)
      — a Qt library bug, not app code.
- [x] **PySide6 upgraded 6.7.3 → 6.11.1** (two years of Qt Bluetooth fixes);
      requirements.txt updated; app launch + Bluetooth imports verified; exe rebuilt.
- [ ] **Validate over real rounds**: no more "has stopped working" crashes on the
      6.11.1 build. If it still crashes, rerun `tools/analyze_dump.py` on the new
      dump — the offsets will differ on the new Qt; if Qt6Bluetooth still faults,
      escalate: try Qt's `darwin`-style workaround of serialising BLE polls, or
      report upstream to Qt with the dump.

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
