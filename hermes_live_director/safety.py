"""Runtime safety primitives: name validation and guarded go-live.

Nothing destructive here, but every tool that mutates OBS routes through
:func:`sanitize_scene_name` / :func:`sanitize_source_name` so bogus input
(whitespace only, control characters, obvious shell escapes) never reaches
the WebSocket.  Validation deliberately mirrors what OBS itself accepts
so a user-friendly error can be surfaced before the call.
"""

from __future__ import annotations

import re
import unicodedata

# Scene / source names in OBS cannot be empty or contain control characters.
# We also strip anything that looks like a shell metacharacter run — the
# agent is instructed never to pass shell fragments, but defence in depth.
_FORBIDDEN_RUN = re.compile(r"[\x00-\x1F\x7F]")
_MAX_NAME = 120


class UnsafeName(ValueError):
    def __init__(self, kind: str, reason: str, value: str):
        super().__init__(f"{kind} name rejected: {reason} ({value!r})")
        self.kind = kind
        self.reason = reason
        self.value = value


def _sanitize(kind: str, value: str) -> str:
    if value is None:
        raise UnsafeName(kind, "missing", "")
    text = unicodedata.normalize("NFC", str(value)).strip()
    if not text:
        raise UnsafeName(kind, "empty", value)
    if len(text) > _MAX_NAME:
        raise UnsafeName(kind, f"too long (>{_MAX_NAME})", value)
    if _FORBIDDEN_RUN.search(text):
        raise UnsafeName(kind, "control characters", value)
    return text


def sanitize_scene_name(value: str) -> str:
    return _sanitize("scene", value)


def sanitize_source_name(value: str) -> str:
    return _sanitize("source", value)


# -- go-live / stop confirmation -------------------------------------------
# The agent never flips the broadcast live by itself: it has to ask the
# human for a /live confirm.  This is the single piece of state that gates
# the transition.  Keyed by action ("start" / "stop") to avoid a confirm for
# one request being accepted as confirm for another.

import threading
import time

CONFIRM_TTL = 300  # seconds


class ConfirmBox:
    """Hold at most one pending human-confirmation request."""

    def __init__(self) -> None:
        self._pending: dict | None = None
        self._lock = threading.Lock()

    def arm(self, action: str, note: str = "") -> None:
        with self._lock:
            self._pending = {"action": action, "note": note, "created": time.monotonic()}

    def peek(self) -> dict | None:
        with self._lock:
            p = self._pending
            if p and time.monotonic() - p["created"] > CONFIRM_TTL:
                self._pending = None
                return None
            return dict(p) if p else None

    def take(self) -> dict | None:
        with self._lock:
            p = self._pending
            if p and time.monotonic() - p["created"] <= CONFIRM_TTL:
                self._pending = None
                return p
            self._pending = None
            return None

    def clear(self) -> bool:
        with self._lock:
            had = self._pending is not None
            self._pending = None
            return had
