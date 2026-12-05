# Hermes Live Director

**Tagline**: *Hermes turns natural language into safe, reversible OBS
actions.*

**One sentence**: a Hermes Agent plugin that lets you run a live OBS show —
Gaming, Podcast or Sport — by talking to Hermes, with safety rails that
keep the public broadcast under a human's finger.

> Status: **0.1.0 Hackday MVP.**  Windows-first, works wherever OBS runs.

## What's really in the MVP (and what isn't)

Being honest up front so the demo and the Q&A can breathe.

| In this MVP | Future work |
|---|---|
| Natural-language intent router (English only, deterministic regex) | Multimodal screenshot analysis (pixel-level style matching) |
| Voice-first OBS actions through `live_say(utterance)` | Multi-language intent (Serbian / Croatian / …) |
| Scene build engine with `plan` → `apply` → `restore` from JSON specs | Site-specific adapters for Hexeum / Own3D (today: any direct URL / local ZIP) |
| Template import from URL / screenshot / preset (palette + scene hints only) | LLM-powered style matching ("anime style", "retro look") |
| Overlay-pack fetch + license gate + role-classified install | A polished Desktop control deck (today: a status chip + settings page) |
| 170 tests covering intent router, engine, templates, assets, redaction | A webapp dashboard beyond the chat surface |
| Human-only go-live, dry-run everywhere, append-only redacted audit log | Multi-user / cloud deployment |

The template workflow uses **deterministic analysis** (CSS color scan,
OpenGraph title, scene-name keyword hints) and **safe adaptation** — it
reuses only *structure* from the reference (palette, suggested scene
names) and lets the user supply their own binary assets.  Multimodal
style matching is planned for the next version, not claimed today.

## Who it's for

- Solo streamers who want OBS to feel like a director instead of a mixing
  console.
- Podcasters who want hands-free scene changes between host and guest.
- Sport producers who need Live/Break/Replay/Sponsor/Full Time without
  taking their hands off the game.

## What it does

Three curated **profiles**, each with its own scene layout and a matching
command set the agent can call:

| Profile | Scenes | High-level commands |
|---|---|---|
| **Gaming**  (priority 1) | Starting Soon, Live, BRB, Intermission, Replay, Fullscreen, Ending | `start_stream`, `go_live`, `go_brb`, `go_intermission`, `save_replay`, `mute_mic`, `unmute_mic`, `mute_desktop`, `unmute_desktop`, `end_stream` |
| **Podcast** (priority 2) | Starting Soon, Host Only, Host and Guest, Two Guests, Full Layout, Break, Outro | `start`, `show_host`, `show_guest`, `show_two_guests`, `mute_host`, `mute_guest`, `music_on`, `music_off`, `end` |
| **Sport**   (priority 3) | Starting Soon, Live, Break, Replay, Full Time, Sponsor Scene | `start_stream`, `go_live`, `break_scene`, `save_replay`, `show_sponsor`, `return_to_live`, `full_time`, `mute_commentator`, `unmute_commentator`, `end_stream` |

Underneath, Hermes also has the raw OBS tools (`live_switch_scene`,
`live_audio`, `live_record`, `live_replay`, …) so you can reach for
anything the curated commands don't cover.

## Architecture

```
plugin.yaml                 manifest, config schema, capability declaration
hermes_live_director/
  __init__.py               Hermes register() — wires everything up
  runtime.py                settings + session + audit + confirm box
  slash.py                  /live slash command handler
  tools.py                  Hermes tool table (57 tools)
  engine.py                 plan / apply / restore scene-building engine
  templates.py              zero-code URL / screenshot / preset template import
  assets.py                 free-overlay-pack fetch + license gate + install
  intent.py                 natural-language intent router for live_say
  schemas.py                tool parameter schemas (what the agent sees)
  config.py                 settings loader (ENV, Hermes host, .env.local)
  safety.py                 name sanitiser, ConfirmBox for go-live
  redact.py                 stream-key redaction (Twitch/YT/FB/Kick/RTMP)
  audit.py                  append-only JSONL audit log (5 MB rotation)
  logging_utils.py          redaction-aware log wrapper
  models.py                 small dataclasses shared across modules
  obs/
    ws.py                   stdlib WebSocket client (RFC 6455)
    client.py               obs-websocket 5.x transport + session
    adapter.py              high-level OBS verbs with dry-run
    mock.py                 in-memory MockSession for tests / smoke
  profiles/
    schemas.py              Profile + SceneMap + AudioRole dataclasses
    gaming.py / podcast.py / sport.py
  commands/
    common.py               run_switch_to_logical, run_audio_action
    gaming.py / podcast.py / sport.py
  desktop/
    manifest.json, plugin.js  (Desktop status strip, polls live_status)
  skills/live-director/SKILL.md
configs/                    YAML overrides per profile + test.yaml
scripts/                    backup_obs.ps1, create_test_obs_profile.ps1, smoke_test.ps1
tests/                      7 pytest files, 70 tests, mock-only
docs/                       architecture.md, demo-script.md, troubleshooting.md
```

