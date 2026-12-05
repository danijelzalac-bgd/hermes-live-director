"""Append-only JSONL audit log (secrets redacted)."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .redact import redact

_MAX_BYTES = 5 * 1024 * 1024


class AuditLog:
    def __init__(self, dir_provider: Callable[[], Path]):
        self._dir = dir_provider
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._dir() / "audit.jsonl"

    def record(self, **entry: Any) -> None:
        entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), **entry}
        line = json.dumps(redact(entry), ensure_ascii=False, default=str)
        try:
            with self._lock:
                path = self.path
                if path.exists() and path.stat().st_size > _MAX_BYTES:
                    path.replace(path.with_suffix(".jsonl.1"))
                with path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
        except OSError:
            pass  # logging must never break a tool call

    def tail(self, n: int = 20) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()[-n:]
        except OSError:
            return []
        return [json.loads(line) for line in lines if line.strip()]
