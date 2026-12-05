"""/live slash command — the one place a human can start or stop the stream.

This file sits at the package root to match the pattern used by the
stream-director plugin and because Hermes registers one command per
plugin.  The high-level, per-profile command *functions* live in the
``commands/`` package (gaming.py, podcast.py, sport.py) and are called
from the agent tools, not the slash command.
"""

from __future__ import annotations

import json

HELP = """/live -- Hermes Live Director
  /live status                    quick OBS snapshot
  /live profile [gaming|podcast|sport]
  /live scenes                    list OBS scenes
  /live scene <name>              switch program scene
  /live build list                show the three bundled profile specs
  /live build plan <profile>      dry-run: what would be created
  /live build apply <plan_id>     actually build the collection
  /live build restore             switch back to the previous collection
  /live template import <src>     import a URL / image / preset reference
  /live template analyze <id>     what was extracted + what is missing
  /live template customize <id>   key=value ...  (channel_name, discord_url, logo_path ...)
  /live template preview <id>     dry-run: new collection from template + overrides
  /live template apply <plan_id>  actually build the template's new collection
  /live template restore          switch back to the previous collection
  /live asset fetch <src> [ack]   download overlay ZIP / image / video
  /live asset inspect <aid>       show license + per-role file mapping
  /live asset install <aid> <tid> wire one file into a template
  /live asset list                show downloaded packs
  /live confirm                   confirm the pending start/stop stream
  /live cancel                    cancel the pending start/stop stream
  /live start                     start the public stream (human-typed, no extra confirm)
  /live stop                      stop the public stream (human-typed)
  /live audit [N]                 last N audit lines (default 20)"""


def _fmt_status(r: dict) -> str:
    if not r.get("ok"):
        hint = r.get("hint", "")
        return f"[X] {r.get('message') or r.get('error')} {hint}".strip()
    live = "[LIVE]" if r["streaming"]["active"] else "[off]"
    rec = " + REC" if r["recording"]["active"] else ""
    rb = " + replay" if r.get("replay_buffer", {}).get("active") else ""
    return (f"{live}{rec}{rb}  scene: {r['live_scene']}  "
            f"CPU {r['performance']['cpu_pct']}%  {r['performance']['fps']} fps  "
            f"OBS {r['obs']['version']}")


