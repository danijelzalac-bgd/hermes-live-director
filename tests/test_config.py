"""Settings loading and host policy."""

from __future__ import annotations

import pytest

from hermes_live_director.config import (
    Settings, check_host_allowed, is_loopback, load_settings,
)
from hermes_live_director.obs.client import OBSConnectionError


def test_defaults_are_loopback_only():
    s = Settings()
    assert s.host == "127.0.0.1"
    assert s.port == 4455
    assert s.is_loopback is True
    assert s.allow_remote is False
    assert s.require_human_confirm is True


def test_env_overrides(monkeypatch, tmp_path):
    monkeypatch.setenv("OBS_WEBSOCKET_HOST", "10.0.0.5")
    monkeypatch.setenv("OBS_WEBSOCKET_PORT", "9999")
    monkeypatch.setenv("OBS_WEBSOCKET_PASSWORD", "env-pass")
    monkeypatch.setenv("HLD_DATA_DIR", str(tmp_path))

    class Ctx:
        def get_config(self, key, default=None):
            return default
    s = load_settings(Ctx())
    assert (s.host, s.port, s.password) == ("10.0.0.5", 9999, "env-pass")


def test_remote_host_blocked_by_default():
    with pytest.raises(OBSConnectionError) as exc:
        check_host_allowed(Settings(host="192.168.1.50"))
    assert exc.value.kind == "remote_blocked"


def test_remote_allowed_when_setting_on():
    check_host_allowed(Settings(host="192.168.1.50", allow_remote=True))


def test_loopback_variants():
    for h in ("127.0.0.1", "::1", "localhost"):
        assert is_loopback(h)
    for h in ("example.com", "10.0.0.1", "8.8.8.8"):
        assert not is_loopback(h)
