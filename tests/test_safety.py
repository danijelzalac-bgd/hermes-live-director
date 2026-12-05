"""Safety primitives: name sanitization, confirm box, redaction."""

from __future__ import annotations

import time

import pytest

from hermes_live_director.redact import redact, is_sensitive_name, redact_text
from hermes_live_director.safety import (
    ConfirmBox, UnsafeName, sanitize_scene_name, sanitize_source_name,
)


def test_sanitize_strips_whitespace():
    assert sanitize_scene_name("  Gaming Live  ") == "Gaming Live"


def test_sanitize_rejects_empty():
    with pytest.raises(UnsafeName):
        sanitize_source_name("")


def test_sanitize_rejects_control_chars():
    with pytest.raises(UnsafeName):
        sanitize_scene_name("Live\x00bad")


def test_sanitize_rejects_oversize():
    with pytest.raises(UnsafeName):
        sanitize_scene_name("x" * 500)


def test_confirm_box_lifecycle():
    cb = ConfirmBox()
    assert cb.peek() is None
    cb.arm("start")
    p = cb.peek()
    assert p and p["action"] == "start"
    taken = cb.take()
    assert taken and taken["action"] == "start"
    assert cb.peek() is None


def test_confirm_box_expires(monkeypatch):
    cb = ConfirmBox()
    cb.arm("stop")
    # Rewind creation deep into the past to force expiry.
    with cb._lock:  # type: ignore[attr-defined]
        cb._pending["created"] -= 10_000  # type: ignore[index]
    assert cb.peek() is None
    assert cb.take() is None


def test_redact_sensitive_keys():
    out = redact({"password": "hunter2", "server": "rtmp://a/live"})
    assert out["password"] == "[REDACTED]"
    assert out["server"] == "rtmp://a/live"  # no long tail segment


def test_redact_stream_key_patterns():
    txt = redact_text("key=live_12345_abcdefghijabcdefghij then more")
    assert "live_12345_" not in txt
    assert "[REDACTED]" in txt


def test_redact_rtmp_url():
    url = "rtmp://a.rtmp.com/live/abcdefghijklmnopqrstuvwxyz1234567890"
    out = redact_text(url)
    assert "/[REDACTED]" in out
    assert "rtmp://a.rtmp.com/live/" in out


def test_is_sensitive_name():
    assert is_sensitive_name("streamKey")
    assert is_sensitive_name("auth_token")
    assert is_sensitive_name("Password")
    assert not is_sensitive_name("scene_name")
