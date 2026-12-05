# Troubleshooting

## "Nothing is listening on 127.0.0.1:4455"

OBS is not running, or the WebSocket server is not enabled.
- Launch OBS Studio.
- *Tools → WebSocket Server Settings* → ☑ Enable WebSocket server.
- Same window → *Show Connect Info* → copy the password into
  `.env.local` (`OBS_WEBSOCKET_PASSWORD=…`) or the Hermes secret store.

## "OBS rejected the WebSocket password" (`auth_failed`)

The password changed.  OBS → *Tools → WebSocket Server Settings → Show
Connect Info* → copy the current password again.

## "Scene 'Gaming Live' is not in the active OBS scene collection"

You're on your own scene collection, not the Live Director one.  Either
switch OBS to **Hermes Live Director - MVP TEST** (the test collection
created by `scripts/create_test_obs_profile.ps1`), or create a scene named
`Gaming Live` yourself.

## "remote_blocked"

Hermes refused to connect to a non-loopback OBS host.  Turn on **Allow
remote OBS** in the plugin settings only if you trust the network, and
only for the duration of the test.

## Replay buffer complaints (`replay_disabled`)

OBS → *Settings → Output → Replay Buffer* → Enable and set the length
(the Sport profile assumes 30 s).

## Audit log is empty / "No actions logged yet"

The log lives at
`%APPDATA%\hermes\plugin-data\hermes-live-director\audit.jsonl`
(or under `HERMES_HOME` if that env var is set).  If `HLD_DATA_DIR` is
set, the log is written there instead.

## "awaiting_user_confirmation" never stops

Say `/live confirm` within 5 minutes of the request; otherwise the arm
expires and you'll need to reissue the start/stop.  Cancel with
`/live cancel`.

## OBS crashed mid-demo

Reopen it.  The plugin reconnects on the next command for anything in
read-only or non-NO_RETRY requests.  Stream/record toggles from before
the crash are **not** retried silently — check the OBS window.

## Restore OBS from the backup

The backup ZIP is at `%USERPROFILE%\Documents\HermesLiveDirectorBackups\
obs-backup-YYYYMMDD-HHMMSS.zip`.  To restore:

1. Close OBS.
2. Delete (or move away) `%APPDATA%\obs-studio`.
3. Extract the ZIP into `%APPDATA%\obs-studio` so the structure matches
   `basic/`, `global.ini`, `plugin_config/`, …
4. Verify the SHA-256 of the ZIP against the one printed by the backup
   script.
5. Reopen OBS.

## Running tests locally

```powershell
cd "C:\Users\AI\Desktop\Hermes OBS"
python -m pip install -q pytest pyyaml
python -m pytest tests
```

## Running the smoke script

```powershell
powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1
```

## Validating as a Hermes plugin

```powershell
hermes plugins validate .
hermes plugins doctor . --ci
```
