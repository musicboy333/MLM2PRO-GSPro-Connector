import json
import logging
import traceback
from threading import Event
from PySide6.QtCore import Signal
from src.gspro_connect import GSProConnect
from src.worker_base import WorkerBase
from src.worker_screenshot_device_base import WorkerScreenshotBase


class WorkerGSProMessages(WorkerBase):
    player_info = 201
    club_selected = Signal(object)
    gspro_message = Signal(object)
    # Safety valve: if the buffer grows past this without yielding a complete,
    # parseable message we assume the stream is corrupt and discard it rather
    # than growing memory without bound.
    max_buffer_size = 65536

    def __init__(self, gspro_connection: GSProConnect):
        super().__init__()
        self.gspro_connection = gspro_connection
        self.name = 'WorkerGSProMessages'
        # Holds bytes received but not yet forming a complete JSON object, so a
        # message split across TCP reads is reassembled instead of failing to parse.
        self._buffer = ''
        self._decoder = json.JSONDecoder()

    def run(self):
        self.started.emit()
        logging.debug(f'{self.name} Started')
        # Execute if not shutdown
        while not self._shutdown.is_set():
            Event().wait(250/1000)
            # When _pause is clear we wait(suspended) if set we process
            self._pause.wait()
            if not self._shutdown.is_set() and self.gspro_connection is not None and self.gspro_connection.connected():
                try:
                    message = self.gspro_connection.check_for_message()
                    if len(message) > 0:
                        logging.debug(f'{self.name}: GSPro received data: {message}')
                        self.gspro_message.emit(message)
                        self.__process_message(message)
                except Exception as e:
                    self.pause()
                    traceback.print_exc()
                    logging.debug(f'Error in process {self.name}: {format(e)}, {traceback.format_exc()}')
                    self.error.emit((e, traceback.format_exc()))
        self.finished.emit()

    def __process_message(self, message):
        messages = {}
        self._buffer += message.decode("utf-8", errors="replace")
        index = 0
        length = len(self._buffer)
        while index < length:
            # Skip any whitespace (incl. separators) between concatenated objects.
            while index < length and self._buffer[index].isspace():
                index += 1
            if index >= length:
                break
            try:
                msg, end = self._decoder.raw_decode(self._buffer, index)
            except ValueError:
                # Either an incomplete object (wait for more data) or genuinely
                # malformed JSON. Stop here; the remainder stays buffered.
                break
            index = end
            try:
                messages[str(msg['Code'])] = msg
                # Check if club selection message
                if msg['Code'] == WorkerGSProMessages.player_info:
                    self.club_selected.emit(msg)
            except (KeyError, TypeError):
                logging.debug(f'{self.name}: ignoring message without a Code field: {msg}')
        # Retain whatever could not be parsed yet for the next read.
        self._buffer = self._buffer[index:]
        if len(self._buffer) > self.max_buffer_size:
            logging.debug(f'{self.name}: discarding {len(self._buffer)} bytes of unparseable data')
            self._buffer = ''
        return messages
