"""Dataclasses for profile definitions."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SceneMap:
    """Logical scene names used in commands → canonical OBS scene names.

    The canonical name is the one the Live Director will create when it
    first applies the profile; existing scenes in a user-tweaked OBS setup
    are matched case-insensitively against the alternates.
    """
    starting_soon: str
    live: str
    brb: str = ""
    intermission: str = ""
    ending: str = ""
    # Sport-specific
    break_scene: str = ""
    replay: str = ""
    full_time: str = ""
    sponsor: str = ""
    # Podcast-specific
    host_only: str = ""
    host_and_guest: str = ""
    two_guests: str = ""
    full_layout: str = ""
    outro: str = ""
    # Gaming-specific
    fullscreen: str = ""


@dataclass(frozen=True)
class AudioRole:
    """Logical audio role (``'microphone'``) → OBS input name (``'Mic/Aux'``)."""
    role: str
    obs_name: str


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    description: str
    scenes: SceneMap
    scene_order: list[str]
    audio: list[AudioRole] = field(default_factory=list)

    def all_scenes(self) -> list[str]:
        return list(self.scene_order)

    def audio_by_role(self, role: str) -> AudioRole | None:
        for a in self.audio:
            if a.role == role:
                return a
        return None

    def scene_for(self, logical: str) -> str:
        """Return the OBS scene name for a logical slot ('live', 'brb', ...).

        Falls back to the ``live`` scene if the requested slot is not
        defined for this profile — so a profile without an intermission
        slot gracefully reuses its main live scene.
        """
        candidates = [getattr(self.scenes, logical, ""), self.scenes.live]
        for c in candidates:
            if c:
                return c
        return ""
