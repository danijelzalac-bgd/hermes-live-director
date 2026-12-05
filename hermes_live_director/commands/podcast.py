"""Podcast profile commands (priority #2)."""

from __future__ import annotations

from .common import run_audio_action, run_switch_to_logical
from ..profiles import PODCAST  # package-level import picks up YAML overrides


def start_podcast(rt, *, dry_run: bool = False) -> dict:
    scene = run_switch_to_logical(rt.adapter, PODCAST, "starting_soon", dry_run=dry_run)
    rec = rt.adapter.start_record(dry_run=dry_run)
    return {"ok": True, "profile": "podcast", "scene_switch": scene, "recording": rec,
            "note": "Local recording is the usual podcast output; the public stream "
                    "stays off until you ask for it explicitly."}


def show_host(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, PODCAST, "host_only", dry_run=dry_run)


def show_guest(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, PODCAST, "host_and_guest", dry_run=dry_run)


def show_two_guests(rt, *, dry_run: bool = False) -> dict:
    return run_switch_to_logical(rt.adapter, PODCAST, "two_guests", dry_run=dry_run)


def mute_host(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, PODCAST, "host_mic", "toggle", dry_run=dry_run)


def mute_guest(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, PODCAST, "guest_mic", "toggle", dry_run=dry_run)


def music_on(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, PODCAST, "music", "unmute", dry_run=dry_run)


def music_off(rt, *, dry_run: bool = False) -> dict:
    return run_audio_action(rt.adapter, PODCAST, "music", "mute", dry_run=dry_run)


def end_podcast(rt, *, dry_run: bool = False) -> dict:
    scene = run_switch_to_logical(rt.adapter, PODCAST, "outro", dry_run=dry_run)
    rec = rt.adapter.stop_record(dry_run=dry_run)
    return {"ok": True, "profile": "podcast", "scene_switch": scene, "recording": rec}
