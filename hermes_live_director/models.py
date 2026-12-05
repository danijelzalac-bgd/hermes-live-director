"""Shared dataclasses used across tools, commands and tests."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SceneRef:
    """Logical name used by a profile (e.g. ``'Gaming Live'``) and the real
    OBS scene it currently maps to.  The two coincide after
    :func:`live_profile` apply, but may differ in a user-tweaked setup."""
    logical: str
    obs_name: str


@dataclass(frozen=True)
class AudioRef:
    """Logical audio role (e.g. ``'Microphone'``) and the OBS input name."""
    logical: str
    obs_name: str
    kind: str = ""


@dataclass
class ProfileState:
    """Which profile is currently active and what it's doing."""
    profile_id: str
    current_scene: str | None = None
    streaming: bool = False
    recording: bool = False
    replay_buffer: bool = False
    extra: dict[str, Any] = field(default_factory=dict)
