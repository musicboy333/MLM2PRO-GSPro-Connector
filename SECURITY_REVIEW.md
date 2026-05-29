# Security & Code Quality Review
**Date:** 2025-10-16
**Repository:** MLM2PRO-GSPro-Connector

---

## CRITICAL SECURITY ISSUES

### 1. ✅ Command Injection Vulnerability (HIGH RISK) - FIXED
- **Status:** Fixed in commit 8fe6dc1
- **Original Location:** `src/device_putting_exputt.py:33`, `src/PuttingForm.py:156`
- **Issue:** Used `shell=True` with `subprocess.run()` which could allow command injection
- **Original Code:** `subprocess.run('start microsoft.windows.camera:', shell=True)`
- **Fix Applied:** Replaced with `os.startfile('microsoft.windows.camera:')`
- **Impact:** Eliminated potential arbitrary command execution vulnerability

### 2. Hardcoded Encryption Keys (HIGH RISK)
- **Location:** `src/bluetooth/mlm2pro_encryption.py:8-9`
- **Issue:** Hardcoded encryption key and IV in source code
- **Code:**
  ```python
  self.iv_parameter = bytes([109, 46, 82, 19, ...])
  self.predeterminedKey = bytes([26, 24, 1, 38, ...])
  ```
- **Impact:** Anyone with access to code can decrypt communications
- **Note:** These appear to be protocol-specific for MLM2PRO device communication
- **Recommendation:** Document that these are part of the MLM2PRO protocol specification

### 3. Hardcoded API Secret (HIGH RISK)
- **Location:** `src/settings.py:96`
- **Issue:** Hardcoded secret key stored in settings file
- **Code:** `"secret": "b78d7771e5fa9a0fdb59e818bf5ff557d98e3775..."`
- **Impact:** Credentials exposed in version control
- **Fix:** Move to environment variables or secure credential storage

### 4. Sensitive Data Logging (MEDIUM RISK)
- **Location:** `src/bluetooth/mlm2pro_web_api.py:16-17`
- **Issue:** Logs secret keys in debug mode
- **Code:** `print(f"UserId: {user_id}, Secret Key: {self.secret_key}, Secret Value: {self.secret_value}")`
- **Impact:** Secrets leak into log files
- **Fix:** Remove or redact sensitive data from logs

---

## CODE QUALITY ISSUES

### 5. Bare Exception Handlers (MEDIUM PRIORITY)
- **Locations:**
  - `src/ball_data.py:278, 401`
  - `src/ctype_screenshot.py:231, 241, 250, 258`
  - `src/PuttingForm.py:136, 155`
  - `src/screenshot_base.py:153`
- **Issue:** Using `except:` catches all exceptions including system exits
- **Impact:** Hides bugs, makes debugging difficult, can mask critical errors
- **Fix:** Catch specific exception types (e.g., `except Exception:` or more specific)

### 6. ✅ Socket Timeout Issues (MEDIUM PRIORITY) - FIXED
- **Status:** Fixed on branch `fix/gspro-connection-stability`
- **Location:** `src/gspro_connect.py`
- **Issue:** Socket timeout set to only 2 seconds, and `connect()` had no timeout
- **Fix Applied:** Operational timeout raised to 7s (`socket_timeout`) and a 5s
  `connect_timeout` added so a bad IP/port can no longer hang the worker for the
  OS default (~20s+). Both are class constants, easy to make user-configurable later.

### 7. ✅ Thread Safety Concerns (MEDIUM PRIORITY) - FIXED
- **Status:** Fixed on branch `fix/gspro-connection-stability`
- **Locations:** `src/gspro_connection.py`, `src/RoisForm.py`, `src/RoisExPuttForm.py`
- **Issue:** `self.thread.started.connect(self.worker.run())` ran the blocking socket
  connect on the GUI thread and connected `None` as the slot.
- **Fix Applied:** Changed to `connect(self.worker.run)` (no parens) in all three
  places. The connection worker is now rebuilt on each connect attempt so reconnects
  also run off the GUI thread.

### 8. ✅ Resource Cleanup Issues (MEDIUM PRIORITY) - FIXED
- **Status:** Fixed on branch `fix/gspro-connection-stability`
- **Location:** `src/gspro_connect.py`
- **Issue:** Socket may not close if exception occurs
- **Fix Applied:** `terminate_session()` now closes under the lock inside try/finally,
  swallows `OSError`, and nulls `self._socket` so it is idempotent and re-connectable.

### 9. ✅ JSON Deserialization Without Validation (LOW-MEDIUM RISK) - PARTIALLY FIXED
- **Status:** `worker_gspro_messages.py` fixed on branch `fix/gspro-connection-stability`
- **Locations:**
  - `src/device_launch_monitor_relay_server.py:41` (still raw, forwards bytes only)
  - `src/worker_gspro_messages.py:51` ✅ FIXED
  - `src/bluetooth/mlm2pro_device.py:276` (not yet reviewed)
