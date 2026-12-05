"""Tool schemas — the surface the agent sees."""

from __future__ import annotations

_DRY = {
    "type": "boolean",
    "description": "If true, only report what would change; never touch OBS.",
}


def _tool(name: str, description: str, props: dict | None = None, required: list[str] | None = None) -> dict:
    return {
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": props or {},
            "required": required or [],
        },
    }


# -- core tools ---------------------------------------------------------
LIVE_STATUS = _tool(
    "live_status",
    "Snapshot of OBS from Live Director: version, scenes, live scene, streaming / recording / "
    "replay-buffer state, CPU and dropped frames.  Call this first when the user asks what the "
    "stream is doing.",
)

LIVE_CONNECT = _tool(
    "live_connect",
    "Test the connection to OBS WebSocket and report whether authentication is required.  Returns "
    "the OBS version, WebSocket protocol version and whether the host is a loopback address.",
)

LIVE_LIST_SCENES = _tool(
    "live_list_scenes",
    "List OBS scenes (top-to-bottom in the OBS UI) and which one is live.",
)

LIVE_SWITCH_SCENE = _tool(
    "live_switch_scene",
    "Switch the program scene.  Names are matched case-insensitively.",
    {"scene": {"type": "string"}, "dry_run": _DRY},
    ["scene"],
)

LIVE_AUDIO = _tool(
    "live_audio",
    "List audio inputs or mute / unmute / toggle a specific one.",
    {"action": {"type": "string", "enum": ["list", "mute", "unmute", "toggle"]},
     "input": {"type": "string", "description": "Input name (required for mute/unmute/toggle)."},
     "dry_run": _DRY},
    ["action"],
)

LIVE_RECORD = _tool(
    "live_record",
    "Local recording: status, start, stop, pause, resume.  Returns the file path on stop.",
    {"action": {"type": "string", "enum": ["status", "start", "stop", "pause", "resume"]},
     "dry_run": _DRY},
    ["action"],
)

LIVE_REPLAY = _tool(
    "live_replay",
    "Replay buffer: status, start, stop, save.  Save writes the last seconds to disk and returns the path.",
    {"action": {"type": "string", "enum": ["status", "start", "stop", "save"]}, "dry_run": _DRY},
    ["action"],
)

LIVE_STREAM_START = _tool(
    "live_stream_start",
    "REQUEST to start the public live stream.  Running this does NOT start the stream — the user "
    "must type /live confirm themselves.  Show them the readiness report and ask.",
    {},
)

LIVE_STREAM_STOP = _tool(
    "live_stream_stop",
    "REQUEST to stop the public live stream.  Like live_stream_start, the user must confirm.",
    {},
)

LIVE_DRY_RUN = _tool(
    "live_dry_run",
    "Toggle (or set) the plugin-wide dry-run default.  When on, every mutating command is dry-run "
    "unless the caller explicitly passes dry_run: false.",
    {"enabled": {"type": "boolean"}},
)

LIVE_AUDIT = _tool(
    "live_audit",
    "Tail the plugin audit log.  Secrets are redacted.",
    {"n": {"type": "integer", "description": "How many lines to return; default 20."}},
)

LIVE_PROFILE = _tool(
    "live_profile",
    "Switch the active director profile (gaming / podcast / sport) or list profiles and the scenes "
    "each one controls.",
    {"action": {"type": "string", "enum": ["list", "switch"]},
     "profile": {"type": "string", "enum": ["gaming", "podcast", "sport"]}},
    ["action"],
)

LIVE_TEMPLATE_IMPORT = _tool(
    "live_template_import",
    "Bring a design reference into the Live Director.  The source can be a public URL "
    "(https://), a local image path (.png / .jpg / ...), a local HTML file, or a bundled preset "
    "id (preset/gaming-minimalist, preset/podcast-cozy, preset/sport-broadcast).  The plugin "
    "fetches it with execution-type refusal (no .exe/.msi/.dmg), extracts a palette and scene "
    "hints, and returns a template_id you can analyze and customize.  No bytes from the reference "
    "are ever embedded in the user's scene collection — only structure (colors, titles, suggested "
    "scene names) is reused.",
    {"source": {"type": "string",
                "description": "https URL, local file path, or 'preset/<id>'."}},
    ["source"],
)

LIVE_TEMPLATE_ANALYZE = _tool(
    "live_template_analyze",
    "Return what was extracted from the template (palette, scene hints, license notice) and "
    "which overrides are still required or recommended.",
    {"template_id": {"type": "string"}},
    ["template_id"],
)

