"""Profile definitions: Gaming, Podcast, Sport.

A profile is a plain dataclass describing the scenes a show uses, the
logical audio roles, and the mapping from each high-level command (e.g.
``go_live``, ``mute_mic``) to one or more OBS operations.

Profiles are code by default, so tests and the Hermes command surface
have a single source of truth.  Users can override the OBS input name
for each audio role at runtime without editing the code: drop a YAML
file next to the plugin::

    configs/
      gaming.yaml   # audio: { microphone: 'Mic/Aux', desktop_audio: 'Desktop Audio', ... }
      podcast.yaml
      sport.yaml

The ``configs`` directory is discovered relative to the plugin root
(``plugin.yaml``'s folder) OR under ``$HLD_CONFIG_DIR`` when set.
A missing config file is fine; the code defaults win.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Iterable

from .schemas import Profile, SceneMap, AudioRole  # noqa: F401
from .gaming import GAMING as _GAMING
from .podcast import PODCAST as _PODCAST
from .sport import SPORT as _SPORT


def _config_dirs() -> Iterable[Path]:
    override = os.environ.get("HLD_CONFIG_DIR")
    if override:
        # Explicit override: use only that (no fallback), so tests can
        # point at an empty dir and see the code defaults.
        yield Path(override)
        return
    yield Path(__file__).resolve().parent.parent.parent / "configs"


def _load_yaml(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        import yaml  # type: ignore
    except ImportError:
        # Fall back to a minimal flat parser for simple overrides we ship.
        # It supports only `key: value` lines, which is all the `audio:` block
        # ever needs here.  A full YAML dep is kept optional so Hermes core
        # (no PyYAML) still runs the plugin.
        return _mini_yaml(path.read_text(encoding="utf-8"))
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _mini_yaml(text: str) -> dict:
    """Tiny parser for the audio-override subset: ``key: value`` and one
    level of nesting under ``audio:``.  Good enough for the shipped
    override files, ignored if the structure is richer."""
    out: dict = {}
    current = out
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        key, _, val = line.lstrip().partition(":")
        val = val.strip().strip('"').strip("'")
        if indent == 0:
            if not val:
                current = out.setdefault(key.strip(), {})
            else:
                out[key.strip()] = val
                current = out
        else:
            current[key.strip()] = val
    return out


def _apply_overrides(profile: Profile) -> Profile:
    cfg: dict | None = None
    for d in _config_dirs():
        cfg = _load_yaml(d / f"{profile.id}.yaml")
        if cfg:
            break
    if not cfg:
        return profile

    audio_map = cfg.get("audio") or {}
    if not isinstance(audio_map, dict):
        return profile

    new_audio = []
    for role in profile.audio:
        obs_name = str(audio_map.get(role.role, role.obs_name))
        new_audio.append(AudioRole(role=role.role, obs_name=obs_name))

    # scene_order override (optional)
    scene_order = cfg.get("scene_order") or profile.scene_order
    if not isinstance(scene_order, list):
        scene_order = profile.scene_order

    return replace(profile, audio=new_audio, scene_order=list(scene_order))


GAMING = _apply_overrides(_GAMING)
PODCAST = _apply_overrides(_PODCAST)
SPORT = _apply_overrides(_SPORT)

ALL_PROFILES: dict[str, Profile] = {
    GAMING.id: GAMING,
    PODCAST.id: PODCAST,
    SPORT.id: SPORT,
}


def get(profile_id: str) -> Profile:
    pid = profile_id.lower()
    if pid not in ALL_PROFILES:
        raise KeyError(f"Unknown profile '{profile_id}'; available: {sorted(ALL_PROFILES)}")
    return ALL_PROFILES[pid]
