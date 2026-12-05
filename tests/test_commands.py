"""Profile command surface — Gaming, Podcast, Sport."""

from __future__ import annotations

import json

from conftest import call


def test_gaming_full_show_flow(plugin, mock, runtime):
    # Starting Soon --> request go-live
    r = call(plugin, "live_gaming_start_stream")
    assert r["ok"] and r["profile"] == "gaming"
    # require_human_confirm is False in tests, so the stream is live already.
    assert mock.state["stream"] is True
    assert mock.state["current"] == "Gaming Starting Soon"

    # Move into Live, then BRB, then back.
    assert call(plugin, "live_gaming_go_live")["live_scene"] == "Gaming Live"
    assert mock.state["current"] == "Gaming Live"
    assert call(plugin, "live_gaming_go_brb")["live_scene"] == "Gaming BRB"

    # Mic and desktop mutes
    assert call(plugin, "live_gaming_mute_mic")["muted"] is True
    assert mock.state["mutes"]["Microphone"] is True
    assert call(plugin, "live_gaming_unmute_mic")["muted"] is False
    assert call(plugin, "live_gaming_mute_desktop")["muted"] is True

    # Replay save: buffer is not running by default, so it refuses.
    r = call(plugin, "live_gaming_save_replay")
    assert r["ok"] is False and r["error"] == "replay_not_running"
    call(plugin, "live_replay", action="start")
    r = call(plugin, "live_gaming_save_replay")
    assert r["ok"] and r["saved"] is True

    # End the stream
    r = call(plugin, "live_gaming_end_stream")
    assert r["ok"] and mock.state["current"] == "Gaming Ending"
    assert mock.state["stream"] is False


def test_podcast_switches_layouts(plugin, mock):
    call(plugin, "live_podcast_start")
    assert mock.state["record"] is True
    assert mock.state["current"] == "Podcast Starting Soon"

    assert call(plugin, "live_podcast_show_host")["live_scene"] == "Host Only"
    assert call(plugin, "live_podcast_show_guest")["live_scene"] == "Host and Guest"
    assert call(plugin, "live_podcast_show_two_guests")["live_scene"] == "Two Guests"

    # Host mic toggle — defaults to on, so first toggle mutes.
    r = call(plugin, "live_podcast_mute_host")
    assert r["ok"] and r["muted"] is True
    assert mock.state["mutes"]["Host Mic"] is True
    # Music starts muted in the mock → unmute when "music_on".
    r = call(plugin, "live_podcast_music_on")
    assert r["ok"] and r["muted"] is False

    r = call(plugin, "live_podcast_end")
    assert r["ok"] and mock.state["record"] is False


def test_sport_stream_lifecycle(plugin, mock):
    call(plugin, "live_sport_start_stream")
    assert mock.state["replay"] is True   # replay buffer primed
    assert mock.state["stream"] is True
    assert mock.state["current"] == "Sport Starting Soon"

    assert call(plugin, "live_sport_go_live")["live_scene"] == "Sport Live"
    assert call(plugin, "live_sport_break_scene")["live_scene"] == "Sport Break"

    r = call(plugin, "live_sport_save_replay")
    assert r["ok"] and r["saved"] is True

    assert call(plugin, "live_sport_show_sponsor")["live_scene"] == "Sponsor Scene"
    assert call(plugin, "live_sport_return_to_live")["live_scene"] == "Sport Live"
    assert call(plugin, "live_sport_mute_commentator")["muted"] is True
    assert call(plugin, "live_sport_unmute_commentator")["muted"] is False

    r = call(plugin, "live_sport_end_stream")
    assert r["ok"] and mock.state["current"] == "Full Time"
    assert mock.state["stream"] is False


def test_dry_run_leaves_obs_unchanged(plugin, mock):
    current = mock.state["current"]
    r = call(plugin, "live_gaming_go_live", dry_run=True)
    assert r["dry_run"] is True
    assert mock.state["current"] == current


def test_switch_scene_direct_tool(plugin, mock):
    r = call(plugin, "live_switch_scene", scene="Gaming Live")
    assert r["ok"] and r["live_scene"] == "Gaming Live"
    assert mock.state["current"] == "Gaming Live"


def test_live_profile_list(plugin):
    r = call(plugin, "live_profile", action="list")
    assert r["ok"]
    ids = {p["id"] for p in r["profiles"]}
    assert ids == {"gaming", "podcast", "sport"}


def test_live_profile_switch(plugin):
    r = call(plugin, "live_profile", action="switch", profile="sport")
    assert r["ok"] and r["active"] == "sport"


def test_unknown_profile(plugin):
    r = call(plugin, "live_profile", action="switch", profile="tiktok")
    assert r["ok"] is False and r["error"] == "unknown_profile"


def test_slash_live_commands(plugin):
    out = plugin.commands["live"]("help")
    assert "/live" in out
    out = plugin.commands["live"]("status")
    assert "scene:" in out
    out = plugin.commands["live"]("profile")
    assert "gaming" in out and "podcast" in out and "sport" in out
    out = plugin.commands["live"]("scenes")
    assert "Gaming Live" in out
