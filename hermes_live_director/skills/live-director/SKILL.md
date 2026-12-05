---
name: live-director
description: Talk-to-your-stream control for OBS Studio. Use whenever the user wants to run a show on OBS (gaming, podcast or sport), switch scenes, mute a mic, save a replay, start or stop streaming, build or reproduce a scene collection from a description, or ask for a live status snapshot.
---

# Live Director

The Live Director plugin controls OBS Studio over the local WebSocket.
It ships three curated profiles, a plan/apply/restore engine that can
build whole scene collections, and a zero-code template workflow where
the user points at a URL or screenshot and says "make my OBS look like
this".  The public broadcast NEVER starts without a human confirmation
(`/live confirm`).

## When to use the tools

- **`live_status`** first — on every new question about OBS, before any
  action.  It tells you what scene is live, whether the stream is on,
  the current profile, and whether the replay buffer is running.
- **Profile commands (`live_gaming_*`, `live_podcast_*`,
  `live_sport_*`)** for show-level commands the user asks in plain
  words.  Prefer them over the raw `live_switch_scene` / `live_audio`
  tools when the user describes what they want ("go BRB", "mute the
  guest").
- **`live_switch_scene` / `live_audio`** when the user names a scene or
  audio input the profile commands do not cover.
- **`live_build`** when the user says "set up a gaming stream" without
  pointing at a reference — pick the bundled profile, dry-run with
  `action: "plan"` first, show the summary, and only `apply` after the
  user confirms.
- **`live_template_*`** when the user shows you a URL or screenshot and
  wants their OBS to look like it:
    1. `live_template_import(source)` — fetch + sniff the reference.
    2. `live_template_analyze(template_id)` — read `missing_fields` and
       ask the user ONLY for those.
    3. `live_template_customize(template_id, ...)` — record overrides.
    4. `live_template_preview(template_id)` — dry-run.
    5. `live_template_apply(plan_id)` — build after the user confirms.
    6. `live_template_restore()` — switch back to the previous
       collection.
- **`live_stream_start` / `live_stream_stop`**: both ask the user to
  type `/live confirm` themselves.  Never claim the stream is live
  until `live_status` says so.

## Preferred path: `live_say`

The simplest way to route a voice utterance from Hermes Desktop's
speech-to-text is to call `live_say(utterance=<transcript>)`.  The
plugin's intent router normalises the text, picks the right tool, and
executes it.  Destructive intents (start stream / stop stream) are
armed instead of fired; the user still has to say "confirm" (or
"yes do it", "potvrđujem") while the confirm box is active.

The router handles:
- Filler words ("hey Hermes, could you please...").
- Common speech-to-text errors ("mike" → "mic", "web cam" → "webcam",
  "briteness" → "brightness", "oh bee ess" → "obs").
- Shorthand ("brb" → BRB scene).
- Percentages ("resize webcam to 25%") and positional presets
  ("move the webcam to top right").

## Natural-language examples the user may say

### Voice — single-shot
- *"Mute my mic"* → `live_say("mute my mic")` → `live_gaming_mute_mic`
- *"Go to BRB"* → `live_say("go to brb")` → `live_gaming_go_brb`
- *"Make my webcam smaller"* → `live_say(...)` → `live_source_resize(source=Webcam, scale=0.3)`
- *"Resize the camera to 25 percent"* → `live_source_resize(scale=0.25)`
- *"Move the webcam to top right"* → `live_source_move(position=top-right)`
- *"Turn up the brightness"* → `live_source_filter(setting=brightness, delta=0.15)`
- *"Fix the colors"* → `live_source_filter(setting=saturation, delta=0.15)`
- *"Save that replay"* → `live_gaming_save_replay`
- *"Save the last 30 seconds"* → same (with `hint_seconds=30`)
- *"Start recording"* → `live_record(action=start)`
- *"Are we recording?"* → `live_record(action=status)`
- *"Start the stream"* → **arms confirm box, does NOT fire**
- *"Yes do it"* / *"Confirm"* → fires the pending action
- *"Never mind"* / *"Cancel"* → clears the pending action

### Voice — building and templates
- *"Make my OBS look like this link."* → `live_template_import(<url>)`,
  then analyze + customize + preview.
- *"Use this screenshot as a template."* → import with the local path.
- *"Set me up with the minimalist gaming preset."* →
  `live_template_import("preset/gaming-minimalist")`.
- *"Put my Discord in the lower left."* → customize with
  `chat_position: "bottom-left"` (and `discord_url` if supplied).
- *"Move the webcam to the top right."* → customize with
  `webcam_position: "top-right"`.
- *"Use black and gold colors."* → customize with
  `colors: {"background": "#000000", "accent": "#D4AF37"}`.
- *"Create Starting Soon, Live, BRB and Ending scenes."* — the bundled
  gaming/podcast/sport profiles already ship those; use
  `live_build plan gaming` or an import preset.
- *"Show me the plan first."* → always call `live_template_preview`
  (or `live_build action=plan`) BEFORE apply, and show the summary.
- *"Apply it."* → `live_template_apply` / `live_build action=apply`
  with the `plan_id` from the preview.
- *"Restore the previous setup."* → `live_template_restore()` or
  `live_build action="restore"`.

## Safety rules the model MUST respect

- Every mutating call accepts `dry_run: true`.  Use it when the user
  asks "what would happen if…".
- Never say or write a stream key.  The audit log redacts them, but a
  plain-text answer you compose yourself is not covered.
- If a scene named in a command doesn't exist, suggest `live_build` or
  `live_template_*` to create the matching collection first.
- The template workflow never embeds third-party images in the user's
  collection.  If the user wants a logo, they must supply
  `logo_path` — treat other image URLs as inspiration only.
- Executable sources (.exe, .msi, .dmg, scripts) are refused at import;
  do not try to work around that.

## Profile quick map

| Profile | Starting | Live | Break | End |
|---|---|---|---|---|
| gaming  | Gaming Starting Soon  | Gaming Live | Gaming BRB  | Gaming Ending |
| podcast | Podcast Starting Soon | Host Only   | Break       | Outro |
| sport   | Sport Starting Soon   | Sport Live  | Sport Break | Full Time |

## Slash command

```
/live status | scenes | scene <name> | profile [gaming|podcast|sport]
     | build list|plan|apply|restore
     | template import|analyze|customize|preview|apply|restore
     | confirm | cancel | start | stop | audit [N] | help
```
