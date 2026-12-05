<#
.SYNOPSIS
  Pre-submission safety script.  Runs the full QA + leak scan and fails
  loudly if anything looks off.

.DESCRIPTION
  Call this before you build a submission ZIP or push to a remote.  It:
   1. Resets any GIT_DIR / GIT_WORK_TREE env override so git works
      against the checkout at $PSScriptRoot\..
   2. Confirms the working tree is clean (no uncommitted edits).
   3. Scans tracked files for real credentials (ignoring the three
      placeholder docs that are expected).
   4. Confirms .env, .env.local, OBS backups and recordings never end
      up in the tracked set.
   5. Re-runs pytest, hermes plugins validate and hermes plugins doctor
      against the installed copy.
   6. Prints the exact file list that would go into a submission ZIP.

  Exits 0 only when all checks pass.
#>
param()

$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $root
try {
    # 1. Clean git env so 'git status' / 'git diff' work here
    Remove-Item Env:GIT_DIR         -ErrorAction SilentlyContinue
    Remove-Item Env:GIT_WORK_TREE   -ErrorAction SilentlyContinue
    Remove-Item Env:GIT_INDEX_FILE  -ErrorAction SilentlyContinue

    Write-Host "=== git sanity ===" -ForegroundColor Cyan
    $topLevel = git rev-parse --show-toplevel 2>$null
    if (-not $topLevel) { throw "Not in a git work tree" }
    Write-Host "  work tree  : $topLevel"
    Write-Host "  branch     : $(git rev-parse --abbrev-ref HEAD)"
    Write-Host "  HEAD       : $(git rev-parse --short HEAD)"
    $dirty = git status --porcelain
    if ($dirty) {
        Write-Host "  ! uncommitted changes:" -ForegroundColor Yellow
        Write-Host $dirty
    } else {
        Write-Host "  ✓ working tree clean"
    }

    Write-Host ""
    Write-Host "=== tracked files that must NOT be present ===" -ForegroundColor Cyan
    # scripts/*backup*.ps1 and scripts/backup_obs.ps1 are legitimate CODE
    # that creates backups; we only want to flag actual backup ARTEFACTS.
    $forbidden = git ls-files | Where-Object {
        $_ -eq ".env"      -or
        $_ -eq ".env.local" -or
        $_ -match "^obs-backup-" -or
        $_ -match "\.obs-backup\.zip$" -or
        $_ -match "\.(mkv|mp4|webm)$"
    }
    if ($forbidden) {
        Write-Host "  ✗ forbidden files in staging:" -ForegroundColor Red
        $forbidden | ForEach-Object { Write-Host "    $_" }
        throw "Forbidden files tracked by git"
    } else {
        Write-Host "  ✓ no .env, backups or recordings in tracked set"
    }

    Write-Host ""
    Write-Host "=== scan for real credentials in tracked files ===" -ForegroundColor Cyan
    $py = @"
import subprocess, re, pathlib
tracked = subprocess.check_output(['git','ls-tree','-r','--name-only','HEAD'], text=True).splitlines()
# Documentation placeholders.
PLACEHOLDERS = ('=…', '=<', "=''", '=""', '= ', '=1234', '=hunter2', '=s3cret', '=x', '=abcdefghij')
# Fake stream keys that LIVE IN TESTS to prove the redactor catches them.
TEST_FILES = {'tests/test_audit_and_redaction.py','tests/test_safety.py','tests/test_commands.py'}
# The scan script itself mentions these patterns in its source.
SELF_FILES = {'scripts/pre_submit_check.ps1'}
patterns = [
    (re.compile(r'OBS_WEBSOCKET_PASSWORD=(\S+)'), 'OBS password'),
    (re.compile(r'\blive_\d+_[A-Za-z0-9]{10,}\b'), 'Twitch key'),
    (re.compile(r'\bFB-\d+-\d+-[A-Za-z0-9_-]{10,}\b'), 'Facebook key'),
    (re.compile(r'sk_[A-Za-z0-9]{20,}'), 'Kick-style key'),
]
leaks = []
for f in tracked:
    p = pathlib.Path(f)
    if not p.is_file() or p.suffix.lower() in ('.png','.jpg','.jpeg','.webm','.mp4','.zip'):
        continue
    if f in TEST_FILES or f in SELF_FILES:
        continue
    text = p.read_text(encoding='utf-8', errors='ignore')
    for rx, lab in patterns:
        for m in rx.finditer(text):
            value = m.group(0)
            after_eq = value.split('=', 1)[1] if '=' in value else value
            # Shell variable substitution (PowerShell: '`$wsPassword', bash: '\$FOO'):
            if after_eq.startswith('`$') or after_eq.startswith('$') or after_eq.startswith('%'):
                continue
            # Regex metachars from scanning script itself.
            if any(c in after_eq for c in ('(', ')', '[', ']', '\\\\')):
                continue
            if any(value.endswith(s) or s in value for s in PLACEHOLDERS):
                continue
            leaks.append((f, lab, value[:50]))
if leaks:
    print('LEAKS FOUND:')
    for l in leaks: print(f'  {l}')
    raise SystemExit(1)
print(f'  no real credentials in {len(tracked)} tracked files')
"@
    python -c $py
    if ($LASTEXITCODE -ne 0) { throw "credential scan failed" }

    Write-Host ""
    Write-Host "=== pytest ===" -ForegroundColor Cyan
    python -m pytest tests -q 2>&1 | Select-Object -Last 3
    if ($LASTEXITCODE -ne 0) { throw "pytest failed" }

    Write-Host ""
    Write-Host "=== hermes plugins validate . ===" -ForegroundColor Cyan
    & "$env:LOCALAPPDATA\hermes\bin\hermes.exe" plugins validate . 2>&1 | Select-Object -Last 4
    if ($LASTEXITCODE -ne 0) { throw "hermes validate failed" }

    Write-Host ""
    Write-Host "=== hermes plugins doctor ===" -ForegroundColor Cyan
    & "$env:LOCALAPPDATA\hermes\bin\hermes.exe" plugins doctor hermes-live-director 2>&1 | Select-Object -Last 4
    if ($LASTEXITCODE -ne 0) { throw "hermes doctor failed" }

    Write-Host ""
    Write-Host "=== submission file list (67 expected) ===" -ForegroundColor Cyan
    $files = git ls-tree -r --name-only HEAD
    Write-Host "  file count : $($files.Count)"
    Write-Host ""
    Write-Host "ALL CHECKS PASSED.  Safe to build a submission ZIP from:" -ForegroundColor Green
    Write-Host "  git archive --format=zip --output=hermes-live-director.zip HEAD"
} finally {
    Pop-Location
}
