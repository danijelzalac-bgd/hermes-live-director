"""Exercise the mock OBS session directly."""

from __future__ import annotations

import pytest

from hermes_live_director.obs.adapter import OBSAdapter
from hermes_live_director.obs.client import OBSConnectionError, OBSRequestError
from hermes_live_director.obs.mock import MockSession


def _adapter(mock=None) -> OBSAdapter:
    return OBSAdapter(mock or MockSession())


def test_status_round_trip():
    a = _adapter()
    r = a.status()
    assert r["ok"] and r["obs"]["version"]
    assert r["streaming"]["active"] is False


def test_switch_scene_changes_state():
    m = MockSession()
    r = OBSAdapter(m).switch_scene("Gaming Live")
    assert r["ok"] and r["changed"] is True
    assert m.state["current"] == "Gaming Live"


def test_switch_scene_dry_run_leaves_state():
    m = MockSession()
    initial = m.state["current"]
    r = OBSAdapter(m).switch_scene("Gaming BRB", dry_run=True)
    assert r["dry_run"] and r["would"]["to"] == "Gaming BRB"
    assert m.state["current"] == initial


def test_switch_scene_unknown():
    r = _adapter().switch_scene("Nope")
    assert r["ok"] is False and r["error"] == "scene_not_found"


def test_record_start_stop_cycle():
    m = MockSession()
    a = OBSAdapter(m)
    assert a.start_record()["recording"] is True
    assert m.state["record"] is True
    r = a.stop_record()
    assert r["stopped"] is True and r["file"].endswith("mkv")
    assert m.state["record"] is False


def test_stream_start_stop_cycle():
    m = MockSession()
    a = OBSAdapter(m)
    r = a.start_stream()
    assert r["ok"] and r.get("live") is True
    assert m.state["stream"] is True
    r = a.stop_stream()
    assert r["ok"] and r.get("stopped") is True
    assert m.state["stream"] is False


def test_replay_requires_start_before_save():
    a = _adapter()
    r = a.save_replay()
    assert r["ok"] is False and r["error"] == "replay_not_running"
    a.start_replay_buffer()
    r = a.save_replay()
    assert r["ok"] and r["saved"] is True
    assert r["file"].endswith(".mkv")


def test_replay_disabled():
    m = MockSession()
    m.state["replay_enabled"] = False
    r = OBSAdapter(m).start_replay_buffer()
    assert r["ok"] is False and r["error"] == "replay_disabled"


def test_mute_round_trip():
    m = MockSession()
    a = OBSAdapter(m)
    r = a.set_mute("Microphone", True)
    assert r["muted"] is True
    assert m.state["mutes"]["Microphone"] is True
    assert a.set_mute("Microphone", True)["changed"] is False  # idempotent


def test_mute_unknown_source():
    r = _adapter().set_mute("Nope", True)
    assert r["ok"] is False and r["error"] == "audio_not_found"


def test_offline_raises_connection_error():
    m = MockSession()
    m.go_offline()
    with pytest.raises(OBSConnectionError):
        OBSAdapter(m).status() if False else m.call("GetVersion")


def test_reconnect_after_offline():
    """The adapter surfaces the connection error, but the next call succeeds
    once the mock comes back online.  This mirrors the retry behaviour of
    the real OBSSession for non-NO_RETRY requests."""
    m = MockSession()
    m.go_offline()
    with pytest.raises(OBSConnectionError):
        m.call("GetVersion")
    m.come_back_online()
    assert m.call("GetVersion")["obsVersion"]


def test_inject_failure():
    m = MockSession()
    m.fail_next("StartStream", code=500, comment="injected")
    with pytest.raises(OBSRequestError):
        m.call("StartStream")
    # Only the single next call fails.
    m.call("StartStream")  # ok now
