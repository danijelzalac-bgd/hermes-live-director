"""Secret redaction for everything that leaves the plugin.

Stream keys are the crown jewels: whoever has one can broadcast on the
user's channel.  OBS hands them out through ``GetStreamServiceSettings``,
so every tool result and every audit-log line passes through
:func:`redact` before it reaches the model or the disk.
"""

from __future__ import annotations

import re
from typing import Any

REDACTED = "[REDACTED]"

_SENSITIVE_PARTS = {
    "key", "password", "passwd", "pwd", "secret", "token", "auth",
    "authentication", "credential", "credentials", "passphrase",
    "streamkey", "streamid", "apikey",
}

_PATTERNS = [
    re.compile(r"\blive_\d+_[A-Za-z0-9]{10,}\b"),                     # Twitch
    re.compile(r"\b[a-z0-9]{4}(?:-[a-z0-9]{4}){3,4}\b"),              # YouTube
    re.compile(r"\bFB-\d+-\d+-[A-Za-z0-9_-]{10,}\b"),                 # Facebook
    re.compile(r"\bsk_[A-Za-z0-9]{10,}\b"),                           # Kick and similar
]
# rtmp(s)://host/app/<long-segment>: the trailing segment is usually a key.
_RTMP_KEY = re.compile(r"(rtmps?://[^\s/]+(?:/[^\s/]+)*/)([A-Za-z0-9_\-?=&.]{16,})")


def _camel_to_snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def is_sensitive_name(name: str) -> bool:
    parts = re.split(r"[_\-\s.]+", _camel_to_snake(str(name)))
    return any(p in _SENSITIVE_PARTS for p in parts)


def redact_text(text: str) -> str:
    for pattern in _PATTERNS:
        text = pattern.sub(REDACTED, text)
    return _RTMP_KEY.sub(lambda m: m.group(1) + REDACTED, text)


def redact(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[Any, Any] = {}
        for k, v in value.items():
            if is_sensitive_name(k) and isinstance(v, str) and v:
                out[k] = REDACTED
            else:
                out[k] = redact(v)
        return out
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return redact_text(value)
    return value
