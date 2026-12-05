"""Hermes tool registration.

Every exposed tool is a tuple ``(name, schema, handler)`` where ``handler``
returns a JSON string.  Handlers never raise — any exception is caught,
redacted and returned as ``{"ok": False, "error": ...}``.
"""

from __future__ import annotations

import functools
import json
import logging
import time
from typing import Any, Callable

from . import schemas, engine, templates, assets, intent
from .audit import AuditLog  # noqa: F401 (type hint only)
from .assets import AssetError
from .commands import gaming, podcast, sport
from .commands.common import CommandError
from .engine import ProfileError
from .obs.client import OBSConnectionError, OBSRequestError
from .profiles import ALL_PROFILES, get as get_profile
from .redact import redact
from .templates import TemplateError

logger = logging.getLogger(__name__)


def _wrap(rt, name: str, fn: Callable[[dict], dict], mutating: bool) -> Callable[..., str]:
    @functools.wraps(fn)
    def handler(args: dict | None = None, **kwargs: Any) -> str:
        args = args or {}
        t0 = time.monotonic()
        settings = rt.settings()
        # Project-wide dry-run default applies only to mutating tools.
        if mutating and "dry_run" not in args and settings.dry_run_default:
            args = {**args, "dry_run": True}
        try:
            result = fn(args)
        except CommandError as e:
            result = {"ok": False, "error": e.kind, "message": e.message,
                      **({"hint": e.hint} if e.hint else {}), **e.extra}
        except ProfileError as e:
            result = {"ok": False, "error": "profile_error", "message": e.message, **e.extra}
        except TemplateError as e:
            result = {"ok": False, "error": "template_error", "message": e.message, **e.extra}
        except AssetError as e:
            result = {"ok": False, "error": "asset_error", "message": e.message, **e.extra}
        except OBSConnectionError as e:
            result = {"ok": False, "error": e.kind, "message": e.message, "hint": e.hint}
        except OBSRequestError as e:
            result = {"ok": False, "error": "obs_refused",
                      "message": f"{e.request_type}: {e.comment or e.code}",
                      "code": e.code}
        except Exception as e:
            logger.exception("live director tool %s failed", name)
            result = {"ok": False, "error": "internal_error",
                      "message": f"{type(e).__name__}: {e}"}
        result = redact(result)
        rt.audit.record(
            tool=name, actor="agent", args=args, mutating=mutating,
            dry_run=bool(args.get("dry_run")),
            ok=result.get("ok"), error=result.get("error"),
            ms=int((time.monotonic() - t0) * 1000),
        )
        return json.dumps(result, ensure_ascii=False, default=str)
    return handler


