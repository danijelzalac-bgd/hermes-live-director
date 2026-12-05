# Changelog

All notable changes to Hermes Live Director are tracked here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-11-09

### Added
- First MVP of Hermes Live Director built on the Stream Director 0.2 base.
- Three curated profiles: **Gaming** (priority 1), **Podcast** (priority 2),
  **Sport** (priority 3).
- **52 Hermes tools**: 12 core + 29 profile-specific high-level commands
  + `live_build` scene-building engine + 6 `live_template_*` zero-code
  import tools + 4 `live_asset_*` overlay-pack tools.
- `/live` slash command with `status`, `profile`, `scene`, `scenes`,
  `build`, `template`, `asset`, `confirm`, `cancel`, `start`, `stop`,
  `audit`, `help` subcommands.
- **Scene-building engine** (`engine.py`): plan / apply / restore pipeline
  ported from Stream Director 0.2.  Builds a NEW OBS scene collection
  from a JSON spec; user's own collection stays untouched; `restore`
  switches straight back.  Three bundled specs ship as
  `specs/{gaming,podcast,sport}.json`.
- **Zero-code template workflow** (`templates.py`): import a URL,
  screenshot, local HTML, or bundled preset (gaming-minimalist,
  podcast-cozy, sport-broadcast); extract palette + scene hints;
  customize with channel_name, discord_url, logo_path, colors, webcam/
  chat/alert positions; preview as dry-run; apply through the engine.
  Third-party images NEVER embedded — only structural hints reused.
- **Overlay-pack pipeline** (`assets.py`): download free overlay packs
  (ZIP / image / video) from any direct URL or local path, extract
  with zip-slip + absolute-path refusal, scan for LICENSE / README,
  classify files by role (logo, starting, live_frame, brb, ending,
  alert, transition), wire into a template as absolute local paths.
  Installs refused until the pack ships a license OR the user
  explicitly acknowledges rights.
- In-memory `MockSession` adapter — tests and the smoke script run with no
  OBS Studio installed.
- Safety primitives: name sanitisation, confirm box (5-minute TTL),
  dry-run on every mutating tool, append-only redacted audit log.
- Stream-key redaction for Twitch, YouTube, Facebook, Kick and RTMP URLs.
- Scripts: `scripts/backup_obs.ps1`, `scripts/create_test_obs_profile.ps1`,
  `scripts/smoke_test.ps1`.
- Docs: `README.md`, `docs/architecture.md`, `docs/demo-script.md`,
  `docs/troubleshooting.md`.
- Desktop plugin stub (`hermes_live_director/desktop/plugin.js` +
  `manifest.json`) showing the live status strip and the active profile.
- 70 unit tests covering config, profiles, safety, mock OBS, commands,
  reconnect, redaction and manifest alignment — all passing.

### Tests
- **112 pytest cases** across 11 test files covering mock OBS, redaction,
  profile commands, config, engine plan/apply/restore (incl. refused
  apply-while-live and invalid plan_id), templates (URL sniff, preset,
  image, slash command), assets (ZIP license scan, zip-slip refusal,
  nested-exe refusal, filename role classification), and the plugin
  manifest alignment.
- `hermes plugins validate .` and `doctor --ci` both green.
- Static Desktop admission lint green (`✓ desktop surface — stays
  inside the plugin SDK surface`).

### Known limitations
- Scoreboard and sponsor rotator in `configs/sport.yaml` are still
  high-level placeholders; the engine can build scenes from any JSON
  spec so a future v0.2 can land a dedicated scoreboard spec.
- Desktop UI is a status strip + settings page (via `desktop/plugin.js`)
  rather than a full control deck.
- `live_asset_install` wires a single file per call; pack-wide batch
  install is a thin convenience left for v0.2.
- Hexeum / Own3D site-specific download adapters are out of scope;
  v0.1 handles any direct URL or local ZIP, the user drives the
  initial download themselves.
