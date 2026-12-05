<#
.SYNOPSIS
  Create an isolated OBS profile + scene collection for Hermes Live Director
  tests.  Nothing in the user's own OBS profile is touched.

.DESCRIPTION
  OBS stores profiles under %APPDATA%\obs-studio\basic\profiles and scene
  collections under %APPDATA%\obs-studio\basic\scenes.  Both are plain files
  (ini + json).  This script creates:

    - profile:          "Hermes Live Director - TEST"
    - scene collection: "Hermes Live Director - MVP TEST"

  OBS must be CLOSED while this runs, because OBS rewrites global.ini and the
  scene-collection json on exit and would overwrite our additions otherwise.

  The test profile pre-enables the OBS WebSocket server on 127.0.0.1:4455
  with password authentication; the generated password is written to:
    %USERPROFILE%\Documents\HermesLiveDirectorBackups\test-profile-password.txt

  It is also written to .env.local (gitignored) in the plugin project root
  if the project path is passed in.
#>
param(
    [string]$ProjectRoot = $PSScriptRoot,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

function Fail($msg) {
    Write-Host "ERROR: $msg" -ForegroundColor Red
    exit 1
}

$obsRoot    = Join-Path $env:APPDATA "obs-studio"
$profileDir = Join-Path $obsRoot "basic\profiles\Hermes Live Director - TEST"
$sceneFile  = Join-Path $obsRoot "basic\scenes\Hermes_Live_Director_-_MVP_TEST.json"
$pluginCfg  = Join-Path $obsRoot "plugin_config\obs-websocket\config.json"

if (Get-Process -Name "obs64" -ErrorAction SilentlyContinue) {
    Fail "OBS is running.  Close it first, then re-run this script."
}

# -------------------------------------------------------------------------
# 1. test profile (basic.ini) — OBS reads one profile at a time.
# -------------------------------------------------------------------------
if ((Test-Path $profileDir) -and -not $Force) {
    Write-Host "Test OBS profile already present at $profileDir" -ForegroundColor Yellow
} else {
    New-Item -ItemType Directory -Path $profileDir -Force | Out-Null
    $basicIni = @'
[General]
Name=Hermes Live Director - TEST

[Video]
BaseCX=1920
BaseCY=1080
OutputCX=1920
OutputCY=1080
FPSType=1
FPSCommon=60

[Output]
Mode=Simple

[SimpleOutput]
FilePath=%USERPROFILE%\\Videos\\HermesLiveDirectorTest
RecFormat2=mkv
VBitrate=4500
StreamEncoder=x264
RecQuality=Stream
RecEncoder=x264

[AdvOut]
RecType=Standard

[Audio]
SampleRate=48000
ChannelSetup=Stereo
'@
    [IO.File]::WriteAllText((Join-Path $profileDir "basic.ini"), $basicIni, (New-Object System.Text.UTF8Encoding $false))
    Write-Host "Created test profile: $profileDir" -ForegroundColor Green
}

# -------------------------------------------------------------------------
# 2. scene collection — one json file, Hermes Live Director MVP TEST.
# -------------------------------------------------------------------------
if ((Test-Path $sceneFile) -and -not $Force) {
    Write-Host "Test scene collection already present at $sceneFile" -ForegroundColor Yellow
} else {
    $collection = @{
        current_scene       = "Test Starting Soon"
        current_program_scene = "Test Starting Soon"
        name                = "Hermes Live Director - MVP TEST"
        scene_order         = @(
            @{ name = "Test Starting Soon" },
            @{ name = "Test Live" },
            @{ name = "Test BRB" },
            @{ name = "Test Ending" }
        )
        sources = @(
            @{
                name = "Test Starting Soon"
                id   = "scene"
                settings = @{ custom_size = $false; id_counter = 0; items = @() }
            },
            @{
                name = "Test Live"
                id   = "scene"
                settings = @{ custom_size = $false; id_counter = 0; items = @() }
            },
            @{
                name = "Test BRB"
                id   = "scene"
                settings = @{ custom_size = $false; id_counter = 0; items = @() }
            },
            @{
                name = "Test Ending"
                id   = "scene"
                settings = @{ custom_size = $false; id_counter = 0; items = @() }
            }
        )
    }
    $json = $collection | ConvertTo-Json -Depth 10
    [IO.File]::WriteAllText($sceneFile, $json, (New-Object System.Text.UTF8Encoding $false))
    Write-Host "Created test scene collection: $sceneFile" -ForegroundColor Green
}

# -------------------------------------------------------------------------
# 3. WebSocket config — preserve what's already there.
#    If the user already has WebSocket set up with a password, use that one;
#    only generate + install a fresh one when nothing is configured yet.
# -------------------------------------------------------------------------
$wsPassword = $null
$existingCfg = $null
if (Test-Path $pluginCfg) {
    try { $existingCfg = Get-Content $pluginCfg -Raw | ConvertFrom-Json } catch {}
}

if ($existingCfg -and $existingCfg.server_enabled -and $existingCfg.server_password) {
    $wsPassword = $existingCfg.server_password
    Write-Host "Reusing existing OBS WebSocket password (port $($existingCfg.server_port))." -ForegroundColor Green
} else {
    $passBytes = New-Object byte[] 24
    ([System.Security.Cryptography.RandomNumberGenerator]::Create()).GetBytes($passBytes)
    $wsPassword = [Convert]::ToBase64String($passBytes)

    $cfgDir = Split-Path $pluginCfg -Parent
    if (-not (Test-Path $cfgDir)) { New-Item -ItemType Directory -Path $cfgDir -Force | Out-Null }

    $wsCfg = @{
        alerts_enabled   = $true
        auth_required    = $true
        first_load       = $false
        server_enabled   = $true
        server_password  = $wsPassword
        server_port      = 4455
    }
    if ($existingCfg) {
        $existingCfg.PSObject.Properties | ForEach-Object {
            if (-not $wsCfg.ContainsKey($_.Name)) { $wsCfg[$_.Name] = $_.Value }
        }
    }
    ($wsCfg | ConvertTo-Json -Depth 5) | Out-File -FilePath $pluginCfg -Encoding utf8
    Write-Host "Generated new OBS WebSocket password for the test setup." -ForegroundColor Green
}

# Record it where we (and only we) can find it.
$dropDir = Join-Path $env:USERPROFILE "Documents\HermesLiveDirectorBackups"
if (-not (Test-Path $dropDir)) { New-Item -ItemType Directory -Path $dropDir -Force | Out-Null }
$passFile = Join-Path $dropDir "test-profile-password.txt"
Set-Content -Path $passFile -Value $wsPassword -NoNewline
Write-Host "WebSocket password written to: $passFile" -ForegroundColor Green

# Also mirror it into the project .env.local if the project folder exists.
$envLocal = Join-Path $ProjectRoot "..\.env.local"
try {
    $envLocal = (Resolve-Path (Join-Path $PSScriptRoot "..\.env.local") -ErrorAction SilentlyContinue).Path
    if (-not $envLocal) { $envLocal = Join-Path (Split-Path $PSScriptRoot -Parent) ".env.local" }
    $existing = ""
    if (Test-Path $envLocal) { $existing = Get-Content $envLocal -Raw }
    $lines = @()
    foreach ($line in ($existing -split "`r?`n")) {
        if ($line -and -not $line.StartsWith("OBS_WEBSOCKET_")) { $lines += $line }
    }
    $lines += "OBS_WEBSOCKET_HOST=127.0.0.1"
    $lines += "OBS_WEBSOCKET_PORT=4455"
    $lines += "OBS_WEBSOCKET_PASSWORD=$wsPassword"
    Set-Content -Path $envLocal -Value ($lines -join "`n")
    Write-Host ".env.local updated at: $envLocal" -ForegroundColor Green
} catch {
    Write-Host "Could not update .env.local automatically: $_" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Done.  Open OBS, Profile menu -> 'Hermes Live Director - TEST'," -ForegroundColor Cyan
Write-Host "then Scene Collection menu -> 'Hermes Live Director - MVP TEST'." -ForegroundColor Cyan
Write-Host "Never run these tests against your main profile." -ForegroundColor Cyan
