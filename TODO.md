# TODO

Outstanding work for this fork. See `CHANGELOG.md` for what's already done and
`SECURITY_REVIEW.md` for the full security/quality review.

## Validate (highest priority)
- [ ] **Confirm the course-load freeze is gone** against real GSPro + Garmin R10.
      Expect status to flip to "Reconnecting…" then back to "Connected" on a
      course load instead of freezing. If it sits on "Reconnecting…" forever,
      GSPro's API isn't recovering on its own — investigate that separately.
- [ ] Play several full rounds to confirm no more "have to reset" events.

## Connection architecture (nice to have)
- [ ] Single reader thread for the GSPro socket that dispatches by message code
      (200 ack vs 201 player/club), so shot acks and async messages can't be read
      by the "wrong" consumer. The lock makes the current code correct, but this
      removes the edge case where a club-selection update is occasionally missed.
- [ ] Make socket timeouts (connect 5s / recv 7s) and the 3s reconnect interval
      user-configurable in settings.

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
- [ ] Remove the stray untracked `nul` file in the repo root.
- [ ] Remove dead code: unused `TesserocrCVImage` and `__club_selecion_error`.
