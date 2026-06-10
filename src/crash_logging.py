import datetime
import faulthandler
import logging
import os
import threading
import traceback

# Kept at module scope so the file object lives for the whole process. faulthandler
# writes the native fault traceback directly to this handle when the process is
# crashing, so it must stay open (and must not go through the buffered logging stack).
_crash_file = None


def install_crash_logging(log_dir):
    """Capture crashes that the normal file logger never sees.

    The app is built with PyInstaller ``-w`` (no console), so Python's stderr is
    discarded. Two whole classes of failure therefore vanish:

      * native access violations (0xC0000005) inside a C extension such as the
        bleak/WinRT BLE stack or the sockets, which kill the process before any
        Python handler runs, and
      * unhandled Python exceptions raised inside Qt slots / worker threads, whose
        traceback PySide6 prints to the now-discarded stderr before aborting.

    We append everything to ``crash.log`` in the log directory. Unlike the normal
    session log (which MainWindow deletes on every launch), this file is never
    truncated, so the trace survives the restart that follows a crash.
    """
    global _crash_file
    try:
        os.makedirs(log_dir, exist_ok=True)
        crash_path = os.path.join(log_dir, 'crash.log')
        # Line-buffered append so a partial write still reaches disk before the
        # process dies. faulthandler needs a real, persistent file handle.
        _crash_file = open(crash_path, 'a', buffering=1, encoding='utf-8')
        _crash_file.write(
            f"\n===== crash logging started {datetime.datetime.now():%Y-%m-%d %H:%M:%S} "
            f"(pid {os.getpid()}) =====\n")
        _crash_file.flush()

        # Native faults (SIGSEGV/SIGABRT/etc). Dumps the Python stack of every
        # thread at the moment of the fault, which is what we need to see which
        # thread/call site triggers the access violation.
        faulthandler.enable(file=_crash_file, all_threads=True)
    except Exception:
        # Instrumentation must never prevent the app from starting.
        logging.exception('Failed to set up crash logging')
        return

    def _write_crash(header, text):
        stamp = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}"
        block = f"\n===== {header} {stamp} =====\n{text}\n"
        try:
            _crash_file.write(block)
            _crash_file.flush()
        except Exception:
            pass
        # Also try the normal logger so it lands in the session log if logging is up.
        logging.critical('%s\n%s', header, text)

    def _excepthook(exc_type, exc_value, exc_tb):
        _write_crash(
            'UNHANDLED EXCEPTION (main thread)',
            ''.join(traceback.format_exception(exc_type, exc_value, exc_tb)))

    def _thread_excepthook(args):
        _write_crash(
            f'UNHANDLED EXCEPTION (thread {args.thread.name if args.thread else "?"})',
            ''.join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback)))

    import sys
    sys.excepthook = _excepthook
    # threading.excepthook exists on 3.8+; the build uses 3.12.
    threading.excepthook = _thread_excepthook

    logging.debug('Crash logging installed -> %s', crash_path)