def handle(rt, tools_by_name: dict, raw: str = "") -> str:
    parts = (raw or "").strip().split()
    sub = parts[0].lower() if parts else "help"
    rest = parts[1:]

    if sub in ("help", "-h", "--help"):
        return HELP
    if sub == "status":
        return _fmt_status(json.loads(tools_by_name["live_status"]({})))
    if sub == "scenes":
        r = json.loads(tools_by_name["live_list_scenes"]({}))
        if not r.get("ok"):
            return f"[X] {r.get('message')}"
        line = ", ".join(f"*{n}*" if n == r["live_scene"] else n for n in r["scenes"])
        return f"scenes: {line}"
    if sub == "scene":
        if not rest:
            return "usage: /live scene <name>"
        r = json.loads(tools_by_name["live_switch_scene"]({"scene": " ".join(rest)}))
        if not r.get("ok"):
            return f"[X] {r.get('error')}: {r.get('message') or r}"
        return f"scene -> {r.get('live_scene')}"
    if sub == "profile":
        if not rest:
            r = json.loads(tools_by_name["live_profile"]({"action": "list"}))
            lines = [f"active: {r.get('active', '?')}"]
            for p in r.get("profiles", []):
                lines.append(f"  {p['id']:7s} {p['name']} -- {p['description']}")
            return "\n".join(lines)
        r = json.loads(tools_by_name["live_profile"]({"action": "switch", "profile": rest[0]}))
        if not r.get("ok"):
            return f"[X] {r.get('error')}: {r.get('message', '')} (available: {r.get('available')})"
        return f"active profile -> {r['active']}"
    if sub == "confirm":
        p = rt.confirm.take()
        if not p:
            return "Nothing is waiting for confirmation (requests expire after 5 minutes)."
        res = rt.execute_stream(p["action"], actor="user")
        if res.get("ok"):
            if p["action"] == "start":
                return "[LIVE] you are live.  Say 'stop the stream' then /live confirm to end."
            return "[stopped] stream has ended."
        return f"[X] {res.get('error')}: {res.get('message')}"
    if sub == "cancel":
        return "Cancelled." if rt.confirm.clear() else "Nothing to cancel."
    if sub in ("start", "stop"):
        rt.confirm.clear()
        res = rt.execute_stream(sub, actor="user")
        if res.get("ok"):
            return f"stream {sub}: ok"
        return f"[X] {res.get('error')}: {res.get('message')}"
    if sub == "asset":
        if not rest:
            return ("usage: /live asset fetch <src> [ack=true] | inspect <id> | "
                    "install <aid> <tid> [role=X] [file=Y] | list")
        op = rest[0].lower()
        if op == "list":
            r = json.loads(tools_by_name["live_asset_list"]({}))
            if not r.get("assets"):
                return "No assets downloaded yet."
            lines = ["Downloaded assets:"]
            for a in r["assets"]:
                lines.append(f"  * {a['id']}  {a['kind']:5s}  files={a['file_count']}  "
                             f"size={a['size_bytes']//1024}KB  license={a.get('license_source') or 'NONE'}")
            return "\n".join(lines)
        if op == "fetch":
            if len(rest) < 2:
                return "usage: /live asset fetch <url-or-path> [ack=true]"
            ack = any(p.lower() in ("ack=true", "license_ack=true", "ack") for p in rest[2:])
            src = rest[1]
            r = json.loads(tools_by_name["live_asset_fetch"]({"source": src, "license_ack": ack}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            return (f"Fetched {r['asset_id']} ({r['kind']}, {r['file_count']} files, "
                    f"{r['size_bytes']//1024} KB)\n"
                    f"  license: {r.get('license_source') or 'NONE (install needs ack=true)'}\n"
                    f"  attribution_required: {r.get('attribution_required')}\n"
                    f"  next: /live asset inspect {r['asset_id']}")
        if op == "inspect":
            if len(rest) < 2:
                return "usage: /live asset inspect <asset_id>"
            r = json.loads(tools_by_name["live_asset_inspect"]({"asset_id": rest[1]}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            roles = r.get("suggested_roles") or {}
            role_lines = "\n    ".join(f"{role}: {files[:3]}" for role, files in roles.items())
            lic = (r.get("license_text") or "")[:800]
            return (f"Asset {r['id']}  ({r['kind']}, {r['file_count']} files, "
                    f"{r['size_bytes']//1024} KB)\n"
                    f"  license_source: {r.get('license_source') or 'NONE'}\n"
                    f"  phrases       : {r.get('license_phrases', [])}\n"
                    f"  attribution_required: {r.get('attribution_required')}\n"
                    f"  license_text  : {lic!r}\n"
                    f"  suggested_roles:\n    {role_lines}")
        if op == "install":
            if len(rest) < 3:
                return "usage: /live asset install <asset_id> <template_id> [role=X] [file=Y]"
            args = {"asset_id": rest[1], "template_id": rest[2]}
            for kv in rest[3:]:
                if "=" in kv:
                    k, _, v = kv.partition("=")
                    args[k.strip()] = v.strip()
            r = json.loads(tools_by_name["live_asset_install"](args))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            return (f"Installed {r['asset_id']} file {r['file']!r} as {r['role']}.\n"
                    f"  wired_as: {r['wired_as']} -> {r['absolute_path']}\n"
                    f"  template missing fields: {r.get('template_missing') or '(none)'}")
        return f"[X] unknown subcommand: {op}"
    if sub == "template":
        if not rest:
            return ("usage: /live template import <source> | analyze <id> | "
                    "customize <id> <key=value> ... | preview <id> | apply <plan_id> | restore")
        op = rest[0].lower()
        if op == "import":
            if len(rest) < 2:
                return "usage: /live template import <url-or-path-or-preset>"
            r = json.loads(tools_by_name["live_template_import"]({"source": " ".join(rest[1:])}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            miss = ", ".join(r.get("missing_fields") or []) or "(none)"
            return (f"Imported template {r['template_id']} - {r['title']}\n"
                    f"  source: {r['source_kind']}\n"
                    f"  palette: {' '.join(r.get('palette', [])[:5])}\n"
                    f"  scenes: {r.get('scenes', [])}\n"
                    f"  missing fields: {miss}\n"
                    f"  license: {r.get('license_notice','')}")
        if op == "analyze":
            if len(rest) < 2:
                return "usage: /live template analyze <id>"
            r = json.loads(tools_by_name["live_template_analyze"]({"template_id": rest[1]}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            miss = ", ".join(r.get("missing_fields") or []) or "(none)"
            overrides = r.get("overrides") or {}
            lines = [f"Template {r['id']} - {r['title']}",
                     f"  palette: {' '.join(r.get('palette', [])[:5])}",
                     f"  scenes: {r.get('scenes', [])}",
                     f"  missing: {miss}",
                     f"  overrides set: {sorted(overrides)}"]
            return "\n".join(lines)
        if op == "customize":
            if len(rest) < 3:
                return "usage: /live template customize <id> key=value ..."
            args = {"template_id": rest[1]}
            for kv in rest[2:]:
                if "=" not in kv:
                    return f"[X] bad pair {kv!r}; expected key=value"
                k, _, v = kv.partition("=")
                args[k.strip()] = v.strip()
            r = json.loads(tools_by_name["live_template_customize"](args))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            return f"Updated. missing_fields: {r.get('missing_fields') or '(none)'}"
        if op == "preview":
            if len(rest) < 2:
                return "usage: /live template preview <id>"
            r = json.loads(tools_by_name["live_template_preview"]({"template_id": rest[1]}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')} ({', '.join(r.get('missing_fields') or [])})"
            return (f"PREVIEW {r['plan_id']}  (new collection: {r['collection']})\n"
                    + r.get("summary", "") + f"\n\nApply with: /live template apply {r['plan_id']}")
        if op == "apply":
            if len(rest) < 2:
                return "usage: /live template apply <plan_id>"
            r = json.loads(tools_by_name["live_template_apply"]({"plan_id": rest[1]}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            return (f"Built '{r['collection']}' (live scene: {r['live_scene']}).\n"
                    f"  previous: '{r.get('previous_collection')}'  -- restore with /live template restore")
        if op == "restore":
            r = json.loads(tools_by_name["live_template_restore"]({}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            if not r.get("changed"):
                return f"Already on '{r.get('collection')}'."
            return f"Switched back to '{r.get('collection')}'."
        return f"[X] unknown subcommand: {op}"
    if sub == "build":
        if not rest:
            return "usage: /live build list | plan <profile> | apply <plan_id> | restore"
        op = rest[0].lower()
        if op == "list":
            r = json.loads(tools_by_name["live_build"]({"action": "list"}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            lines = ["Bundled profile specs (live_build apply builds them):"]
            for p in r.get("profiles", []):
                lines.append(f"  * {p['id']:7s} -> '{p['collection']}'  "
                             f"({len(p['scenes'])} scenes, {len(p['movable_sources'])} movable)")
            lines.append("")
            lines.append("Positions: " + ", ".join(r.get("positions", [])))
            return "\n".join(lines)
        if op == "plan":
            if len(rest) < 2:
                return "usage: /live build plan <gaming|podcast|sport>"
            r = json.loads(tools_by_name["live_build"]({"action": "plan", "profile": rest[1]}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            return (f"PLAN {r['plan_id']}  (collection: {r['collection']})\n"
                    + r.get("summary", "") + "\n\nTo build it: /live build apply " + r["plan_id"])
        if op == "apply":
            if len(rest) < 2:
                return "usage: /live build apply <plan_id>"
            r = json.loads(tools_by_name["live_build"]({"action": "apply", "plan_id": rest[1]}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')} ({r.get('hint','')})"
            notes = "\n  ".join(r.get("notes") or [])
            return (f"Built '{r['collection']}'  (live scene: {r['live_scene']}).\n"
                    f"  previous: '{r.get('previous_collection')}' -- restore with /live build restore"
                    + (f"\n  notes:\n  {notes}" if notes else ""))
        if op == "restore":
            r = json.loads(tools_by_name["live_build"]({"action": "restore"}))
            if not r.get("ok"):
                return f"[X] {r.get('error')}: {r.get('message','')}"
            if not r.get("changed"):
                return f"Already on '{r.get('collection')}'."
            return f"Switched back to '{r.get('collection')}'."
        return "usage: /live build list | plan <profile> | apply <plan_id> | restore"
    if sub == "audit":
        n = int(rest[0]) if rest and rest[0].isdigit() else 20
        rows = rt.audit.tail(n)
        if not rows:
            return "No actions logged yet."
        lines = []
        for r in rows:
            lines.append(
                f"{r.get('ts', '?')}  {r.get('actor', '?'):6s}  "
                f"{r.get('tool', '?'):30s}  "
                f"{'DRY ' if r.get('dry_run') else '    '}"
                f"{'ok' if r.get('ok') else (r.get('error') or 'fail')}"
            )
        return "\n".join(lines)
    return HELP