LIVE_TEMPLATE_CUSTOMIZE = _tool(
    "live_template_customize",
    "Record user overrides on the template so it can be built with the user's channel name, "
    "Discord link, logo, colors, webcam position, etc.  Ask the user ONLY for fields the "
    "analyze step listed as missing_fields.",
    {"template_id":      {"type": "string"},
     "channel_name":     {"type": "string"},
     "discord_url":      {"type": "string"},
     "logo_path":        {"type": "string",
                          "description": "Absolute path to an image the user chose themselves."},
     "colors":           {"type": "object", "additionalProperties": {"type": "string"},
                          "description": "e.g. {\"background\": \"#000000\", \"accent\": \"#FFD700\"}."},
     "game_title":       {"type": "string"},
     "webcam_position":  {"type": "string",
                          "description": "fill, top-left, top-right, bottom-left, bottom-right, "
                                         "center, left-panel, right-panel (Serbian works too)."},
     "chat_position":    {"type": "string"},
     "alert_position":   {"type": "string"},
     "starting_text":    {"type": "string"},
     "ending_text":      {"type": "string"}},
    ["template_id"],
)

LIVE_TEMPLATE_PREVIEW = _tool(
    "live_template_preview",
    "Dry-run: return what live_template_apply WOULD build in OBS from the customized template, "
    "plus a plan_id.  Nothing changes in OBS.  Refuses when required fields are still missing.",
    {"template_id": {"type": "string"}},
    ["template_id"],
)

LIVE_TEMPLATE_APPLY = _tool(
    "live_template_apply",
    "Actually build the template into a NEW OBS scene collection.  Needs the plan_id from "
    "live_template_preview — always show the preview summary to the user first.  The user's "
    "existing scene collection is untouched; live_template_restore switches back to it.",
    {"plan_id": {"type": "string"}},
    ["plan_id"],
)

LIVE_TEMPLATE_RESTORE = _tool(
    "live_template_restore",
    "Switch OBS back to the user's previous scene collection (the one that was active before "
    "any live_template_apply or live_build apply).",
    {},
)

LIVE_ASSET_FETCH = _tool(
    "live_asset_fetch",
    "Download an overlay pack (ZIP), image or video to the plugin's local asset library.  "
    "Works with any direct URL the user provides, or a local path — the plugin does NOT scrape "
    "web pages behind login walls.  Refuses executables and opaque binaries.  If the pack "
    "ships no LICENSE / README, the install step will later refuse unless the user explicitly "
    "passes license_ack=true (meaning they verified the rights themselves).  The asset ends up "
    "in <hermes home>/plugin-data/hermes-live-director/assets/<asset_id>/.",
    {"source": {"type": "string",
                "description": "https URL, file:// URL, or absolute local path."},
     "license_ack": {"type": "boolean",
                     "description": "Set true only when the user has read the rights themselves. "
                                    "Default false: the pack must ship a LICENSE/README."}},
    ["source"],
)

LIVE_ASSET_INSPECT = _tool(
    "live_asset_inspect",
    "Show what was downloaded: file list, size, extracted license text (truncated), detected "
    "license phrases (free_for_personal_use, attribution_required, non_commercial, …) and a "
    "suggested per-role mapping (which file is the Starting Soon overlay, which is the live "
    "camera frame, which is the logo).  Always show the license to the user before install.",
    {"asset_id": {"type": "string"}},
    ["asset_id"],
)

LIVE_ASSET_INSTALL = _tool(
    "live_asset_install",
    "Wire one file from a fetched asset pack into a template as a local logo / background / "
    "overlay.  The template's preview + apply then builds the actual OBS source (image_source "
    "or image for static, media_source for .webm / .mp4).  Refuses to install when the pack "
    "ships no LICENSE and the user has not acknowledged the rights.",
    {"asset_id":     {"type": "string"},
     "template_id":  {"type": "string"},
     "role":         {"type": "string",
                      "description": "logo, live_frame, starting_overlay, brb_overlay, "
                                     "ending_overlay, background, alert, transition.  "
                                     "If omitted, the plugin picks the best match from filenames."},
     "file":         {"type": "string",
                      "description": "Optional specific file (relative to the asset dir)."}},
    ["asset_id", "template_id"],
)

LIVE_ASSET_LIST = _tool(
    "live_asset_list",
    "List every pack already downloaded into the plugin's asset library.",
    {},
)

