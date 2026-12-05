"""Connection drops, timeouts and reconnect behavior."""

from __future__ import annotations

import json

from conftest import call


def test_connection_error_surfaces(plugin, mock):
    # Make the next status call look like an outage.
    mock.raise_connection_error = "closed"
    r = call(plugin, "live_status")
    assert r["ok"] is False
    assert r["error"] == "closed"


def test_recovers_on_next_call(plugin, mock):
    mock.raise_connection_error = "closed"
    call(plugin, "live_status")           # observes the outage
    # Mock auto-clears the flag; the next call should work.
    r = call(plugin, "live_status")
    assert r["ok"] is True


def test_dry_run_propagates(plugin, mock):
    before = mock.state["current"]
    r = call(plugin, "live_switch_scene", scene="Gaming BRB", dry_run=True)
    assert r["ok"] and r["dry_run"]
    assert mock.state["current"] == before
    # And now for real
    r = call(plugin, "live_switch_scene", scene="Gaming BRB")
    assert r["ok"] and r["changed"] is True
    assert mock.state["current"] == "Gaming BRB"


def test_stream_stop_needs_confirm(runtime, mock):
    # Flip confirmation back on for this test
    from hermes_live_director.config import Settings
    runtime._load = lambda: Settings(password="x", require_human_confirm=True)
    pending = runtime.request_stream("start")
    assert pending["status"] == "awaiting_user_confirmation"
    # The mock must not be live yet
    assert mock.state["stream"] is False
    # User confirms
    taken = runtime.confirm.take()
    assert taken is not None and taken["action"] == "start"
    res = runtime.execute_stream("start", actor="user")
    assert res["ok"] and mock.state["stream"] is True
