<#
.SYNOPSIS
  End-to-end smoke test for Hermes Live Director using only the mock OBS.

.DESCRIPTION
  Does not require OBS Studio to be running.  Loads the plugin against an
  in-memory MockSession, exercises the three profile command stacks and
  prints a short summary.  Non-zero exit on any assertion failure.
#>
param()

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

Write-Host "Running mock smoke test from $root" -ForegroundColor Cyan

$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "python not found on PATH" }

$code = @'
import json, os, sys, tempfile
sys.path.insert(0, r"__ROOT__")
os.environ["HLD_DATA_DIR"] = tempfile.mkdtemp()
from hermes_live_director.obs.mock import MockSession
from hermes_live_director.runtime import Runtime
from hermes_live_director.config import Settings
from hermes_live_director import slash
from hermes_live_director.tools import build

class FakeCtx:
    def __init__(self):
        self.tools = {}
        self.commands = {}
        self.skills = {}
    def get_config(self, key, default=None): return default
    def register_tool(self, name, toolset, schema, handler): self.tools[name] = handler
    def register_command(self, name, handler, description=""): self.commands[name] = handler
    def register_skill(self, name, path): pass

ctx  = FakeCtx()
mock = MockSession()
rt   = Runtime(ctx, settings_loader=lambda: Settings(password="x", require_human_confirm=False), session=mock)
for n, s, h in build(rt): ctx.tools[n] = h

def run(name, **a):
    r = json.loads(ctx.tools[name](a))
    print(f"  {name:32s} ok={r.get('ok')} scene={r.get('live_scene', '-')}")
    assert r.get("ok") is True or r.get("ok") is None, r
    return r

print("[Gaming]")
run("live_gaming_start_stream")
run("live_gaming_go_live")
run("live_gaming_go_brb")
run("live_gaming_mute_mic")
run("live_gaming_unmute_mic")
run("live_replay", action="start")
run("live_gaming_save_replay")
run("live_gaming_end_stream")

print("[Podcast]")
run("live_podcast_start")
run("live_podcast_show_host")
run("live_podcast_show_guest")
run("live_podcast_show_two_guests")
run("live_podcast_mute_host")
run("live_podcast_music_on")
run("live_podcast_end")

print("[Sport]")
run("live_sport_start_stream")
run("live_sport_go_live")
run("live_sport_break_scene")
run("live_sport_save_replay")
run("live_sport_show_sponsor")
run("live_sport_return_to_live")
run("live_sport_mute_commentator")
run("live_sport_unmute_commentator")
run("live_sport_end_stream")

print("SMOKE OK -- 24 commands")
'@

$code = $code.Replace("__ROOT__", $root.Replace("\", "\\"))
$tmp = New-TemporaryFile
try {
    Set-Content -Path $tmp -Value $code -Encoding UTF8
    & $py.Path $tmp
    if ($LASTEXITCODE -ne 0) { throw "smoke test failed" }
    Write-Host "Mock smoke test passed." -ForegroundColor Green
} finally {
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
}