- **Fix Applied:** `WorkerGSProMessages` now buffers partial reads and parses with
  `json.JSONDecoder().raw_decode`, so a message split across TCP reads is reassembled
  instead of raising and disconnecting. Messages missing a `Code` field are skipped
  instead of crashing, and an oversized unparseable buffer is discarded.

---

## CONNECTION STABILITY FIXES (branch `fix/gspro-connection-stability`)

These address the recurring "have to reset the program" symptom.

### S1. Shared socket race between threads (ROOT CAUSE) - FIXED
- **Location:** `src/gspro_connect.py`
- **Issue:** The single GSPro TCP socket is read by three threads (shot sender,
  message poller, relay server) with no synchronisation, so one thread could consume
  the bytes another was waiting for — producing spurious timeouts that tore down the
  connection and forced a manual reconnect.
- **Fix Applied:** Added a `threading.Lock` in `GSProConnect`; all of `send_msg`,
  `check_for_message`, `init_socket`, and `terminate_session` now serialise socket
  access through it.

### S2. Connect button stuck disabled after a failed connect - FIXED
- **Location:** `src/gspro_connection.py`
- **Issue:** `__in_progress` disabled the Connect button; if the connect failed,
  `disconnect_from_gspro()` was gated by `if self.connected:` (still False), so the
  button was never re-enabled and the status stuck on "Connecting..." — only an app
  restart recovered it.
- **Fix Applied:** `disconnect_from_gspro()` always restores the UI and tears down the
  socket; it only emits `disconnected_from_gspro` when a real connection existed.

### S3. 100% CPU spin when GSPro closes the connection - FIXED
- **Location:** `src/gspro_connect.py` `check_for_message`
- **Issue:** A closed socket reads as "readable" and `recv` returns 0 bytes endlessly;
  the old `while read_socket` loop never appended anything and never exited, pinning a
  CPU core.
- **Fix Applied:** A 0-byte read now raises `GSProConnectionGSProClosedConnection`,
  which the message worker turns into a clean disconnect.

### 10. Infinite Loop Potential (LOW PRIORITY)
- **Location:** `src/appdata.py:29-30`
- **Issue:** File lock uses busy-wait loop
- **Code:**
  ```python
  while os.path.exists(lock_path):
      time.sleep(1)
  ```
- **Impact:** Could hang indefinitely if lock file isn't removed
- **Fix:** Add timeout mechanism (e.g., max 60 seconds)

### 11. Path Traversal Risk (LOW PRIORITY)
- **Location:** `src/device_launch_monitor_relay_server_base.py:72`
- **Issue:** File path constructed from current directory without validation
- **Code:** `path = f"{os.getcwd()}{self.launch_monitor_app}"`
- **Impact:** Could load arbitrary executables if path is manipulated
- **Fix:** Validate and sanitize paths using `os.path.abspath()` and path checks

### 12. Deprecated String Formatting (LOW PRIORITY)
- **Location:** Throughout codebase
- **Issue:** Inconsistent string formatting methods
- **Impact:** Code maintainability
- **Fix:** Standardize on f-strings

---

## BUGS & POTENTIAL ISSUES

### 13. Typo in Variable Name
- **Location:** `src/settings.py:39`
- **Issue:** Variable named `grspo_window_name` should be `gspro_window_name`
- **Impact:** Confusing, potential bugs if both are used
- **Fix:** Rename for consistency

### 14. Requirements File Encoding Issue
- **Location:** `requirements.txt:1-27`
- **Issue:** File appears to have unusual encoding with extra spaces between characters
- **Impact:** May cause pip install failures
- **Fix:** Re-save with proper UTF-8 encoding

### 15. Missing Error Handling for File Operations
- **Location:** `src/settings_base.py:42-44`
- **Issue:** File write operations without error handling
- **Impact:** Data loss if disk full or permissions issue
- **Fix:** Add try/except with proper error messages

---

## RECOMMENDATIONS SUMMARY

### Priority 1 (Fix Immediately)
1. ✅ ~~Remove `shell=True` from subprocess calls~~ - FIXED
2. Remove or redact secret logging in `mlm2pro_web_api.py`
3. Fix bare exception handlers in critical paths
4. Fix `thread.started.connect` issue in `gspro_connection.py`

### Priority 2 (Fix Soon)
5. Add proper resource cleanup (try/finally for sockets)
6. Validate JSON before deserialization
7. Add timeout to file lock mechanism
8. Fix requirements.txt encoding
9. Move hardcoded API secret to environment variables

### Priority 3 (Technical Debt)
10. Document hardcoded encryption keys (if they're protocol-specific)
11. Standardize error handling patterns
12. Add path validation
13. Fix variable naming typo (`grspo_window_name`)
14. Increase socket timeout or make it configurable
15. Standardize string formatting

---

## Notes
- This is a 3rd party fork of the original MLM2PRO-GSPro-Connector
- Changes are being kept local for now
- Consider creating a branch if planning to submit fixes to upstream

## Review Process
- Initial review completed: 2025-10-16
- First fix applied: Command injection vulnerability (commit 8fe6dc1)
