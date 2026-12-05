"""Shared helpers for every profile's command set."""

from __future__ import annotations

from ..obs.adapter import OBSAdapter
from ..profiles.schemas import Profile


class CommandError(Exception):
    """User-visible error from a profile command."""

    def __init__(self, kind: str, message: str, hint: str = "", **extra):
        super().__init__(message)
        self.kind, self.message, self.hint, self.extra = kind, message, hint, extra


def run_switch_to_logical(
    adapter: OBSAdapter, profile: Profile, logical_slot: str, dry_run: bool = False,
) -> dict:
    """Switch to the scene slotted under ``logical_slot`` (e.g. ``'live'``).

    A scene that the profile doesn't define is reported as a dry informational
    result — never an error, so the agent can gracefully say "this profile
    has no intermission scene; staying on <live>".
    """
    target = profile.scene_for(logical_slot)
    if not target:
        return {"ok": True, "no_op": True, "reason": f"profile '{profile.id}' has no {logical_slot} scene"}
    names, current = adapter.scenes()
    if target not in names:
        return {
            "ok": False, "error": "scene_missing", "profile": profile.id,
            "logical": logical_slot, "scene": target, "available": names,
            "hint": f"Scene '{target}' is not in the active OBS scene collection. "
                    "Switch to the Live Director scene collection, or create it with /live profile apply.",
        }
    if current == target:
        return {"ok": True, "no_op": True, "live_scene": target,
                "profile": profile.id, "logical": logical_slot}
    result = adapter.switch_scene(target, dry_run=dry_run)
    result["profile"] = profile.id
    result["logical"] = logical_slot
    return result


def run_audio_action(
    adapter: OBSAdapter, profile: Profile, role: str, action: str, dry_run: bool = False,
) -> dict:
    """``action`` is one of ``mute`` / ``unmute`` / ``toggle``."""
    audio = profile.audio_by_role(role)
    if audio is None:
        return {"ok": False, "error": "unknown_audio_role", "role": role,
                "available": [a.role for a in profile.audio]}
    if action == "mute":
        return {"profile": profile.id, "role": role, **adapter.set_mute(audio.obs_name, True, dry_run=dry_run)}
    if action == "unmute":
        return {"profile": profile.id, "role": role, **adapter.set_mute(audio.obs_name, False, dry_run=dry_run)}
    if action == "toggle":
        return {"profile": profile.id, "role": role, **adapter.toggle_mute(audio.obs_name, dry_run=dry_run)}
    return {"ok": False, "error": "bad_audio_action", "action": action}
