import socket
import logging
import json
from threading import Event, Lock

import select
from PySide6.QtCore import QObject

from src.ball_data import BallData
from src.custom_exception import GSProConnectionTimeout, GSProConnectionUknownError, \
    GSProConnectionGSProClosedConnection, GSProConnectionSocketError


class GSProConnect(QObject):

    successful_send = 200
    # Timeout (seconds) used while establishing the initial TCP connection.
    connect_timeout = 5
    # Timeout (seconds) for send/receive operations once connected. Kept generous
    # so that a momentarily slow GSPro does not look like a dropped connection.
    socket_timeout = 7

    def __init__(self, device_id, units, api_version) -> None:
        self._socket = None
        self._device_id = device_id
        self._units = units
        self._api_version = api_version
        self._shot_number = 1
        self._connected = False
        # A single TCP socket carries both shot acknowledgements and unsolicited
        # GSPro messages (e.g. club selection), and it is read from two different
        # worker threads. Serialise all socket access through this lock so the two
        # threads cannot consume each other's bytes, which previously caused
        # spurious timeouts and forced reconnects.
        self._lock = Lock()
        super(GSProConnect, self).__init__()

    def init_socket(self, ip_address: str, port: int) -> None:
        with self._lock:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # Bound the blocking connect() so a wrong IP/port or a missing GSPro
            # cannot hang the worker for the OS default (~20s+).
            self._socket.settimeout(self.connect_timeout)
            self._socket.connect((ip_address, port))
            # Switch to the (longer) operational timeout for subsequent traffic.
            self._socket.settimeout(self.socket_timeout)
            self._connected = True

    def connected(self):
        return self._connected

    def send_msg(self, payload, attempts=2):
        if not self._connected:
            return None
        with self._lock:
            if self._socket is None:
                return None
            for attempt in range(attempts):
                try:
                    logging.info(f"Sending to GSPro data: {payload}")
                    self._socket.sendall(payload)
                    msg = self._socket.recv(2048)
                except socket.timeout:
                    logging.info('Timed out. Retrying...')
                    if attempt >= attempts-1:
                        raise GSProConnectionTimeout(f'Failed to send shot to GSPro after {attempts} attempts.')
                    Event().wait(0.5)
                    continue
                except socket.error as e:
                    msg = f'GSPro Connector socket error when trying to send shot, Exception: {format(e)}'
                    logging.debug(msg)
                    raise GSProConnectionSocketError(msg)
                except Exception as e:
                    msg = f"GSPro Connector unknown error when trying to send shot, Exception: {format(e)}"
                    logging.debug(msg)
                    raise GSProConnectionUknownError(msg)
                else:
                    if len(msg) == 0:
                        msg = f"GSPro closed the connection"
                        logging.debug(msg)
                        raise GSProConnectionGSProClosedConnection(msg)
                    else:
                        logging.debug(f"Response from GSPro: {msg}")
                        return msg

    def launch_ball(self, ball_data: BallData) -> None:
        if self._connected:
            device = {
                "DeviceID": self._device_id,
                "Units": self._units,
                "ShotNumber": self._shot_number,
                "APIversion": self._api_version
            }
            payload = device | ball_data.to_gspro()
            logging.debug(f'Launch Ball payload: {payload} ball_data.to_gspro(): {ball_data.to_gspro()}')
            self.send_msg(json.dumps(payload).encode("utf-8"))
            self._shot_number += 1

    def check_for_message(self):
        message = bytes(0)
        if not self._connected:
            return message
        with self._lock:
            if self._socket is None:
                return message
            read_socket, _, _ = select.select([self._socket], [], [], 0)
            while read_socket:
                chunk = self._socket.recv(1024)
                if len(chunk) == 0:
                    # Peer performed an orderly shutdown.
                    raise GSProConnectionGSProClosedConnection("GSPro closed the connection")
                message = message + chunk
                read_socket, _, _ = select.select([self._socket], [], [], 0)
        return message

    def terminate_session(self):
        with self._lock:
            self._connected = False
            if self._socket is not None:
                try:
                    self._socket.close()
                except OSError:
                    pass
                finally:
                    self._socket = None
