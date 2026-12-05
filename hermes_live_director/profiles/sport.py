"""Sport profile — the Hackday MVP priority #3."""

from __future__ import annotations

from .schemas import AudioRole, Profile, SceneMap

_SCENES = SceneMap(
    starting_soon="Sport Starting Soon",
    live="Sport Live",
    brb="Sport Break",
    break_scene="Sport Break",
    replay="Replay",
    full_time="Full Time",
    sponsor="Sponsor Scene",
)

SPORT = Profile(
    id="sport",
    name="Sport",
    description="Live sports: Starting Soon → Live → Break → Replay → Sponsor → Full Time.",
    scenes=_SCENES,
    scene_order=[
        _SCENES.starting_soon,
        _SCENES.live,
        _SCENES.break_scene,
        _SCENES.replay,
        _SCENES.full_time,
        _SCENES.sponsor,
    ],
    audio=[
        AudioRole(role="commentator", obs_name="Commentator Mic"),
        AudioRole(role="crowd", obs_name="Desktop Audio"),
    ],
)
