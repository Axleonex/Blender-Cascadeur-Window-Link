import socket
import json
from typing import Any
import configparser
import os

import csc

script_dir = os.path.dirname(os.path.abspath(__file__))
config_path = os.path.join(script_dir, "settings.cfg")


class ClientSocket:
    _header = 64
    _host = "127.0.0.1"
    _format = "utf-8"

    def __init__(self):
        config = configparser.ConfigParser()
        config.read(config_path)
        self._port = config.getint("Addon Settings", "port", fallback=53145)
        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket.settimeout(10)
        self.client_socket.connect((self._host, self._port))

    def send_message(self, message: Any) -> bool:
        """
        Message to be sent to Cascadeur json serialized.
        First the message length will be sent, then the actual message.

        :param Any message: Message to be sent
        :return bool: False in case of an exception, otherwise True
        """
        message = json.dumps(message, ensure_ascii=False)
        message = message.encode(self._format)
        # Sending the lenght of the message padded to be the size of _header
        msg_length = str(len(message)).encode(self._format)
        msg_length += b" " * (self._header - len(msg_length))
        try:
            # Sending the header
            self.client_socket.sendall(msg_length)
            # Sending the message
            self.client_socket.sendall(message)
        except Exception as e:
            raise ConnectionError(f"Could not send bridge message: {e}") from e
        return True

    def receive_message(self) -> Any:
        """
        Recieve message from Cascadeur decoded from json format.
        First expects the message length, then the actual message.

        :return Any: Decoded message
        """
        try:
            # Recieve the messagge
            msg_length = self._receive_exactly(self._header).decode(self._format)
            msg_length = int(msg_length)
            if not 0 < msg_length <= 8 * 1024 * 1024:
                raise ValueError("Invalid bridge message size")
            message = self._receive_exactly(msg_length).decode(self._format)
        except Exception as e:
            raise ConnectionError(f"Could not receive bridge message: {e}") from e
        message = json.loads(message)
        return message

    def _receive_exactly(self, size: int) -> bytes:
        """
        Receive exactly ``size`` bytes from the socket.
        """
        chunks = []
        bytes_received = 0

        while bytes_received < size:
            chunk = self.client_socket.recv(size - bytes_received)
            if not chunk:
                raise ConnectionError(
                    "Socket connection closed before full message was received."
                )
            chunks.append(chunk)
            bytes_received += len(chunk)

        return b"".join(chunks)

    def close(self) -> None:
        """
        Closing the socket.
        """
        try:
            self.client_socket.close()
        except:
            pass
