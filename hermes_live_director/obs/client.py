"""obs-websocket 5.x client + connection session.

Based on the proven implementation from Hermes Stream Director 0.2; adapted
for the Live Director's imports and with a few idempotency shortcuts for the
higher-level profile commands.

Protocol reference:
https://github.com/obsproject/obs-websocket/blob/master/docs/generated/protocol.md
"""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import threading
import time
import uuid
from typing import Any, Callable

from .ws import WebSocket, WebSocketClosed, WebSocketProtocolError

RPC_VERSION = 1
EVENTS_NONE = 0
EVENT_INPUT_VOLUME_METERS = 1 << 16

OP_HELLO, OP_IDENTIFY, OP_IDENTIFIED = 0, 1, 2
OP_EVENT, OP_REQUEST, OP_REQUEST_RESPONSE = 5, 6, 7

CLOSE_AUTH_FAILED = 4009
CLOSE_UNSUPPORTED_RPC = 4010

_HINT_START_OBS = (
    "Start OBS Studio, then enable Tools → WebSocket Server Settings → "
    "'Enable WebSocket server' (default port 4455)."
)
_HINT_PASSWORD = (
    "Copy the password from OBS → Tools → WebSocket Server Settings → "
    "'Show Connect Info' and set it as OBS_WEBSOCKET_PASSWORD in the plugin settings."
)


class OBSConnectionError(Exception):
    """Could not reach / authenticate with OBS. ``kind`` is machine-readable."""

    def __init__(self, kind: str, message: str, hint: str = ""):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.hint = hint


class OBSRequestError(Exception):
    def __init__(self, request_type: str, code: int | None, comment: str | None):
        super().__init__(f"{request_type} failed ({code}): {comment}")
        self.request_type = request_type
        self.code = code
        self.comment = comment or ""


def auth_response(password: str, salt: str, challenge: str) -> str:
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest())
    return base64.b64encode(hashlib.sha256(secret + challenge.encode()).digest()).decode()


