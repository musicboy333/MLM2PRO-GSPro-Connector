# Changelog

All notable changes to this fork are documented here.

This is a local fork of the MLM2PRO-GSPro-Connector. Entries below are on the
branch `fix/gspro-connection-stability` and are **not yet released or pushed
upstream**.

## [Unreleased] — branch `fix/gspro-connection-stability`

Focus: eliminate the recurring "have to reset the connector" problem, and make
the app buildable from a clean clone.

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
