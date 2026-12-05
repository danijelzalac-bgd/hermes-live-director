# Architecture

Hermes Live Director is a single-process Hermes plugin.  It owns one
WebSocket connection to OBS Studio and one on-disk audit log.  Every
layer above the WebSocket is pure Python standard library.

## Layers

```
┌─ Hermes Agent host ─────────────────────────────────────────┐
│  register(ctx)                                              │
│    → register_tool(name, schema, handler) × 41              │
│    → register_command("live", slash.handle)                 │
│    → register_skill("live-director")                        │
└────────────┬────────────────────────────────────────────────┘
             │ one shared Runtime instance (settings, audit,
             │ ConfirmBox, OBSSession, OBSAdapter)
┌────────────┴────────────────────────────────────────────────┐
│  tools.py    ← wraps every handler: dry_run default, audit, │
│                redaction, exception → structured error      │
│  slash.py    ← /live subcommands (status, scene, confirm…)  │
├─────────────────────────────────────────────────────────────┤
│  commands/{gaming,podcast,sport}.py                         │
│    high-level profile verbs that map to adapter calls       │
│  commands/common.py                                         │
│    run_switch_to_logical, run_audio_action                  │
├─────────────────────────────────────────────────────────────┤
│  profiles/{gaming,podcast,sport}.py                         │
│    frozen dataclasses: scene map, audio roles               │
├─────────────────────────────────────────────────────────────┤
│  obs/adapter.py                                             │
│    status, switch_scene, start/stop_stream, start/stop/     │
│    pause/resume_record, replay buffer, mute/toggle, source  │
│    visibility — all with dry_run, all return a result dict  │
├─────────────────────────────────────────────────────────────┤
│  obs/client.py                                              │
│    OBSClient (RFC 6455 ws + auth handshake),                │
│    OBSSession (lazy reconnect, NO_RETRY set)                │
│  obs/ws.py                                                  │
│    stdlib WebSocket (text frames, fragmentation, ping/pong) │
├─────────────────────────────────────────────────────────────┤
│  obs/mock.py                                                │
│    MockSession: same .call() surface, no sockets            │
└─────────────────────────────────────────────────────────────┘
```

The mock lives in the same package as the real client so tests can swap
one for the other by passing `Runtime(session=MockSession())`.  Nothing
above the adapter cares which is in use.

## Data flow for a profile command

User says *"go live on the gaming stream"*.  Hermes maps that to the tool
`live_gaming_go_live`.  That handler:

1. **tools._wrap** reads the plugin-wide dry-run default; passes `args` to
   the bound function.
2. **commands.gaming.go_live** calls **commands.common.run_switch_to_logical**
   with the Gaming profile and the logical slot `"live"`.
3. **run_switch_to_logical** resolves the slot to `"Gaming Live"`, asks the
   adapter whether that scene exists.  If not, returns `scene_missing` with
   the list of scenes OBS does have.
4. **adapter.switch_scene** issues `GetSceneList` and then, unless dry-run,
   `SetCurrentProgramScene`.
5. **tools._wrap** redacts the result, records it in the audit log, and
   returns a JSON string to Hermes.

A single lock inside `OBSSession` serialises concurrent requests; the
adapter and tools above it are stateless.

## Safety invariants

- **No destructive requests.**  `RemoveScene`, `DeleteSceneCollection`,
  `SetPersistentData`, and any OBS request that wipes user data is not
  reached from any tool.
- **No raw `Set…` on user-owned sources.**  The adapter only touches
  scenes and inputs the active collection already exposes; it never
  creates new ones.  The scene-creation engine from Stream Director is
  intentionally excluded from this MVP.
- **Human-only go-live.**  `request_stream("start")` arms the confirm
  box; `execute_stream("start", actor="user")` is reached only from
  `/live confirm` or `/live start` (both human-typed).  The
  `require_human_confirm` setting defaults to on.
- **Secret redaction.**  Every value leaving the plugin — tool result,
  audit log, Python logger — goes through `redact()`.  Sensitive key names
  are dropped; stream-key patterns are substituted in strings.
- **Loopback by default.**  `check_host_allowed` refuses a non-loopback
  host unless the user flipped `allow_remote` themselves.

## Reconnect model

OBS crashes, dev-tools auto-restart, mid-Hackday power cycles: all of
these drop the WebSocket.  `OBSSession.call()` catches
`OBSConnectionError(kind="closed")` and transparently reconnects *unless*
the request is in `NO_RETRY` (StartStream, StopStream, StartRecord,
StopRecord, SaveReplayBuffer, Toggle*).  Those requests may have already
reached OBS once and must not be retried silently, or the user could end
up double-starting the broadcast.

## Audit log

`plugin-data/hermes-live-director/audit.jsonl` grows append-only.  One
line per tool call, with timestamp, actor (agent/user/plugin), tool name,
args, dry_run, ok/error, and the elapsed millisecond count.  The file
rotates to `.jsonl.1` once past 5 MB.  Tail it with `/live audit [N]`.
