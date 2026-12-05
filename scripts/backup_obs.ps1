<#
.SYNOPSIS
  Safe timestamped backup of the current OBS Studio configuration.

.DESCRIPTION
  Copies the entire %APPDATA%\obs-studio tree to
  %USERPROFILE%\Documents\HermesLiveDirectorBackups\obs-backup-YYYYMMDD-HHMMSS
  then packs it into a .zip, records the SHA-256 of the archive, and prints
  a summary (path, file count, total bytes, SHA-256).

  Read-only on the original OBS configuration: nothing is deleted or moved.

.NOTES
  Part of Hermes Live Director. Run before any first-time plugin test.
#>
param(
    [string]$OutputRoot = (Join-Path $env:USERPROFILE "Documents\HermesLiveDirectorBackups"),
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"

$obsSource = Join-Path $env:APPDATA "obs-studio"
if (-not (Test-Path $obsSource)) {
    Write-Host "No OBS configuration found at $obsSource — nothing to back up." -ForegroundColor Yellow
    [pscustomobject]@{ status = "no_obs_config"; source = $obsSource } | ConvertTo-Json
    exit 0
}

if (-not (Test-Path $OutputRoot)) {
    New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$dest = Join-Path $OutputRoot ("obs-backup-" + $stamp)
New-Item -ItemType Directory -Path $dest | Out-Null

if (-not $Quiet) { Write-Host "Copying $obsSource  ->  $dest" -ForegroundColor Cyan }

# Robust recursive copy: skip files OBS is currently holding open (browser
# cookie DB, log that is being written to, lock files).  Those are logged
# and the backup continues; we need a complete-enough picture, not a
# bit-perfect snapshot.
$copyErrors = @()
Copy-Item -Path (Join-Path $obsSource "*") -Destination $dest -Recurse -Force -ErrorAction SilentlyContinue -ErrorVariable copyErrors

if ($copyErrors.Count -gt 0) {
    Write-Host ("Skipped {0} locked file(s):" -f $copyErrors.Count) -ForegroundColor Yellow
    foreach ($e in $copyErrors | Select-Object -First 10) {
        $msg = $e.ToString()
        if ($msg.Length -gt 140) { $msg = $msg.Substring(0, 140) + "..." }
        Write-Host "  - $msg" -ForegroundColor DarkYellow
    }
    if ($copyErrors.Count -gt 10) { Write-Host ("  ... and {0} more" -f ($copyErrors.Count - 10)) -ForegroundColor DarkYellow }
}

$files = Get-ChildItem -Path $dest -Recurse -File
$totalBytes = ($files | Measure-Object -Property Length -Sum).Sum
if ($null -eq $totalBytes) { $totalBytes = 0 }

$zipPath = $dest + ".zip"
Compress-Archive -Path (Join-Path $dest "*") -DestinationPath $zipPath -Force

$hash = (Get-FileHash -Algorithm SHA256 -Path $zipPath).Hash

$report = [pscustomobject]@{
    status         = if ($copyErrors.Count -eq 0) { "ok" } else { "ok_with_skips" }
    source         = $obsSource
    backup_dir     = $dest
    zip_path       = $zipPath
    file_count     = $files.Count
    total_bytes    = $totalBytes
    sha256         = $hash
    timestamp      = $stamp
    skipped_locked = $copyErrors.Count
}

if (-not $Quiet) {
    Write-Host ""
    Write-Host "OBS backup complete" -ForegroundColor Green
    Write-Host ("  path  : {0}" -f $dest)
    Write-Host ("  zip   : {0}" -f $zipPath)
    Write-Host ("  files : {0}" -f $files.Count)
    Write-Host ("  bytes : {0:N0}" -f $totalBytes)
    Write-Host ("  sha256: {0}" -f $hash)
}

$report | ConvertTo-Json
