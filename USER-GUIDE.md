# User Guide — Hermes Live Director (local install on this machine)

This guide is for the exact installation sitting on your machine on
2026-11-09.  It names the paths Hermes 0.22.7 is actually using here, not
a textbook layout.

## Where everything lives

| Thing | Path |
|---|---|
| Source checkout (git master) | `C:\Users\AI\Desktop\Hermes OBS\` |
| Installed plugin copy | `C:\Users\AI\AppData\Local\hermes\plugins\hermes-live-director\` |
| Hermes binary | `C:\Users\AI\AppData\Local\hermes\bin\hermes.exe` |
| Hermes test profile created for this | `livedirectortest` |
| Hermes profile folder | `C:\Users\AI\AppData\Local\hermes\profiles\livedirectortest\` |
| OBS backups (three, SHA-256 printed) | `C:\Users\AI\Documents\HermesLiveDirectorBackups\` |
| Audit log (once enabled) | `%APPDATA%\hermes\plugin-data\hermes-live-director\audit.jsonl` |
| Local `.env.local` (secrets, gitignored) | `C:\Users\AI\Desktop\Hermes OBS\.env.local` |

## What is already done

1. **Plugin installed** — the full 57-file project (minus `.env.local`,
   `.git/`, `_unpacked/`, caches) was copied into Hermes's user plugin
   directory.  `hermes plugins show hermes-live-director` already
   displays it and registers **52 tools** cleanly in `hermes plugins
   doctor <path>`.
2. **Test profile created** — `hermes profile list` shows two profiles:
   - `default` — your usual profile, unchanged
   - `livedirectortest` — fresh profile created specifically for
     exercising this plugin
3. **OBS stays safe** — the Live Director was tested only against the
   OBS profile `Hermes Live Director - TEST` and scene collection
   `Hermes Live Director - MVP TEST`.  Your **RK Partizan** OBS profile
   is untouched.  Three timestamped OBS backups sit under
   `Documents\HermesLiveDirectorBackups\`.

## What needs you to run one command

`hermes plugins enable hermes-live-director` is currently blocked by a
**pre-existing Hermes 0.22.7 issue on this install**: the bundled git
binary at
`C:\Users\AI\AppData\Local\hermes\tools\git-2.53.0+3-win32-x64\mingw64\bin\git.exe`
returns *"Access is denied."* on every invocation (visible also with
`hermes pm doctor`, which flags git red: *"installed but failed
verification"*).  The admission step for any new plugin tries to
re-lock Hermes's own venv, which goes through this git binary, so the
enable fails before our plugin is even touched.

Pick **one** of the three workarounds below.  The rest of this guide
assumes you picked **(A)**.

### (A) Fix the git permission (fastest, surgical)

In a PowerShell window:

```powershell
icacls "C:\Users\AI\AppData\Local\hermes\tools\git-2.53.0+3-win32-x64\mingw64\bin\git.exe" /grant:r "$env:USERNAME`:(RX)"
icacls "C:\Users\AI\AppData\Local\hermes\tools\git-2.53.0+3-win32-x64\cmd\git.exe"           /grant:r "$env:USERNAME`:(RX)"
```

Then verify:

```powershell
& "C:\Users\AI\AppData\Local\hermes\tools\git-2.53.0+3-win32-x64\mingw64\bin\git.exe" --version
```

Should print `git version 2.53.0.windows.1` or similar.

### (B) Rebuild the Hermes env

```powershell
hermes pm repair
```

Takes longer and refetches dependencies, but puts Hermes back on green.

### (C) Reinstall / re-run the Hermes installer

Last resort — download Hermes again from your usual source.  Your
profiles (including `livedirectortest`) and your plugins (including the
copy of Hermes Live Director sitting in `plugins\hermes-live-director\`)
are preserved under `AppData\Local\hermes\`.

## Enable the plugin

Once git works again, this single command enables Live Director across
Hermes profiles on this machine:

```powershell
hermes plugins enable hermes-live-director
```

Expected output:

```
Enabled: hermes-live-director (52 tools, 0 hooks)
```

Verify:

```powershell
hermes plugins show hermes-live-director
# ... Status: enabled
hermes plugins list | findstr hermes-live-director
```

## Point the plugin at OBS

The plugin reads the OBS password from (in order) the Hermes secret
store, the `OBS_WEBSOCKET_PASSWORD` environment variable, and
`.env.local` next to `plugin.yaml` inside the installed plugin folder.

### Option 1 — environment variable (simplest for a single session)

```powershell
$env:OBS_WEBSOCKET_HOST     = "127.0.0.1"
$env:OBS_WEBSOCKET_PORT     = "4455"
$env:OBS_WEBSOCKET_PASSWORD = "<paste from OBS Tools -> WebSocket Server Settings -> Show Connect Info>"
hermes --profile livedirectortest chat
```

### Option 2 — `.env.local` in the installed plugin folder

Create
`C:\Users\AI\AppData\Local\hermes\plugins\hermes-live-director\.env.local`
with:

```
OBS_WEBSOCKET_HOST=127.0.0.1
OBS_WEBSOCKET_PORT=4455
OBS_WEBSOCKET_PASSWORD=<paste here>
```

This file is gitignored in the source tree and never read by Hermes's
plugin updater.

## Run the plugin from Hermes Desktop

1. Open Hermes Desktop (its tray icon or Start-menu shortcut).
2. Switch to the test profile — top-left profile dropdown →
   `livedirectortest`.  (The `default` profile is also fine; the plugin
   is enabled across profiles.)
3. The `/live` slash command is registered.  Test it:
   ```
   /live status
   ```
   Expected (when OBS is open with the test profile):
   ```
   [off]  scene: Test Starting Soon  CPU 1.3%  60.0 fps  OBS 33.0.1
   ```
4. Switch profile:
   ```
   /live profile gaming
   ```
   Expected:
   ```
   active profile -> gaming
   ```
5. Chat with Hermes naturally:
   > *"Mute my mic"* → calls `live_gaming_mute_mic`
   > *"Save that replay"* → calls `live_gaming_save_replay`
   > *"Start the gaming stream"* → calls `live_gaming_start_stream`,
   > then asks you to type `/live confirm`.

## Hermes Desktop menu paths

| Menu / UI element | What it does |
|---|---|
| Hermes Desktop → profile picker (top left) → `livedirectortest` | Switches to the test profile where this plugin runs |
| Hermes Desktop → Settings → Plugins → Hermes Live Director | Shows the plugin's config fields (host, port, allow_remote, require_human_confirm, timeout_seconds, dry_run_default, active_profile) and the password field (stored in secret store) |
| Hermes Desktop → chat input → `/live help` | One-screen command cheat sheet |
| Hermes Desktop → chat input → `/live audit 20` | Last 20 actions, agent vs. user, dry-run vs. real |

If Hermes Desktop was running when you installed the plugin, restart
**Hermes Desktop only** (not OBS) so it picks up the new plugin.  You
can close it from its tray icon → Quit.

## Smoke tests from the CLI

The plugin ships three local scripts (no OBS needed for the first two):

```powershell
# in-memory smoke
powershell -ExecutionPolicy Bypass -File "C:\Users\AI\Desktop\Hermes OBS\scripts\smoke_test.ps1"

