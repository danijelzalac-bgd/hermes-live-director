"""Minimal RFC 6455 WebSocket client (stdlib only).

Just enough for obs-websocket 5.x on a local network: text frames,
fragmentation, ping/pong and close. No TLS (OBS does not serve TLS) and
no extensions. Keeping this dependency-free makes the plugin install
cleanly on Windows machines where pip builds tend to fail.
"""

from __future__ import annotations

import base64
import hashlib
import os
import socket
import struct

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_MESSAGE = 64 * 1024 * 1024  # screenshots can be a few MB

OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA


class WebSocketClosed(Exception):
    def __init__(self, code: int | None = None, reason: str = ""):
        super().__init__(f"websocket closed (code={code}, reason={reason!r})")
        self.code = code
        self.reason = reason


class WebSocketProtocolError(Exception):
    pass


def _mask(data: bytes, key: bytes) -> bytes:
    if not data:
        return data
    reps, rem = divmod(len(data), 4)
    full = key * reps + key[:rem]
    return (int.from_bytes(data, "big") ^ int.from_bytes(full, "big")).to_bytes(len(data), "big")


class WebSocket:
    def __init__(self, sock: socket.socket):
        self.sock = sock
        self._buf = bytearray()
        self.closed = False
        self.subprotocol: str | None = None

    @classmethod
    def connect(cls, host: str, port: int, timeout: float = 5.0, path: str = "/",
                subprotocol: str | None = "obswebsocket.json") -> "WebSocket":
        sock = socket.create_connection((host, port), timeout=timeout)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            ws = cls(sock)
            ws._handshake(host, port, path, subprotocol)
            return ws
        except BaseException:
            sock.close()
            raise

    def settimeout(self, timeout: float | None) -> None:
        self.sock.settimeout(timeout)

    # -- handshake -----------------------------------------------------
    def _handshake(self, host: str, port: int, path: str, subprotocol: str | None) -> None:
        key = base64.b64encode(os.urandom(16)).decode()
        lines = [
            f"GET {path} HTTP/1.1",
            f"Host: {host}:{port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        if subprotocol:
            lines.append(f"Sec-WebSocket-Protocol: {subprotocol}")
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())

        while b"\r\n\r\n" not in self._buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WebSocketProtocolError("connection closed during handshake")
            self._buf += chunk
            if len(self._buf) > 65536:
                raise WebSocketProtocolError("handshake response too large")
        head, _, rest = bytes(self._buf).partition(b"\r\n\r\n")
        self._buf = bytearray(rest)

        header_lines = head.decode("latin-1").split("\r\n")
        status = header_lines[0].split(" ", 2)
        if len(status) < 2 or status[1] != "101":
            raise WebSocketProtocolError(f"not a WebSocket server (got: {header_lines[0][:80]!r})")
        headers = {}
        for line in header_lines[1:]:
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
        expected = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
        if headers.get("sec-websocket-accept") != expected:
            raise WebSocketProtocolError("bad Sec-WebSocket-Accept")
        self.subprotocol = headers.get("sec-websocket-protocol")

    # -- framing -------------------------------------------------------
    def _recv_exact(self, n: int) -> bytes:
        while len(self._buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buf)))
            if not chunk:
                self.closed = True
                raise WebSocketClosed(1006, "connection lost")
            self._buf += chunk
        data = bytes(self._buf[:n])
        del self._buf[:n]
        return data

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        key = os.urandom(4)
        header += key
        self.sock.sendall(bytes(header) + _mask(payload, key))

    def send_text(self, text: str) -> None:
        if self.closed:
            raise WebSocketClosed(1006, "already closed")
        self._send_frame(OP_TEXT, text.encode("utf-8"))

    def recv_text(self) -> str:
        """Return the next complete text/binary message. Raises socket.timeout."""
        fragments: list[bytes] = []
        total = 0
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            masked, n = b2 & 0x80, b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._recv_exact(8))[0]
            if n > _MAX_MESSAGE:
                raise WebSocketProtocolError("frame too large")
            key = self._recv_exact(4) if masked else None
            payload = self._recv_exact(n)
            if key:
                payload = _mask(payload, key)

            if opcode == OP_CLOSE:
                code = struct.unpack("!H", payload[:2])[0] if len(payload) >= 2 else None
                reason = payload[2:].decode("utf-8", "replace")
                try:
                    self._send_frame(OP_CLOSE, payload[:2])
                except OSError:
                    pass
                self.closed = True
                raise WebSocketClosed(code, reason)
            if opcode == OP_PING:
                self._send_frame(OP_PONG, payload)
                continue
            if opcode == OP_PONG:
                continue
            if opcode in (OP_TEXT, OP_BINARY):
                fragments = [payload]
                total = n
            elif opcode == OP_CONT:
                fragments.append(payload)
                total += n
            else:
                raise WebSocketProtocolError(f"unknown opcode {opcode}")
            if total > _MAX_MESSAGE:
                raise WebSocketProtocolError("message too large")
            if fin:
                return b"".join(fragments).decode("utf-8")

    def close(self, code: int = 1000) -> None:
        if not self.closed:
            try:
                self._send_frame(OP_CLOSE, struct.pack("!H", code))
            except OSError:
                pass
        self.closed = True
        try:
            self.sock.close()
        except OSError:
            pass