## Install

1. **OBS:** *Tools → WebSocket Server Settings →* enable the server + auth.
   *Show Connect Info* → copy the password.
2. **Hermes:** copy this folder to `~/.hermes/plugins/hermes-live-director/`
   (Windows: `%APPDATA%\hermes\plugins\hermes-live-director`) and run:
   ```bash
   hermes plugins enable hermes-live-director
   ```
   Or, from a checkout:
   ```bash
   hermes plugins validate .
   hermes plugins doctor . --ci
   ```
3. **Password:** Hermes Desktop → **Settings → Plugins → Hermes Live
   Director**, or put `OBS_WEBSOCKET_PASSWORD=…` in `~/.hermes/.env`, or in
   this folder's `.env.local` (gitignored — see `.env.example`).
4. Restart Hermes.  Say *"what's my OBS doing?"* to try it.

## Configuration

All settings are in `plugin.yaml` → `config_schema`:

| Key | Default | What it controls |
|---|---|---|
| `host` | `127.0.0.1` | OBS WebSocket host (loopback unless `allow_remote`) |
| `port` | `4455` | OBS WebSocket port |
| `password` | *(secret)* | from `OBS_WEBSOCKET_PASSWORD` env or Hermes secret store |
| `allow_remote` | `false` | allow a non-loopback host |
| `require_human_confirm` | `true` | `/live start` / `/live stop` need `/live confirm` |
| `timeout_seconds` | `5` | OBS request timeout |
| `dry_run_default` | `false` | if on, every mutating call is dry-run unless overridden |
| `active_profile` | `gaming` | one of `gaming` / `podcast` / `sport` |

## Safety

- **The agent cannot go live by itself.**  `live_stream_start` and
  `live_stream_stop` only *arm* a confirm box; the human types
  `/live confirm` within 5 minutes.
- **Stream keys never reach the model or the log.**  Every tool result and
  audit line passes through the redactor (`redact.py`), which recognises
  Twitch, YouTube, Facebook, Kick and RTMP tail-segment keys plus any
  field named `password`, `key`, `token`, …
- **Loopback only by default.**  A remote OBS host is refused unless
  `allow_remote` is on and the user set it.
- **Dry-run everywhere.**  Every mutating tool accepts `dry_run: true` and
  returns a before → after diff.
- **Audit log.**  `<HERMES_HOME>/plugin-data/hermes-live-director/audit.jsonl`
  grows append-only; the file is rotated once past 5 MB.  Show the last
  entries with `/live audit [N]`.
- **Read-only hardening of the OBS escape hatch.**  Even if the base
  Stream Director tool pattern is reused, `live_dry_run` and `live_audit`
  cannot send anything to OBS.

## Backup OBS first

Before touching OBS ever, run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/backup_obs.ps1
```

The backup goes to `%USERPROFILE%\Documents\HermesLiveDirectorBackups\`
and is also zipped and SHA-256 hashed so you can prove it came back intact.

## Example conversation

> **You:** What's OBS doing?
> **Hermes:** *(calls `live_status`)* Live scene is **Gaming Starting
> Soon**; not streaming; replay buffer off; CPU 12 %, 60 fps.
>
> **You:** Start the gaming stream.
> **Hermes:** *(calls `live_gaming_start_stream`)* I set the scene to
> Gaming Starting Soon and *armed* the go-live.  Type `/live confirm` when
> you're ready.
>
> **You:** `/live confirm`
> **Hermes:** 🔴 You are LIVE.
>
> **You:** Mute my mic for a sec.
> **Hermes:** *(calls `live_gaming_mute_mic`)* Microphone muted.

## Hackday demo

See [docs/demo-script.md](docs/demo-script.md) for the 90-second script.
Short version:

```
Gaming Live → mute mic → save replay → Podcast Host/Guest → Sport Live
```

## Troubleshooting

See [docs/troubleshooting.md](docs/troubleshooting.md).

## Known limitations

- Scoreboard and sponsor rotator are placeholders in `configs/sport.yaml`;
  the full plan/apply engine from Stream Director has not been ported to
  the Live Director tool surface yet.
- Desktop panel is a single-line status strip; a bigger control deck is
  roadmap (v0.2).
- The plugin never pushes buttons it cannot undo: reset / delete OBS
  configuration is out of scope and will stay there.

## Roadmap

- v0.2: port the plan / apply / restore scene-building engine, so a user
  can build the profile's scenes from scratch in a new scene collection.
- v0.2: real Desktop control deck (scene buttons + big go-live chip).
- v0.3: Vertical (9:16) profile.
- v0.3: Match-clock source for the Sport profile.

MIT licensed. See `LICENSE`.