LIVE_SOURCE_RESIZE = _tool(
    "live_source_resize",
    "Resize a source (camera, logo, chat) in a scene.  The scale is a fraction of the canvas: "
    "0.3 = roughly a quarter of the screen, 1.0 = fullscreen.  Falls back to the live scene when "
    "'scene' is omitted; falls back to the 'Webcam' source when 'source' is omitted.  Voice-friendly.",
    {"source": {"type": "string",
                "description": "Source name (e.g. 'Webcam', 'Logo'). Defaults to 'Webcam'."},
     "scale":  {"type": "number", "description": "0.05 - 1.0.  Defaults to 0.3."},
     "scene":  {"type": "string", "description": "Scene name.  Defaults to the live scene."},
     "dry_run": _DRY},
    [],
)

LIVE_SOURCE_MOVE = _tool(
    "live_source_move",
    "Move a source to a preset position in a scene.  Positions: top-left, top-right, bottom-left, "
    "bottom-right, center, fill.  Voice-friendly.",
    {"source":   {"type": "string"},
     "position": {"type": "string",
                  "enum": ["fill", "top-left", "top-right", "bottom-left", "bottom-right", "center"]},
     "scene":    {"type": "string"},
     "dry_run":  _DRY},
    ["position"],
)

LIVE_SOURCE_FILTER = _tool(
    "live_source_filter",
    "Adjust one color-correction field on a source: brightness, contrast, saturation, hue_shift, "
    "or gamma.  Pass a delta between -1 and +1 (0.15 is a normal nudge) OR reset: true to put the "
    "filter back to defaults.  The plugin creates a single 'Hermes Live Director Color' filter on "
    "the source on first use and updates it on subsequent calls.",
    {"source":  {"type": "string"},
     "setting": {"type": "string",
                 "enum": ["brightness", "contrast", "saturation", "hue_shift", "gamma"]},
     "delta":   {"type": "number"},
     "reset":   {"type": "boolean"},
     "dry_run": _DRY},
    [],
)

LIVE_AUDIO_VOLUME = _tool(
    "live_audio_volume",
    "Change the volume of an audio input in dB.  Pass volume_db for an absolute setting or "
    "delta_db for a relative change (e.g. +3).  'louder' / 'quieter' in natural language map to "
    "delta_db of +3 / -3.",
    {"input":     {"type": "string", "description": "e.g. 'Mic/Aux', 'Desktop Audio'."},
     "volume_db": {"type": "number"},
     "delta_db":  {"type": "number"},
     "dry_run":   _DRY},
    ["input"],
)

LIVE_SAY = _tool(
    "live_say",
    "Natural-language entry point for voice control.  Hands a raw English utterance (Hermes "
    "Desktop's speech-to-text output) to the plugin's intent router; the router resolves it to "
    "one existing tool (live_gaming_go_brb, live_source_resize, ...) and executes it. Returns "
    "the resolved intent, confidence, args, and the executed tool's result.  Ambiguous or empty "
    "utterances are refused with a short clarification question.  Destructive intents "
    "(stream_start / stream_stop) are REQUESTED, not fired; the user still types /live confirm.",
    {"utterance": {"type": "string",
                   "description": "Raw transcript of what the user said.  No formatting needed."},
     "dry_run":   {"type": "boolean",
                   "description": "Resolve only; report what would run without executing."}},
    ["utterance"],
)

LIVE_BUILD = _tool(
    "live_build",
    "Build a whole OBS scene collection from a bundled profile (gaming / podcast / sport) in one "
    "planned, confirmed step.  It never edits the user's existing collection: it creates a NEW "
    "collection (e.g. 'Hermes Live Director - Gaming') and remembers the user's previous "
    "collection for 'restore'.  Actions: 'list' returns the available profiles with their "
    "variables and movable sources; 'plan' is a dry run that returns everything that would be "
    "created plus a plan_id (nothing changes); 'apply' needs the plan_id from 'plan' and actually "
    "builds the collection (always show the plan summary to the user first!); 'restore' switches "
    "back to the user's previous collection.",
    {"action":   {"type": "string", "enum": ["list", "plan", "apply", "restore"]},
     "profile":  {"type": "string",
                  "description": "Profile id, e.g. 'gaming', 'podcast' or 'sport'."},
     "variables": {"type": "object", "additionalProperties": {"type": "string"},
                   "description": "Override text / colors, e.g. {\"background\": \"#0F172A\", "
                                  "\"home\": \"Partizan\", \"away\": \"Novi Sad\"}."},
     "positions": {"type": "object", "additionalProperties": {"type": "string"},
                   "description": "Move movable sources by preset, e.g. {\"Webcam\": \"top-left\"}. "
                                  "Presets: fill, top-left, top-right, bottom-left, bottom-right, "
                                  "center, left-panel, right-panel. Serbian also works: 'gore desno'."},
     "plan_id":   {"type": "string",
                   "description": "Required for action 'apply'; returned by 'plan'."}},
    ["action"],
)


