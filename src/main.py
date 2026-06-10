import sys
from PySide6 import QtWidgets
from src.appdata import AppDataPaths
from src.crash_logging import install_crash_logging
from src.MainWindow import MainWindow
from src.get_mutex import GetMutex


def main():
    # Install crash logging before anything else so native faults (e.g. the
    # KERNELBASE 0xC0000005 access violations seen in the BLE/socket path) and
    # unhandled worker-thread exceptions are captured to appdata/logs/crash.log,
    # which the windowed (-w) build would otherwise discard with stderr.
    app_paths = AppDataPaths('mlm2pro-gspro-connect')
    app_paths.setup()
    install_crash_logging(app_paths.logs_path)

    mutex = GetMutex()
    if (app := mutex).IsRunning():
        print("Application is already running")
        sys.exit()

    app = QtWidgets.QApplication(sys.argv)

    window = MainWindow(app)
    window.show()

    app.exec()