# the 70 pytest tests
cd "C:\Users\AI\Desktop\Hermes OBS"
python -m pytest tests

# real OBS (needs Hermes Live Director - TEST profile loaded in OBS)
powershell -ExecutionPolicy Bypass -File "C:\Users\AI\Desktop\Hermes OBS\scripts\real_obs_test.ps1" -SkipReconnect
```

## Disabling / removing

```powershell
hermes plugins disable hermes-live-director           # keep installed, turn off
hermes plugins remove  hermes-live-director           # delete from plugins dir
```

Neither touches `C:\Users\AI\Desktop\Hermes OBS\` (the source checkout)
or any OBS profile.

## Switching back to your RK Partizan OBS profile

In OBS: **Profile → RK Partizan**, then **Scene Collection → RK
Partizan**.  The Live Director plugin never issues any OBS command
unless you ask — it won't touch RK Partizan even while enabled, as long
as OBS has that profile loaded.  (The dry-run default toggle in the
plugin settings is an extra safety net: flip it on to make every
mutating command a plan-only output until you flip it back off.)

## File you should back up before any Hermes upgrade

- `C:\Users\AI\AppData\Local\hermes\profiles\livedirectortest\` — your
  Hermes test profile folder
- `C:\Users\AI\AppData\Local\hermes\plugins\hermes-live-director\` —
  the installed plugin
- `C:\Users\AI\Desktop\Hermes OBS\` — the source checkout (already
  under local git; last commit `a86190b`)
- OBS config lives under `%APPDATA%\obs-studio\` and is covered by
  `scripts\backup_obs.ps1`