# -- high-level profile commands.  All share the same {dry_run} schema. ---
def _profile_cmd(name: str, desc: str) -> dict:
    return _tool(name, desc, {"dry_run": _DRY})


# Gaming
GAMING_START   = _profile_cmd("live_gaming_start_stream",   "Gaming: switch to 'Starting Soon' and request go-live (user confirms).")
GAMING_LIVE    = _profile_cmd("live_gaming_go_live",        "Gaming: switch to the 'Gaming Live' scene.")
GAMING_BRB     = _profile_cmd("live_gaming_go_brb",         "Gaming: switch to 'Gaming BRB'.")
GAMING_INTER   = _profile_cmd("live_gaming_go_intermission","Gaming: switch to 'Gaming Intermission'.")
GAMING_REPLAY  = _profile_cmd("live_gaming_save_replay",    "Gaming: save the last clip from the replay buffer.")
GAMING_MMIC    = _profile_cmd("live_gaming_mute_mic",       "Gaming: mute the microphone.")
GAMING_UMIC    = _profile_cmd("live_gaming_unmute_mic",     "Gaming: unmute the microphone.")
GAMING_MDESK   = _profile_cmd("live_gaming_mute_desktop",   "Gaming: mute desktop audio.")
GAMING_UDESK   = _profile_cmd("live_gaming_unmute_desktop", "Gaming: unmute desktop audio.")
GAMING_END     = _profile_cmd("live_gaming_end_stream",     "Gaming: switch to 'Ending' and request stop-stream.")

# Podcast
PODCAST_START    = _profile_cmd("live_podcast_start",             "Podcast: switch to 'Starting Soon' and start local recording.")
PODCAST_HOST     = _profile_cmd("live_podcast_show_host",         "Podcast: switch to 'Host Only'.")
PODCAST_GUEST    = _profile_cmd("live_podcast_show_guest",        "Podcast: switch to 'Host and Guest'.")
PODCAST_TWOGUEST = _profile_cmd("live_podcast_show_two_guests",   "Podcast: switch to 'Two Guests'.")
PODCAST_MHOST    = _profile_cmd("live_podcast_mute_host",         "Podcast: toggle the host microphone.")
PODCAST_MGUEST   = _profile_cmd("live_podcast_mute_guest",        "Podcast: toggle the guest microphone.")
PODCAST_MUSIC_ON = _profile_cmd("live_podcast_music_on",          "Podcast: unmute the 'Music' source.")
PODCAST_MUSIC_OFF= _profile_cmd("live_podcast_music_off",         "Podcast: mute the 'Music' source.")
PODCAST_END      = _profile_cmd("live_podcast_end",               "Podcast: switch to 'Outro' and stop recording.")

# Sport
SPORT_START   = _profile_cmd("live_sport_start_stream",   "Sport: switch to 'Starting Soon', start replay buffer, request go-live.")
SPORT_LIVE    = _profile_cmd("live_sport_go_live",        "Sport: switch to 'Sport Live'.")
SPORT_BREAK   = _profile_cmd("live_sport_break_scene",    "Sport: switch to 'Sport Break'.")
SPORT_REPLAY  = _profile_cmd("live_sport_save_replay",    "Sport: save the last replay clip.")
SPORT_SPONSOR = _profile_cmd("live_sport_show_sponsor",   "Sport: switch to 'Sponsor Scene'.")
SPORT_RETURN  = _profile_cmd("live_sport_return_to_live", "Sport: switch back to 'Sport Live'.")
SPORT_FT      = _profile_cmd("live_sport_full_time",      "Sport: switch to 'Full Time'.")
SPORT_MCOMM   = _profile_cmd("live_sport_mute_commentator","Sport: mute the commentator mic.")
SPORT_UCOMM   = _profile_cmd("live_sport_unmute_commentator","Sport: unmute the commentator mic.")
SPORT_END     = _profile_cmd("live_sport_end_stream",     "Sport: switch to 'Full Time' and request stop-stream.")