def build(rt) -> list[tuple[str, dict, Callable[..., str]]]:
    adapter = rt.adapter
    # Each tool we register gets added here so live_say can route by name.
    registered_tools: dict[str, Callable[..., str]] = {}

    # -- core ---------------------------------------------------------
    def status(args):
        return adapter.status()

    def connect(args):
        st = adapter.status()
        if not st.get("ok"):
            return st
        return {"ok": True, "obs": st["obs"], "loopback": rt.settings().is_loopback}

    def list_scenes(args):
        names, current = adapter.scenes()
        return {"ok": True, "live_scene": current, "scenes": names}

    def switch_scene(args):
        scene = args.get("scene")
        if not scene:
            return {"ok": False, "error": "missing_argument", "message": "scene is required"}
        return adapter.switch_scene(scene, dry_run=bool(args.get("dry_run")))

    def audio(args):
        action = args.get("action", "list")
        if action == "list":
            return {"ok": True, "audio_sources": adapter.list_audio()}
        name = args.get("input")
        if not name:
            return {"ok": False, "error": "missing_argument", "message": "input is required"}
        dry = bool(args.get("dry_run"))
        if action == "mute":
            return adapter.set_mute(name, True, dry_run=dry)
        if action == "unmute":
            return adapter.set_mute(name, False, dry_run=dry)
        if action == "toggle":
            return adapter.toggle_mute(name, dry_run=dry)
        return {"ok": False, "error": "bad_action", "action": action}

    def record(args):
        action = args.get("action", "status")
        dry = bool(args.get("dry_run"))
        if action == "status":
            st = rt.session.call("GetRecordStatus")
            return {"ok": True, "active": bool(st.get("outputActive")),
                    "paused": bool(st.get("outputPaused"))}
        return {
            "start": adapter.start_record, "stop": adapter.stop_record,
            "pause": adapter.pause_record, "resume": adapter.resume_record,
        }.get(action, lambda **_: {"ok": False, "error": "bad_action", "action": action})(dry_run=dry)

    def replay(args):
        action = args.get("action", "status")
        dry = bool(args.get("dry_run"))
        if action == "status":
            try:
                st = rt.session.call("GetReplayBufferStatus")
                return {"ok": True, "available": True, "active": bool(st.get("outputActive"))}
            except OBSRequestError:
                return {"ok": True, "available": False, "active": False}
        if action == "start":
            return adapter.start_replay_buffer(dry_run=dry)
        if action == "stop":
            try:
                rt.session.call("StopReplayBuffer")
                return {"ok": True, "stopped": True}
            except OBSRequestError as e:
                return {"ok": False, "error": "obs_refused", "message": e.comment}
        if action == "save":
            return adapter.save_replay(dry_run=dry)
        return {"ok": False, "error": "bad_action", "action": action}

    def stream_start(args):
        pending = rt.request_stream("start", note="live_stream_start (agent)")
        return {"ok": True, **pending}

    def stream_stop(args):
        pending = rt.request_stream("stop", note="live_stream_stop (agent)")
        return {"ok": True, **pending}

    def dry_run(args):
        # Not mutating OBS; just mutates process-local flag.  Persisting would
        # require the Hermes host config API, which is beyond the MVP; this
        # toggle is scoped to the running plugin process.
        if "enabled" in args:
            rt._dry_run_override = bool(args["enabled"])  # type: ignore[attr-defined]
        return {"ok": True, "dry_run": getattr(rt, "_dry_run_override", rt.settings().dry_run_default)}

    def audit(args):
        n = max(1, min(int(args.get("n") or 20), 200))
        rows = rt.audit.tail(n)
        return {"ok": True, "count": len(rows), "entries": rows}

    def template_import(args):
        tpl = templates.import_template(str(args.get("source", "")).strip())
        return {"ok": True, "template_id": tpl.id, "title": tpl.title,
                "source_kind": tpl.source_kind,
                "palette": tpl.palette, "scenes": tpl.scenes,
                "missing_fields": tpl.missing_fields(),
                "recommended_fields": tpl.recommended_fields,
                "license_notice": tpl.license_notice,
                "next": "Call live_template_analyze or live_template_customize."}

    def template_analyze(args):
        tid = str(args.get("template_id", "")).strip()
        if not tid:
            return {"ok": False, "error": "missing_argument", "message": "template_id is required."}
        return {"ok": True, **templates.analyze(tid)}

    def template_customize(args):
        tid = str(args.get("template_id", "")).strip()
        if not tid:
            return {"ok": False, "error": "missing_argument", "message": "template_id is required."}
        kwargs = {k: args[k] for k in templates.OVERRIDE_FIELDS if k in args}
        info = templates.customize(tid, **kwargs)
        return {"ok": True, **info}

    def template_preview(args):
        import time as _time
        tid = str(args.get("template_id", "")).strip()
        if not tid:
            return {"ok": False, "error": "missing_argument", "message": "template_id is required."}
        spec = templates.to_profile_spec(tid)
        kinds = set(rt.session.call("GetInputKindList",
                                    {"unversioned": False}).get("inputKinds", []))
        video = rt.session.call("GetVideoSettings")
        cols = rt.session.call("GetSceneCollectionList")
        plan = engine.build_plan(
            spec, variables=None, positions=None, available_kinds=kinds,
            canvas=(int(video.get("baseWidth", 1920)), int(video.get("baseHeight", 1080))),
            existing_collections=cols.get("sceneCollections", []),
            current_collection=cols.get("currentSceneCollectionName", ""))
        rt.plans = {k: v for k, v in rt.plans.items()
                    if _time.monotonic() - v.created < engine.PLAN_TTL}
        rt.plans[plan.plan_id] = plan
        return {"ok": True, "dry_run": True, "plan_id": plan.plan_id,
                "collection": plan.collection, "summary": plan.summary(),
                "scenes": [s["name"] for s in plan.scenes],
                "sources": list(plan.sources),
                "skipped": plan.skipped,
                "instruction": "Show this to the user. Apply with live_template_apply(plan_id)."}

    def template_apply(args):
        import time as _time
        pid = str(args.get("plan_id") or "")
        plan = rt.plans.get(pid)
        if not plan or _time.monotonic() - plan.created > engine.PLAN_TTL:
            return {"ok": False, "error": "plan_required",
                    "message": "No valid plan with that plan_id.",
                    "hint": "Call live_template_preview first."}
        try:
            if rt.session.call("GetStreamStatus").get("outputActive"):
                return {"ok": False, "error": "live",
                        "message": "You are live; building a new setup would change what viewers see.",
                        "hint": "Stop the stream first."}
        except (OBSRequestError, OBSConnectionError):
            pass
        state = rt.load_state()
        ours = set(state.get("hermes_collections", []))
        if plan.previous_collection not in ours or not state.get("previous_collection"):
            rt.save_state(previous_collection=plan.previous_collection)
        try:
            result = engine.apply_plan(rt.session.call, plan)
        finally:
            rt.plans.pop(plan.plan_id, None)
        rt.save_state(hermes_collections=sorted(ours | {plan.collection}),
                      active_build={"profile": plan.profile, "collection": plan.collection})
        return {"ok": True, **result, "restore_with": "live_template_restore"}

    def asset_fetch(args):
        a = assets.fetch(str(args.get("source", "")).strip(),
                          license_ack=bool(args.get("license_ack")))
        return {"ok": True, "asset_id": a.id, "kind": a.kind, "file_count": len(a.files),
                "size_bytes": a.size_bytes,
                "license_source": a.license_source,
                "license_phrases": a.license_phrases,
                "attribution_required": a.attribution_required,
                "next": ("Call live_asset_inspect to show the license to the user, "
                         "then live_asset_install.")}

    def asset_inspect(args):
        aid = str(args.get("asset_id", "")).strip()
        if not aid:
            return {"ok": False, "error": "missing_argument", "message": "asset_id is required."}
        return {"ok": True, **assets.inspect(aid)}

    def asset_install(args):
        aid = str(args.get("asset_id", "")).strip()
        tid = str(args.get("template_id", "")).strip()
        if not aid or not tid:
            return {"ok": False, "error": "missing_argument",
                    "message": "asset_id AND template_id are required."}
        return assets.install(aid, tid,
                               role=args.get("role") or None,
                               file=args.get("file") or None)

    def asset_list(args):
        return {"ok": True, "assets": assets.list_assets()}

    # -- primitives for voice intents --------------------------------
    def source_resize(args):
        return adapter.resize_source(
            args.get("source") or "Webcam",
            scale=args.get("scale"), scene=args.get("scene"),
            dry_run=bool(args.get("dry_run")))

    def source_move(args):
        pos = args.get("position")
        if not pos:
            return {"ok": False, "error": "missing_argument", "message": "position is required"}
        return adapter.move_source(
            args.get("source") or "Webcam",
            position=pos, scene=args.get("scene"),
            dry_run=bool(args.get("dry_run")))

    def source_filter(args):
        return adapter.apply_source_filter(
            args.get("source") or "Webcam",
            setting=args.get("setting") or "brightness",
            delta=float(args.get("delta") or 0),
            reset=bool(args.get("reset")),
            dry_run=bool(args.get("dry_run")))

    def audio_volume(args):
        if not args.get("input"):
            return {"ok": False, "error": "missing_argument", "message": "input is required"}
        return adapter.set_input_volume(
            args["input"],
            volume_db=args.get("volume_db"), delta_db=args.get("delta_db"),
            dry_run=bool(args.get("dry_run")))

    def live_say(args):
        """The voice entrypoint: natural utterance -> tool call."""
        utterance = str(args.get("utterance", "")).strip()
        if not utterance:
            return {"ok": False, "error": "empty_utterance",
                    "message": "Nothing was said."}
        res = intent.resolve(utterance)
        if res.intent is None:
            return {"ok": False, "error": "intent_unclear",
                    "normalised": res.normalised,
                    "hint": res.hint, "candidates": res.candidates,
                    "clarify": "Which action? e.g. 'go live', 'mute mic', 'save replay'."}
        tool_name = res.tool
        if tool_name == "__confirm__":
            pending = rt.confirm.peek()
            if not pending:
                return {"ok": False, "error": "no_pending_action",
                        "clarify": "Nothing is waiting for confirmation."}
            taken = rt.confirm.take()
            result = rt.execute_stream(taken["action"], actor="user")
            return {"ok": True, "intent": res.intent.name,
                    "confirmed": taken["action"], **result}
        if tool_name == "__cancel__":
            had = rt.confirm.clear()
            return {"ok": True, "intent": res.intent.name,
                    "cancelled": had, "message": "Cancelled." if had else "Nothing to cancel."}
        # Destructive intents don't fire from a one-liner -- they arm the box
        if res.needs_confirmation:
            rt.confirm.arm(
                "start" if "start" in res.intent.name else "stop",
                note=f"Voice: {utterance!r} -> {res.intent.name}")
            return {"ok": True, "status": "awaiting_user_confirmation",
                    "intent": res.intent.name,
                    "message": "Say 'confirm' or type /live confirm to proceed."}
        if args.get("dry_run"):
            return {"ok": True, "dry_run": True,
                    "intent": res.intent.name, "tool": tool_name,
                    "args": res.args, "confidence": res.confidence}
        # Resolve and execute through the inner handler.
        inner = registered_tools.get(tool_name)
        if inner is None:
            return {"ok": False, "error": "unknown_tool", "tool": tool_name,
                    "message": "Intent matched but the plugin has no such tool."}
        inner_result = json.loads(inner(res.args))
        rt.audit.record(tool="live_say", actor="agent",
                        args={"utterance": utterance, "resolved": res.intent.name,
                              "tool": tool_name, "args": res.args},
                        ok=inner_result.get("ok"))
        return {"ok": inner_result.get("ok", True),
                "intent": res.intent.name, "tool": tool_name,
                "confidence": res.confidence,
                "normalised": res.normalised,
                "args": res.args,
                "result": inner_result}

    def template_restore(args):
        prev = rt.load_state().get("previous_collection")
        if not prev:
            return {"ok": False, "error": "nothing_to_restore",
                    "message": "No previous scene collection is recorded."}
        try:
            cols = rt.session.call("GetSceneCollectionList")
        except (OBSRequestError, OBSConnectionError) as e:
            return {"ok": False, "error": "obs_error",
                    "message": getattr(e, "message", str(e))}
        current = cols.get("currentSceneCollectionName")
        if current == prev:
            return {"ok": True, "changed": False, "collection": prev}
        try:
            if rt.session.call("GetStreamStatus").get("outputActive"):
                return {"ok": False, "error": "live",
                        "message": "You are live; cannot switch collections."}
        except (OBSRequestError, OBSConnectionError):
            pass
        rt.session.call("SetCurrentSceneCollection",
                        {"sceneCollectionName": prev}, timeout=30)
        return {"ok": True, "changed": True, "collection": prev, "previous": current}

    def _streaming_now() -> bool:
        try:
            return bool(rt.session.call("GetStreamStatus").get("outputActive"))
        except (OBSRequestError, OBSConnectionError):
            return False

    def build_tool(args):
        action = args.get("action", "list")
        specs = engine.load_specs()

        if action == "list":
            out = []
            for p in specs.values():
                movable = sorted({i["source"] for its in p["scenes"].values()
                                  for i in its if i.get("movable")})
                out.append({
                    "id": p["id"], "name": p["name"], "description": p.get("description", ""),
                    "scenes": list(p["scenes"]), "variables": p.get("variables", {}),
                    "movable_sources": movable,
                    "collection": p["collection"],
                })
            return {"ok": True, "profiles": out,
                    "positions": sorted(engine.PRESETS)}

        if action == "restore":
            prev = rt.load_state().get("previous_collection")
            if not prev:
                return {"ok": False, "error": "nothing_to_restore",
                        "message": "No previous scene collection is recorded."}
            cols = rt.session.call("GetSceneCollectionList")
            current = cols.get("currentSceneCollectionName")
            if current == prev:
                return {"ok": True, "changed": False, "collection": prev}
            if _streaming_now():
                return {"ok": False, "error": "live",
                        "message": "You are live; switching scene collections would change what viewers see.",
                        "hint": "Stop the stream first."}
            rt.session.call("SetCurrentSceneCollection",
                            {"sceneCollectionName": prev}, timeout=30)
            return {"ok": True, "changed": True, "collection": prev, "previous": current,
                    "note": f"'{current}' is kept; apply or pick it again any time."}

        if action == "plan":
            pid = str(args.get("profile", "")).lower()
            if pid not in specs:
                return {"ok": False, "error": "unknown_profile",
                        "profile": pid, "available": sorted(specs)}
            kinds = set(rt.session.call("GetInputKindList",
                                        {"unversioned": False}).get("inputKinds", []))
            video = rt.session.call("GetVideoSettings")
            cols = rt.session.call("GetSceneCollectionList")
            plan = engine.build_plan(
                specs[pid], args.get("variables"), args.get("positions"), kinds,
                (int(video.get("baseWidth", 1920)), int(video.get("baseHeight", 1080))),
                cols.get("sceneCollections", []),
                cols.get("currentSceneCollectionName", ""))
            # Expire old plans, cache the new one.
            import time as _time
            rt.plans = {k: v for k, v in rt.plans.items()
                        if _time.monotonic() - v.created < engine.PLAN_TTL}
            rt.plans[plan.plan_id] = plan
            return {"ok": True, "dry_run": True, "plan_id": plan.plan_id,
                    "collection": plan.collection,
                    "summary": plan.summary(),
                    "scenes": [s["name"] for s in plan.scenes],
                    "sources": list(plan.sources),
                    "skipped": plan.skipped,
                    "instruction": "Show this summary to the user.  If they agree, call 'apply' "
                                   "with this plan_id. Nothing has been changed yet."}

        if action == "apply":
            import time as _time
            pid = str(args.get("plan_id") or "")
            plan = rt.plans.get(pid)
            if not plan or _time.monotonic() - plan.created > engine.PLAN_TTL:
                return {"ok": False, "error": "plan_required",
                        "message": "No valid plan with that plan_id.",
                        "hint": "Call 'plan' first and show the user the summary."}
            if _streaming_now():
                return {"ok": False, "error": "live",
                        "message": "You are live; building a new setup would change what viewers see.",
                        "hint": "Stop the stream first."}
            state = rt.load_state()
            ours = set(state.get("hermes_collections", []))
            if plan.previous_collection not in ours or not state.get("previous_collection"):
                rt.save_state(previous_collection=plan.previous_collection)
            try:
                result = engine.apply_plan(rt.session.call, plan)
            finally:
                rt.plans.pop(plan.plan_id, None)
            rt.save_state(hermes_collections=sorted(ours | {plan.collection}),
                          active_build={"profile": plan.profile, "collection": plan.collection})
            return {"ok": True, **result,
                    "restore_with": "live_build action 'restore'"}

        return {"ok": False, "error": "bad_action", "action": action}

    def profile_tool(args):
        action = args.get("action", "list")
        if action == "list":
            return {"ok": True, "active": rt.settings().active_profile,
                    "profiles": [
                        {"id": p.id, "name": p.name, "description": p.description,
                         "scenes": p.all_scenes(),
                         "audio": [{"role": a.role, "obs_name": a.obs_name} for a in p.audio]}
                        for p in ALL_PROFILES.values()]}
        if action == "switch":
            pid = (args.get("profile") or "").lower()
            if pid not in ALL_PROFILES:
                return {"ok": False, "error": "unknown_profile", "profile": pid,
                        "available": sorted(ALL_PROFILES)}
            # Persist by updating the in-process setting override.  The next
            # ``settings()`` call picks it up when the host config is unchanged.
            rt._active_profile_override = pid  # type: ignore[attr-defined]
            return {"ok": True, "active": pid, "profile": get_profile(pid).name}
        return {"ok": False, "error": "bad_action"}

    # -- profile commands ---------------------------------------------
    def _bind(fn):
        def runner(args):
            return fn(rt, dry_run=bool(args.get("dry_run")))
        runner.__name__ = fn.__name__
        return runner

    table: list[tuple[str, dict, Callable[[dict], dict], bool]] = [
        # core
        ("live_status",        schemas.LIVE_STATUS,        status,        False),
        ("live_connect",       schemas.LIVE_CONNECT,       connect,       False),
        ("live_list_scenes",   schemas.LIVE_LIST_SCENES,   list_scenes,   False),
        ("live_switch_scene",  schemas.LIVE_SWITCH_SCENE,  switch_scene,  True),
        ("live_audio",         schemas.LIVE_AUDIO,         audio,         True),
        ("live_record",        schemas.LIVE_RECORD,        record,        True),
        ("live_replay",        schemas.LIVE_REPLAY,        replay,        True),
        ("live_stream_start",  schemas.LIVE_STREAM_START,  stream_start,  False),
        ("live_stream_stop",   schemas.LIVE_STREAM_STOP,   stream_stop,   False),
        ("live_dry_run",       schemas.LIVE_DRY_RUN,       dry_run,       False),
        ("live_audit",         schemas.LIVE_AUDIT,         audit,         False),
        ("live_profile",       schemas.LIVE_PROFILE,       profile_tool,  False),
        ("live_build",         schemas.LIVE_BUILD,         build_tool,    True),
        ("live_template_import",    schemas.LIVE_TEMPLATE_IMPORT,    template_import,    False),
        ("live_template_analyze",   schemas.LIVE_TEMPLATE_ANALYZE,   template_analyze,   False),
        ("live_template_customize", schemas.LIVE_TEMPLATE_CUSTOMIZE, template_customize, False),
        ("live_template_preview",   schemas.LIVE_TEMPLATE_PREVIEW,   template_preview,   False),
        ("live_template_apply",     schemas.LIVE_TEMPLATE_APPLY,     template_apply,     True),
        ("live_template_restore",   schemas.LIVE_TEMPLATE_RESTORE,   template_restore,   True),
        ("live_asset_fetch",        schemas.LIVE_ASSET_FETCH,        asset_fetch,        True),
        ("live_asset_inspect",      schemas.LIVE_ASSET_INSPECT,      asset_inspect,      False),
        ("live_asset_install",      schemas.LIVE_ASSET_INSTALL,      asset_install,      True),
        ("live_asset_list",         schemas.LIVE_ASSET_LIST,         asset_list,         False),
        ("live_source_resize",      schemas.LIVE_SOURCE_RESIZE,      source_resize,      True),
        ("live_source_move",        schemas.LIVE_SOURCE_MOVE,        source_move,        True),
        ("live_source_filter",      schemas.LIVE_SOURCE_FILTER,      source_filter,      True),
        ("live_audio_volume",       schemas.LIVE_AUDIO_VOLUME,       audio_volume,       True),
        ("live_say",                schemas.LIVE_SAY,                live_say,           True),
        # gaming
        ("live_gaming_start_stream",   schemas.GAMING_START,  _bind(gaming.start_gaming_stream), True),
        ("live_gaming_go_live",        schemas.GAMING_LIVE,   _bind(gaming.go_live),             True),
        ("live_gaming_go_brb",         schemas.GAMING_BRB,    _bind(gaming.go_brb),              True),
        ("live_gaming_go_intermission",schemas.GAMING_INTER,  _bind(gaming.go_intermission),     True),
        ("live_gaming_save_replay",    schemas.GAMING_REPLAY, _bind(gaming.save_replay),         True),
        ("live_gaming_mute_mic",       schemas.GAMING_MMIC,   _bind(gaming.mute_mic),            True),
        ("live_gaming_unmute_mic",     schemas.GAMING_UMIC,   _bind(gaming.unmute_mic),          True),
        ("live_gaming_mute_desktop",   schemas.GAMING_MDESK,  _bind(gaming.mute_desktop),        True),
        ("live_gaming_unmute_desktop", schemas.GAMING_UDESK,  _bind(gaming.unmute_desktop),      True),
        ("live_gaming_end_stream",     schemas.GAMING_END,    _bind(gaming.end_stream),          True),
        # podcast
        ("live_podcast_start",           schemas.PODCAST_START,    _bind(podcast.start_podcast),     True),
        ("live_podcast_show_host",       schemas.PODCAST_HOST,     _bind(podcast.show_host),         True),
        ("live_podcast_show_guest",      schemas.PODCAST_GUEST,    _bind(podcast.show_guest),        True),
        ("live_podcast_show_two_guests", schemas.PODCAST_TWOGUEST, _bind(podcast.show_two_guests),   True),
        ("live_podcast_mute_host",       schemas.PODCAST_MHOST,    _bind(podcast.mute_host),         True),
        ("live_podcast_mute_guest",      schemas.PODCAST_MGUEST,   _bind(podcast.mute_guest),        True),
        ("live_podcast_music_on",        schemas.PODCAST_MUSIC_ON, _bind(podcast.music_on),          True),
        ("live_podcast_music_off",       schemas.PODCAST_MUSIC_OFF,_bind(podcast.music_off),         True),
        ("live_podcast_end",             schemas.PODCAST_END,      _bind(podcast.end_podcast),       True),
        # sport
        ("live_sport_start_stream",    schemas.SPORT_START,   _bind(sport.start_sport_stream),  True),
        ("live_sport_go_live",         schemas.SPORT_LIVE,    _bind(sport.go_live),             True),
        ("live_sport_break_scene",     schemas.SPORT_BREAK,   _bind(sport.break_scene),         True),
        ("live_sport_save_replay",     schemas.SPORT_REPLAY,  _bind(sport.save_replay),         True),
        ("live_sport_show_sponsor",    schemas.SPORT_SPONSOR, _bind(sport.show_sponsor),        True),
        ("live_sport_return_to_live",  schemas.SPORT_RETURN,  _bind(sport.return_to_live),      True),
        ("live_sport_full_time",       schemas.SPORT_FT,      _bind(sport.full_time),           True),
        ("live_sport_mute_commentator",schemas.SPORT_MCOMM,   _bind(sport.mute_commentator),    True),
        ("live_sport_unmute_commentator",schemas.SPORT_UCOMM, _bind(sport.unmute_commentator),  True),
        ("live_sport_end_stream",      schemas.SPORT_END,     _bind(sport.end_sport_stream),    True),
    ]
    wrapped = [(name, schema, _wrap(rt, name, fn, mut)) for name, schema, fn, mut in table]
    # Pre-register every tool by name so live_say can route raw utterances.
    for name, _schema, handler in wrapped:
        registered_tools[name] = handler
    return wrapped