class OBSClient:
    def __init__(
        self, host: str, port: int, password: str | None = None,
        timeout: float = 5.0, event_subscriptions: int = EVENTS_NONE,
    ):
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self.event_subscriptions = event_subscriptions
        self.ws: WebSocket | None = None
        self.auth_required: bool | None = None
        self.obs_websocket_version: str | None = None
        self.on_event: Callable[[dict], None] | None = None
        self._lock = threading.RLock()

    @property
    def alive(self) -> bool:
        return self.ws is not None and not self.ws.closed

    def connect(self) -> "OBSClient":
        where = f"{self.host}:{self.port}"
        try:
            self.ws = WebSocket.connect(self.host, self.port, timeout=self.timeout)
        except ConnectionRefusedError:
            raise OBSConnectionError("obs_not_running", f"Nothing is listening on {where}.", _HINT_START_OBS)
        except (socket.timeout, TimeoutError):
            raise OBSConnectionError(
                "timeout", f"Timed out connecting to {where}.",
                "Check the host/port and that a firewall is not blocking OBS.",
            )
        except WebSocketProtocolError as e:
            raise OBSConnectionError(
                "not_obs", f"{where} is not an OBS WebSocket server ({e}).",
                "Another program may be using this port. Check the port in OBS WebSocket settings.",
            )
        except OSError as e:
            raise OBSConnectionError("unreachable", f"Cannot reach {where}: {e}", _HINT_START_OBS)

        try:
            hello = self._recv_json()
            if hello.get("op") != OP_HELLO:
                raise OBSConnectionError("protocol", "Expected Hello from OBS.", "")
            hd = hello.get("d") or {}
            self.obs_websocket_version = hd.get("obsWebSocketVersion")
            identify: dict[str, Any] = {
                "rpcVersion": RPC_VERSION,
                "eventSubscriptions": self.event_subscriptions,
            }
            auth = hd.get("authentication")
            self.auth_required = bool(auth)
            if auth:
                if not self.password:
                    raise OBSConnectionError(
                        "auth_required",
                        "OBS WebSocket requires a password but none is configured.",
                        _HINT_PASSWORD,
                    )
                identify["authentication"] = auth_response(self.password, auth["salt"], auth["challenge"])
            self._send({"op": OP_IDENTIFY, "d": identify})
            msg = self._recv_json()
            if msg.get("op") != OP_IDENTIFIED:
                raise OBSConnectionError("protocol", f"Unexpected message during identify (op={msg.get('op')}).", "")
        except WebSocketClosed as e:
            self._drop()
            if e.code == CLOSE_AUTH_FAILED:
                raise OBSConnectionError("auth_failed", "OBS rejected the WebSocket password.", _HINT_PASSWORD)
            if e.code == CLOSE_UNSUPPORTED_RPC:
                raise OBSConnectionError(
                    "unsupported", "This OBS WebSocket version is not supported.",
                    "Update OBS Studio to 28 or newer.",
                )
            raise OBSConnectionError("closed", f"OBS closed the connection ({e.code}: {e.reason}).", "")
        except (socket.timeout, TimeoutError):
            self._drop()
            raise OBSConnectionError(
                "timeout", f"{where} accepted the connection but OBS never answered.",
                "Restart OBS or check the port.",
            )
        except OBSConnectionError:
            self._drop()
            raise
        return self

    def close(self) -> None:
        self._drop()

    def _drop(self) -> None:
        if self.ws is not None:
            self.ws.close()
        self.ws = None

    def _send(self, msg: dict) -> None:
        assert self.ws is not None
        self.ws.send_text(json.dumps(msg))

    def _recv_json(self) -> dict:
        assert self.ws is not None
        return json.loads(self.ws.recv_text())

    def request(self, request_type: str, data: dict | None = None, timeout: float | None = None) -> dict:
        with self._lock:
            if not self.alive:
                raise OBSConnectionError("closed", "Not connected to OBS.", "")
            rid = uuid.uuid4().hex
            deadline = time.monotonic() + (timeout or self.timeout)
            try:
                self._send({"op": OP_REQUEST, "d": {"requestType": request_type, "requestId": rid,
                                                     "requestData": data or {}}})
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise socket.timeout()
                    self.ws.settimeout(remaining)
                    msg = self._recv_json()
                    op, d = msg.get("op"), msg.get("d") or {}
                    if op == OP_REQUEST_RESPONSE and d.get("requestId") == rid:
                        status = d.get("requestStatus") or {}
                        if not status.get("result"):
                            raise OBSRequestError(request_type, status.get("code"), status.get("comment"))
                        return d.get("responseData") or {}
                    if op == OP_EVENT and self.on_event:
                        self.on_event(d)
            except (socket.timeout, TimeoutError):
                self._drop()
                raise OBSConnectionError("timeout", f"OBS did not answer {request_type} in time.", "")
            except (WebSocketClosed, OSError) as e:
                self._drop()
                raise OBSConnectionError("closed", f"Lost connection to OBS ({e}).", _HINT_START_OBS)


class OBSSession:
    """Lazily (re)connects with current settings; one shared connection."""

    # Requests that must never be silently retried after a dropped connection,
    # because the first attempt may already have taken effect on the broadcast.
    NO_RETRY = {
        "StartStream", "StopStream", "StartRecord", "StopRecord", "SaveReplayBuffer",
        "ToggleStream", "ToggleRecord", "ToggleInputMute",
    }

    def __init__(self, settings_provider: Callable[[], Any]):
        self._settings = settings_provider
        self._client: OBSClient | None = None
        self._key: tuple | None = None
        self._lock = threading.Lock()

    def _client_for(self, s) -> OBSClient:
        from ..config import check_host_allowed  # local import avoids a cycle
        check_host_allowed(s)
        key = (s.host, s.port, s.password)
        with self._lock:
            if self._client is not None and self._client.alive and self._key == key:
                return self._client
            if self._client is not None:
                self._client.close()
            client = OBSClient(s.host, s.port, s.password, timeout=s.timeout).connect()
            self._client, self._key = client, key
            return client

    def call(self, request_type: str, data: dict | None = None, timeout: float | None = None) -> dict:
        s = self._settings()
        client = self._client_for(s)
        try:
            return client.request(request_type, data, timeout)
        except OBSConnectionError as e:
            if e.kind != "closed" or request_type in self.NO_RETRY:
                raise
            return self._client_for(s).request(request_type, data, timeout)

    @property
    def auth_required(self) -> bool | None:
        return self._client.auth_required if self._client else None

    @property
    def websocket_version(self) -> str | None:
        return self._client.obs_websocket_version if self._client else None

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                self._client.close()
            self._client = None
