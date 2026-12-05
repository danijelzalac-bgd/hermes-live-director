"""Audit log + redaction integration."""

from __future__ import annotations

import json

from conftest import call


FAKE_KEYS = [
    "live_12345_abcdefghijabcdefghij",            # Twitch
    "aaaa-bbbb-cccc-dddd",                        # YouTube
    "FB-12345-67890-abcdefghijabcdefghij",        # Facebook
    "sk_abcdefghijabcdefghij",                    # Kick
]


def test_audit_log_captures_actions(plugin, tmp_data_dir):
    call(plugin, "live_gaming_go_live")
    call(plugin, "live_gaming_mute_mic")
    entries = (tmp_data_dir / "audit.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(entries) >= 2
    rows = [json.loads(e) for e in entries]
    tools = {r.get("tool") for r in rows}
    assert "live_gaming_go_live" in tools
    assert "live_gaming_mute_mic" in tools
    # Every mutating call must record the dry_run flag.
    assert all("dry_run" in r for r in rows if r.get("mutating"))


def test_no_stream_key_in_log(plugin, tmp_data_dir, mock):
    # Pretend the status pulled a stream key (we stuff it through the audit path).
    for key in FAKE_KEYS:
        plugin.tools["live_audio"]["handler"]({"action": "list", "notes": f"key={key}"})
    log = (tmp_data_dir / "audit.jsonl").read_text(encoding="utf-8")
    for key in FAKE_KEYS:
        assert key not in log, f"leak: {key}"


def test_password_field_redacted_in_result():
    from hermes_live_director.redact import redact

    r = redact({"server": "rtmp://a/live", "password": "hunter2",
                "stream_key": "live_12345_abcdefghijabcdefghij"})
    assert r["password"] == "[REDACTED]"
    assert r["stream_key"] == "[REDACTED]"


def test_rtmp_tail_segment_redacted():
    from hermes_live_director.redact import redact_text

    txt = "rtmps://a.rtmp.youtube.com:443/live2/abcdefghijklmnopqrstuvwxyz1234"
    assert "[REDACTED]" in redact_text(txt)
    assert "/abcdefghijklmnopqrstuvwxyz" not in redact_text(txt)
