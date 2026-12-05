"""Profile-definition integrity tests."""

from __future__ import annotations

import pytest

from hermes_live_director.profiles import ALL_PROFILES, get


EXPECTED = {
    "gaming":  ("Gaming Starting Soon",  "Gaming Live",   "Gaming BRB",      "Gaming Ending"),
    "podcast": ("Podcast Starting Soon", "Host Only",     "Break",           "Outro"),
    "sport":   ("Sport Starting Soon",   "Sport Live",    "Sport Break",     "Full Time"),
}


@pytest.mark.parametrize("pid", list(EXPECTED))
def test_profile_registered(pid):
    p = get(pid)
    assert p.id == pid
    assert p.name
    assert p.description


@pytest.mark.parametrize("pid,need", [(k, v) for k, vs in EXPECTED.items() for v in vs])
def test_profile_has_scene(pid, need):
    p = get(pid)
    assert need in p.all_scenes(), f"{pid} missing {need!r}; has {p.all_scenes()}"


def test_unknown_profile_raises():
    with pytest.raises(KeyError):
        get("tiktok")


def test_gaming_audio_roles():
    p = get("gaming")
    roles = {a.role for a in p.audio}
    assert roles == {"microphone", "desktop_audio", "game_audio", "alert_audio"}


def test_podcast_audio_roles():
    p = get("podcast")
    assert {a.role for a in p.audio} >= {"host_mic", "guest_mic", "music"}


def test_sport_audio_commentator():
    p = get("sport")
    assert p.audio_by_role("commentator") is not None


def test_scene_for_fallback():
    p = get("sport")
    # Sport has no 'host_only' slot; must fall back to its live scene.
    assert p.scene_for("host_only") == p.scenes.live
