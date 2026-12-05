"""Podcast profile — the Hackday MVP priority #2."""

from __future__ import annotations

from .schemas import AudioRole, Profile, SceneMap

_SCENES = SceneMap(
    starting_soon="Podcast Starting Soon",
    live="Host Only",            # 'live' is the default "we are on" scene
    host_only="Host Only",
    host_and_guest="Host and Guest",
    two_guests="Two Guests",
    full_layout="Full Layout",
    brb="Break",
    outro="Outro",
)

PODCAST = Profile(
    id="podcast",
    name="Podcast",
    description="Multi-cam podcast: Host Only, Host+Guest, Two Guests, Full Layout, Break, Outro.",
    scenes=_SCENES,
    scene_order=[
        _SCENES.starting_soon,
        _SCENES.host_only,
        _SCENES.host_and_guest,
        _SCENES.two_guests,
        _SCENES.full_layout,
        _SCENES.brb,
        _SCENES.outro,
    ],
    audio=[
        AudioRole(role="host_mic", obs_name="Host Mic"),
        AudioRole(role="guest_mic", obs_name="Guest Mic"),
        AudioRole(role="music", obs_name="Music"),
        AudioRole(role="desktop_audio", obs_name="Desktop Audio"),
    ],
)
