"""Gaming profile — the Hackday MVP priority #1."""

from __future__ import annotations

from .schemas import AudioRole, Profile, SceneMap

_SCENES = SceneMap(
    starting_soon="Gaming Starting Soon",
    live="Gaming Live",
    brb="Gaming BRB",
    intermission="Gaming Intermission",
    replay="Gaming Replay",
    fullscreen="Gaming Fullscreen",
    ending="Gaming Ending",
)

GAMING = Profile(
    id="gaming",
    name="Gaming",
    description="Solo gameplay stream: Starting Soon → Live → BRB → Replay → Ending.",
    scenes=_SCENES,
    scene_order=[
        _SCENES.starting_soon,
        _SCENES.live,
        _SCENES.brb,
        _SCENES.intermission,
        _SCENES.replay,
        _SCENES.fullscreen,
        _SCENES.ending,
    ],
    audio=[
        AudioRole(role="microphone", obs_name="Microphone"),
        AudioRole(role="desktop_audio", obs_name="Desktop Audio"),
        AudioRole(role="game_audio", obs_name="Game Audio"),
        AudioRole(role="alert_audio", obs_name="Alert Audio"),
    ],
)
