import logging
import os

from PySide6.QtCore import QThread, Signal, QObject, QTimer
from PySide6.QtWidgets import QMessageBox
from src.ctype_screenshot import ScreenMirrorWindow
from src.gspro_connect import GSProConnect
from src.worker_gspro_messages import WorkerGSProMessages
from src.worker_gspro_start import WorkerGSProStart
from src.worker_gspro import WorkerGspro
from src.log_message import LogMessageSystems, LogMessageTypes
from src.worker_thread import WorkerThread
from PySide6.QtCore import QProcess


class GSProConnection(QObject):

    connected_to_gspro = Signal()
    disconnected_from_gspro = Signal()
    club_selected = Signal(object)
    gspro_message = Signal(object)

    def __init__(self, main_window):
        super(GSProConnection, self).__init__()
        self.main_window = main_window
        self.current_club = None
        self.worker = None
        self.thread = None
        self.gspro_messages_thread = None
        self.gspro_messages_worker = None
        self.send_shot_thread = None
        self.send_shot_worker = None
        self.gspro_start_worker = None
        self.gspro_start_thread = None
        self.connected = False
        # Connection-state flags driving automatic reconnect. GSPro drops the API
        # socket during events like loading a new course; rather than popping a
        # blocking dialog (which hides behind fullscreen GSPro and freezes the app),
        # we reconnect automatically until GSPro is back or the user cancels.
        self.connecting = False        # a connect attempt is currently in flight
        self.reconnecting = False      # an automatic reconnect cycle is active
        self.user_disconnect = False   # user pressed Disconnect; do not auto-reconnect
        self.reconnect_timer = QTimer(self)
        self.reconnect_timer.setInterval(3000)
        self.reconnect_timer.timeout.connect(self.__attempt_reconnect)
        self.settings = main_window.settings
        self.gspro_connect = GSProConnect(
            self.settings.device_id,
            self.settings.units,
            self.settings.api_version
        )
        self.__gspro_disconnected()
        self.__setup_send_shot_thread()
        self.__setup_gspro_messages_thread()

    def __gspro_disconnected(self):
        self.main_window.gspro_connect_button.setEnabled(True)
        self.main_window.log_message(LogMessageTypes.ALL, LogMessageSystems.GSPRO_CONNECT, 'Disconnected from GSPro')
        self.main_window.gspro_connect_button.setText('Connect')
        self.main_window.gspro_status_label.setText('Not Connected')
        self.main_window.gspro_status_label.setStyleSheet(f"QLabel {{ background-color : red; color : white; }}")

    def __setup_send_shot_thread(self):
        self.send_shot_thread = QThread()
        self.send_shot_worker = WorkerGspro(self.gspro_connect)
        self.send_shot_worker.moveToThread(self.send_shot_thread)
        self.send_shot_worker.started.connect(self.__sending_shot)
        self.send_shot_worker.sent.connect(self.main_window.shot_sent)
        self.send_shot_worker.error.connect(self.__send_shot_error)
        self.send_shot_thread.started.connect(self.send_shot_worker.run)
        self.send_shot_thread.start()

    def __setup_gspro_messages_thread(self):
        self.gspro_messages_thread = QThread()
        self.gspro_messages_worker = WorkerGSProMessages(self.gspro_connect)
        self.gspro_messages_worker.moveToThread(self.gspro_messages_thread)
        self.gspro_messages_worker.club_selected.connect(self.__club_selected)
        self.gspro_messages_worker.error.connect(self.__gspro_messages_error)
        self.gspro_messages_worker.gspro_message.connect(self.__gspro_message)
        self.gspro_messages_thread.started.connect(self.gspro_messages_worker.run)
        self.gspro_messages_thread.start()

    def __gspro_message(self, message):
        self.gspro_message.emit(message)

    def __setup_connection_thread(self):
        # The connection worker is single-shot (it runs init_socket once), so tear
        # down any previous instance and build a fresh one on every connect attempt.
        self.__shutdown_connection_thread()
        self.thread = QThread()
        self.worker = WorkerThread(
            self.gspro_connect.init_socket, self.settings.ip_address, self.settings.port)
        self.worker.moveToThread(self.thread)
        self.worker.started.connect(self.__in_progress)
        self.worker.result.connect(self.__connected)
        self.worker.error.connect(self.__error)
        # self.worker.finished.connect(self.__finished)
        # NOTE: connect the bound method, not its return value. Calling run() here
        # would execute the blocking socket connect on the GUI thread.
        self.thread.started.connect(self.worker.run)
        self.thread.start()

    def __club_selecion_error(self, error):
        self.disconnect_from_gspro()
        msg = f"Error while trying to check for club selection messages from GSPro.\nMake sure GSPro API Connect is running.\nStart/restart API Connect from GSPro.\nPress 'Connect' to reconnect to GSPro."
        self.__log_message(LogMessageTypes.LOGS, f'{msg}\nException: {format(error)}')
        QMessageBox.warning(self.main_window, "GSPro Receive Error", msg)

    def __club_selected(self, club_data):
        logging.debug(f"{self.__class__.__name__} Club selected: {club_data['Player']['Club']}")
        if club_data['Player']['Club'] == "PT":
            self.main_window.club_selection.setText('Putter')
            self.main_window.club_selection.setStyleSheet(f"QLabel {{ background-color : green; color : white; }}")
        else:
            self.main_window.club_selection.setText(club_data['Player']['Club'])
            self.main_window.club_selection.setStyleSheet(f"QLabel {{ background-color : orange; color : white; }}")
        self.club_selected.emit(club_data)
        if self.current_club != club_data['Player']['Club']:
            self.main_window.log_message(LogMessageTypes.ALL, LogMessageSystems.CONNECTOR, f'Club selected: {club_data["Player"]["Club"]}')
            self.current_club = club_data['Player']['Club']

    def __send_shot_error(self, error):
        self.__connection_lost("send shot to", error)

    def __gspro_messages_error(self, error):
        self.__connection_lost("receive messages from", error)

    def connect_to_gspro(self, silent=False):
        # Called both by the user (Connect button) and by the auto-reconnect timer.
        self.user_disconnect = False
        if self.connected or self.connecting:
            return
        if not self.__find_gspro_api_app(silent=silent):
            return
        self.connecting = True
        # Always (re)build the connection thread so reconnects run the
        # socket connect on the worker thread, not the GUI thread.
        self.__setup_connection_thread()
        if self.gspro_messages_thread is None:
            self.__setup_gspro_messages_thread()
        self.gspro_messages_worker.start()
        if self.send_shot_thread is None:
            self.__setup_send_shot_thread()
        self.send_shot_worker.start()
        self.__shutdown_gspro_start_thread()

    def is_active(self):
        # True when the user wants a connection: either connected or auto-reconnecting.
        return self.connected or self.reconnecting

    def disconnect_from_gspro(self):
        # User-initiated disconnect (Disconnect button / app shutdown). Cancels any
        # in-progress automatic reconnect so we do not immediately reconnect.
        self.user_disconnect = True
        self.reconnecting = False
        self.reconnect_timer.stop()
        self.__teardown()

    def __teardown(self):
        was_connected = self.connected
        self.connected = False
        self.connecting = False
        # Always restore the UI and tear down the socket, even if we never finished
        # connecting. A failed initial connect would otherwise leave the Connect
        # button disabled and the status stuck on "Connecting...", forcing the user
        # to restart the whole program.
        self.__gspro_disconnected()
        if self.send_shot_worker is not None:
            self.send_shot_worker.stop()
        if self.gspro_messages_worker is not None:
            self.gspro_messages_worker.stop()
        self.gspro_connect.terminate_session()
        if was_connected:
            self.disconnected_from_gspro.emit()

    def __start_reconnect(self):
        # Begin (or continue) an automatic reconnect cycle without any blocking
        # dialog. Leaves the button live as a Cancel control.
        self.reconnecting = True
        self.__log_message(LogMessageTypes.ALL, 'Connection to GSPro lost - reconnecting automatically...')
        self.main_window.gspro_status_label.setText('Reconnecting...')
        self.main_window.gspro_status_label.setStyleSheet("QLabel { background-color : orange; color : white; }")
        self.main_window.gspro_connect_button.setText('Disconnect')
        self.main_window.gspro_connect_button.setEnabled(True)
        if not self.reconnect_timer.isActive():
            self.reconnect_timer.start()

    def __attempt_reconnect(self):
        if self.user_disconnect or self.connected:
            self.reconnect_timer.stop()
            return
        if self.connecting:
            # An attempt is already in flight; wait for it to resolve.
            return
        self.__log_message(LogMessageTypes.LOGS, 'Attempting to reconnect to GSPro...')
        self.connect_to_gspro(silent=True)

    def __connection_lost(self, action, error):
        # Single handler for all connection failures (connect / send / receive).
        # Tears down the broken socket and starts auto-reconnect instead of showing
        # a modal dialog that would freeze the app behind fullscreen GSPro.
        self.connecting = False
        self.__log_message(LogMessageTypes.LOGS,
                           f'Lost connection while trying to {action} GSPro. Exception: {format(error)}')
        self.__teardown()
        if not self.user_disconnect:
            self.__start_reconnect()

    def __sending_shot(self):
        self.__log_message(LogMessageTypes.ALL, 'Sending shot to GSPro')

    def __in_progress(self):
        self.__log_message(LogMessageTypes.ALL, f'Connecting to GSPro...')
        self.__log_message(LogMessageTypes.LOGS, f'Connection settings: {self.settings.to_json(True)}')
        self.main_window.gspro_status_label.setText('Reconnecting...' if self.reconnecting else 'Connecting...')
        self.main_window.gspro_status_label.setStyleSheet("QLabel { background-color : orange; color : white; }")
        if self.reconnecting:
            # Keep the button live as a Cancel control during auto-reconnect.
            self.main_window.gspro_connect_button.setText('Disconnect')
            self.main_window.gspro_connect_button.setEnabled(True)
        else:
            self.main_window.gspro_connect_button.setEnabled(False)

    def __connected(self):
        self.connected = True
        self.connecting = False
        self.reconnecting = False
        self.reconnect_timer.stop()
        self.main_window.gspro_connect_button.setEnabled(True)
        self.main_window.log_message(LogMessageTypes.ALL, LogMessageSystems.GSPRO_CONNECT, f'Connected to GSPro')
        self.main_window.gspro_connect_button.setText('Disconnect')
        self.main_window.gspro_status_label.setText('Connected')
        self.main_window.gspro_status_label.setStyleSheet(f"QLabel {{ background-color : green; color : white; }}")
        self.connected_to_gspro.emit()

    def __error(self, error):
        self.__connection_lost("connect to", error)

    def shutdown(self):
        self.user_disconnect = True
        self.reconnect_timer.stop()
        self.gspro_connect.terminate_session()
        self.connected = False
        self.__shutdown_threads()

    def __log_message(self, types, message):
        self.main_window.log_message(types, LogMessageSystems.GSPRO_CONNECT, message)

    def __find_gspro_api_app(self, silent=False):
        try:
            if self.settings.local_gspro():
                ScreenMirrorWindow.find_window(self.settings.gspro_api_window_name)
            running = True
        except Exception:
            msg = f"GSPro API window '{self.main_window.settings.gspro_api_window_name}' does not seem to be running.\nStart GSPro or reset the API connector.\nPress 'Connect' to reconnect to GSPro."
            self.main_window.log_message(LogMessageTypes.LOGS,
                                         LogMessageSystems.GSPRO_CONNECT,
                                         msg)
            # Suppress the modal during auto-reconnect; it would hide behind
            # fullscreen GSPro and freeze the app. The reconnect timer keeps trying.
            if not silent:
                QMessageBox.warning(self.main_window, "GSPRO API Window Not Found", msg)
            running = False
        return running

    def gspro_start(self, settings, auto_start):
        # Start GSPro if not running
        if len(settings.gspro_path) > 0 and len(settings.grspo_window_name) and os.path.exists(settings.gspro_path):
            gspro_running = False
            try:
                ScreenMirrorWindow.find_window(settings.grspo_window_name)
                gspro_running = True
                if auto_start:
                    ScreenMirrorWindow.find_window(settings.gspro_api_window_name)
                    self.connect_to_gspro()
            except Exception:
                self.main_window.log_message(LogMessageTypes.ALL, LogMessageSystems.CONNECTOR, f"GSPro not running, starting")
                try:
                    if not gspro_running:
                        logging.debug(f'Starting GSPro app: {settings.gspro_path}')
                        QProcess.startDetached(settings.gspro_path, '', os.path.dirname(settings.gspro_path))
                    if auto_start:
                        logging.debug(f'{self.__class__.__name__} Starting WorkerGSProStart')
                        self.gspro_start_thread = QThread()
                        self.gspro_start_worker = WorkerGSProStart(settings)
                        self.gspro_start_worker.moveToThread(self.gspro_start_thread)
                        self.gspro_start_worker.error.connect(self.__gspro_start_error)
                        self.gspro_start_thread.started.connect(self.gspro_start_worker.run)
                        self.gspro_start_worker.gspro_started.connect(self.connect_to_gspro)
                        self.gspro_start_thread.start()
                except Exception as e:
                    self.main_window.log_message(LogMessageTypes.LOGS, LogMessageSystems.CONNECTOR, "Could not start GSPro at {path}.\nException: {format(e)}")

    def __gspro_start_error(self, error):
        msg = "Unable to automatically start GSPro."
        self.__log_message(LogMessageTypes.LOGS, f'{msg} Exception: {format(error)}')
        QMessageBox.warning(self.main_window, "GSPro Start Error", msg)

    def __shutdown_threads(self):
        if self.gspro_messages_thread is not None:
            self.gspro_messages_worker.shutdown()
            self.gspro_messages_thread.quit()
            self.gspro_messages_thread.wait()
            self.gspro_messages_thread = None
            self.gspro_messages_worker = None
        if self.send_shot_thread is not None:
            self.send_shot_thread.quit()
            self.send_shot_thread.wait()
            self.send_shot_thread = None
            self.send_shot_worker = None
        self.__shutdown_connection_thread()

    def __shutdown_connection_thread(self):
        if self.thread is not None:
            self.thread.quit()
            self.thread.wait()
            self.thread = None
            self.worker = None

    def __shutdown_gspro_start_thread(self):
        logging.debug(f'{self.__class__.__name__} Shutting down threads, gspro_start_thread')
        if self.gspro_start_thread is not None:
            self.gspro_start_worker.shutdown()
            if self.gspro_start_thread.isRunning():
                logging.debug(f'{self.__class__.__name__} Quitting gspro_start_thread')
                self.gspro_start_thread.quit()
                self.gspro_start_thread.wait()
            self.gspro_start_thread = None
            self.gspro_start_worker = None
