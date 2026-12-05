"""Thin logging wrapper that funnels through the redactor.

Direct ``logging.Logger`` calls still work, but any ``info/debug/warning``
helper that takes a structured dict should go through ``log_event`` so the
message hitting disk never contains a stream key.
"""

from __future__ import annotations

import logging
from typing import Any

from .redact import redact, redact_text

_logger = logging.getLogger("hermes_live_director")


def get_logger() -> logging.Logger:
    return _logger


def log_event(level: int, msg: str, **fields: Any) -> None:
    safe_msg = redact_text(msg)
    safe_fields = redact(fields)
    _logger.log(level, "%s %s", safe_msg, safe_fields)
