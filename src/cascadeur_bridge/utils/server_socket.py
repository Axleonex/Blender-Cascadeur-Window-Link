"""Bounded, nonblocking implementation of the upstream 64-byte JSON protocol."""
import json
import socket
import time

HEADER_SIZE = 64
MAX_MESSAGE_SIZE = 8 * 1024 * 1024
IO_BUDGET = 256 * 1024


class ServerSocket:
    def __init__(self, port=None, timeout=120):
        if port is None:
            from . import config_handling
            port = config_handling.get_config_parameter(
                "Addon Settings", "port", fallback=53145, data_type=int)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket = None
        self._incoming = bytearray()
        self._outgoing = bytearray()
        self._expected = None
        self.deadline = time.monotonic() + timeout
        self.closed = False
        self._retry = None
        try:
            # Windows SO_REUSEADDR could let two bridges share one port.
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.sock.bind(("127.0.0.1", port))
            self.sock.listen(1)
            self.sock.setblocking(False)
        except Exception:
            self.sock.close()
            raise

    @property
    def port(self):
        return self.sock.getsockname()[1]

    def request_peer(self, launch):
        """Cascadeur can miss a CLI notification while its window is changing."""
        self._launcher = launch()
        self._retry = launch
        # Cascadeur 2026.2.2 can miss four successive notifications while
        # switching tabs. Bound the retry window and stop on first connection.
        self._retries_left = 7
        self._retry_at = time.monotonic() + 3

    def send_message(self, message):
        if self.closed:
            raise ConnectionError("Transfer has already closed.")
        payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
        if not 0 < len(payload) <= MAX_MESSAGE_SIZE:
            raise ValueError("Bridge message exceeds the size limit.")
        self._outgoing.extend(str(len(payload)).encode("ascii").ljust(HEADER_SIZE, b" "))
        self._outgoing.extend(payload)
        return True

    def run(self):
        if self.closed:
            raise ConnectionError("Transfer has already closed.")
        if time.monotonic() > self.deadline:
            raise TimeoutError("Cascadeur did not finish the transfer. Check its scene and bridge scripts.")
        if self.client_socket is None:
            try:
                self.client_socket, _ = self.sock.accept()
                self._retry = None
                self.client_socket.setblocking(False)
            except BlockingIOError:
                # Only repeat a completed notification. Never start another
                # editor while the launcher is running or replay transfer data.
                if (self._retry and self._retries_left and time.monotonic() >= self._retry_at
                        and self._launcher is not None and self._launcher.poll() == 0):
                    self._retries_left -= 1
                    self._launcher = self._retry()
                    self._retry_at = time.monotonic() + 3
                return
        if self._outgoing:
            try:
                sent = self.client_socket.send(self._outgoing[:IO_BUDGET])
                if sent == 0:
                    raise ConnectionError("Cascadeur closed the transfer connection.")
                del self._outgoing[:sent]
            except BlockingIOError:
                pass
        try:
            chunk = self.client_socket.recv(IO_BUDGET)
        except BlockingIOError:
            return
        if not chunk:
            if self._has_complete_message():
                return
            raise ConnectionError("Cascadeur closed the connection before sending a complete response.")
        self._incoming.extend(chunk)
        if len(self._incoming) > MAX_MESSAGE_SIZE + HEADER_SIZE:
            raise ValueError("Cascadeur response exceeds the size limit.")
        self._parse_header()

    def _parse_header(self):
        if self._expected is None and len(self._incoming) >= HEADER_SIZE:
            header = bytes(self._incoming[:HEADER_SIZE]).strip()
            if not header.isdigit():
                raise ValueError("Invalid bridge response header.")
            self._expected = int(header)
            if not 0 < self._expected <= MAX_MESSAGE_SIZE:
                raise ValueError("Invalid bridge response length.")
            del self._incoming[:HEADER_SIZE]

    def _has_complete_message(self):
        self._parse_header()
        return self._expected is not None and len(self._incoming) >= self._expected

    def receive_message(self):
        """None means pending; socket I/O happens only in run(), without waiting."""
        if not self._has_complete_message():
            return None
        payload = bytes(self._incoming[:self._expected])
        del self._incoming[:self._expected]
        self._expected = None
        return json.loads(payload.decode("utf-8"))

    def close(self):
        if self.closed:
            return
        self.closed = True
        self._retry = None
        for sock in (self.client_socket, self.sock):
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
