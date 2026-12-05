"""Sport profile commands (priority #3)."""

from __future__ import annotations

from .common import run_audio_action, run_switch_to_logical
from ..profiles import SPORT  # package-level import picks up YAML overrides


def start_sport_stream(rt, *, dry_run: bool = False) -> dict:
    scene = run_switch_to_logical(rt.adapter, SPORT, "starting_soon", dry_run=dry_run)
    # Sports usually want the replay buffer rolling from the top of the show.
    replay = rt.adapter.start_replay_buffer(dry_run=dry_run)
    pending = rt.request_stream("start", note="Sport profile: start stream")
    return {"ok": True, "profile": "sport", "scene_switch": scene,
            "replay_buffer": replay, "awaiting_confirmation": pending}


def go_live(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, SPORT, "live", dry_run=dry_run)


def break_scene(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, SPORT, "break_scene", dry_run=dry_run)


def save_replay(rt, *, dry_run: bool = False) -> dict:
    return {"profile": "sport", **rt.adapter.save_replay(dry_run=dry_run)}


def show_sponsor(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, SPORT, "sponsor", dry_run=dry_run)


def return_to_live(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, SPORT, "live", dry_run=dry_run)


def full_time(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, SPORT, "full_time", dry_run=dry_run)


def mute_commentator(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, SPORT, "commentator", "mute", dry_run=dry_run)


def unmute_commentator(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, SPORT, "commentator", "unmute", dry_run=dry_run)


def end_sport_stream(rt, *, dry_run: bool = False) -> dict:
    scene = run_switch_to_logical(rt.adapter, SPORT, "full_time", dry_run=dry_run)
    pending = rt.request_stream("stop", note="Sport profile: stop stream")
    return {"ok": True, "profile": "sport", "scene_switch": scene,
            "awaiting_confirmation": pending}
