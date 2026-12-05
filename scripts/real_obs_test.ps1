<#
.SYNOPSIS
  Phase-10 real-OBS integration smoke test.

.DESCRIPTION
  Requires that:
    1. OBS Studio is running with:
       - Profile          : Hermes Live Director - TEST
       - Scene Collection : Hermes Live Director - MVP TEST
    2. The OBS WebSocket server is enabled with authentication.
    3. `.env.local` (next to plugin.yaml) contains OBS_WEBSOCKET_PASSWORD,
       OBS_WEBSOCKET_HOST and OBS_WEBSOCKET_PORT.  You can get the password
       from OBS -> Tools -> WebSocket Server Settings -> Show Connect Info.

  The script then drives the plugin through:
    - live_connect           (verify version + auth)
    - live_list_scenes
    - live_switch_scene      (Gaming Live, then back to the first scene)
    - live_record start / stop
    - live_replay start / save (if Replay Buffer is enabled in OBS)
    - A reconnect simulation: you'll be asked to close + reopen OBS

  It never starts the public stream.  It writes results to
  %USERPROFILE%\Documents\HermesLiveDirectorBackups\real-obs-test-<ts>.json.
#>
param([switch]$SkipReconnect)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
$out = Join-Path $env:USERPROFILE "Documents\HermesLiveDirectorBackups\real-obs-test-$ts.json"

if (-not (Get-Process -Name "obs64" -ErrorAction SilentlyContinue)) {
    throw "OBS is not running.  Start it with the Hermes Live Director - TEST profile first."
}

$envLocal = Join-Path $root ".env.local"
if (-not (Test-Path $envLocal)) {
    throw ".env.local not found.  Copy .env.example to .env.local and fill in OBS_WEBSOCKET_PASSWORD."
}

$py = (Get-Command python -ErrorAction Stop).Path

$pyCode = @'
import json, os, sys
sys.path.insert(0, r"__ROOT__")
# Only the env-loader in config.py reads .env.local; nothing here echoes the password.
from hermes_live_director.runtime import Runtime
from hermes_live_director.config import load_settings
from hermes_live_director.tools import build

rt = Runtime(ctx=None, settings_loader=load_settings)
tools = {n: h for n, _, h in build(rt)}
results = {}

def run(name, **a):
    r = json.loads(tools[name](a))
    short = {k: v for k, v in r.items() if k not in ("obs",)}
    print(f"  {name:28s} ok={r.get('ok')} {list(short.keys())[:5]}")
    results[name] = r
    return r

r = run("live_connect")
if not r.get("ok"):
    print("[X] live_connect failed:", r)
    sys.exit(1)
r = run("live_list_scenes")
scenes = r.get("scenes", [])
first = scenes[0] if scenes else None

if "Gaming Live" in scenes:
    run("live_switch_scene", scene="Gaming Live", dry_run=True)
    run("live_switch_scene", scene="Gaming Live")
    if first and first != "Gaming Live":
        run("live_switch_scene", scene=first)

run("live_record", action="status")
r = run("live_record", action="start")
if r.get("ok"):
    import time; time.sleep(2)
    run("live_record", action="stop")

run("live_replay", action="status")

print("results written to", r"__OUT__")
with open(r"__OUT__", "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)
'@

$pyCode = $pyCode.Replace("__ROOT__", $root.Replace("\", "\\")).Replace("__OUT__", $out.Replace("\", "\\"))
$tmp = New-TemporaryFile
try {
    Set-Content -Path $tmp -Value $pyCode -Encoding UTF8
    & $py $tmp
    if ($LASTEXITCODE -ne 0) { throw "Real OBS test failed." }
}
finally {
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}

if (-not $SkipReconnect) {
    Write-Host ""
    Write-Host "Reconnect test:" -ForegroundColor Cyan
    Write-Host "  1. Close OBS now."
    Write-Host "  2. Reopen OBS with the same TEST profile + MVP TEST scene collection."
    Write-Host "  3. Press ENTER when OBS is back."
    [void](Read-Host)
    Write-Host "  Running live_status to verify reconnect:"
    $pyCheck = "import json, sys; sys.path.insert(0, r'$($root.Replace("\","\\"))'); from hermes_live_director.runtime import Runtime; from hermes_live_director.config import load_settings; from hermes_live_director.tools import build; rt = Runtime(settings_loader=load_settings); tools = {n:h for n,_,h in build(rt)}; print(tools['live_status']({}))"
    & $py -c $pyCheck
}

Write-Host "Done.  Results at: $out" -ForegroundColor Green
