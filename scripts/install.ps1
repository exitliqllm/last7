# LAST7 installer for Windows (Windows PowerShell 5.1 or PowerShell 7+). Read it first; it is short.
# No administrator rights, no execution-policy change, no PATH or profile edit, no telemetry.
#   powershell -NoProfile -File scripts\install.ps1               install or upgrade (builds aside, verifies, swaps; the previous install is kept if anything fails)
#   powershell -NoProfile -File scripts\install.ps1 --uninstall   remove only what this script created
# Run from the web without saving a file (so the execution policy never applies):
#   irm https://raw.githubusercontent.com/vasabiiagent/last7/v0.10.0/scripts/install.ps1 | iex
# Overrides (environment): LAST7_REF (git tag, default v0.10.0), LAST7_SRC (any pip requirement or local path), LAST7_HOME (default %LOCALAPPDATA%\last7),
#   LAST7_BIN (where last7.exe is copied, default %LOCALAPPDATA%\last7\bin), LAST7_PYTHON (path of the Python to use), LAST7_UNINSTALL=1 (same as --uninstall).
# Your LAST7 data (~\.last7 and every project's .last7 folder) is never touched.
$ErrorActionPreference = 'Continue'   # native tools write notices to stderr; exit codes are checked explicitly
$Ref = if ($env:LAST7_REF) { $env:LAST7_REF } else { 'v0.10.0' }
$Src = if ($env:LAST7_SRC) { $env:LAST7_SRC } else { "git+https://github.com/vasabiiagent/last7.git@$Ref" }
$Dest = if ($env:LAST7_HOME) { $env:LAST7_HOME } else { Join-Path $env:LOCALAPPDATA 'last7' }
$Bin = if ($env:LAST7_BIN) { $env:LAST7_BIN } else { Join-Path $Dest 'bin' }
$Uninstall = ($args -contains '--uninstall') -or ($env:LAST7_UNINSTALL -eq '1')

function Say($m) { Write-Host $m }
$AsFile = [bool]$PSCommandPath   # run from a file: exit with a status; run through iex: never close the user's window
function Die($m) { [Console]::Error.WriteLine("last7 install: $m"); if ($AsFile) { exit 1 } else { throw "last7 install: $m" } }
function Owned($d) { Test-Path -LiteralPath (Join-Path $d '.last7-venv') }

if (-not [System.IO.Path]::IsPathRooted($Dest)) { Die 'LAST7_HOME must be an absolute path' }
$full = [System.IO.Path]::GetFullPath($Dest).TrimEnd('\')
$refused = @($env:USERPROFILE, (Join-Path $env:USERPROFILE '.last7'), (Join-Path $env:USERPROFILE '.claude'), (Join-Path $env:USERPROFILE '.ssh'), $env:SystemRoot, $env:ProgramFiles, $env:SystemDrive) |
    Where-Object { $_ } | ForEach-Object { $_.TrimEnd('\') }
if (($full.Length -le 3) -or ($refused -contains $full)) { Die "refusing to use $Dest as the install folder; set LAST7_HOME to a dedicated folder" }

function Remove-Launcher {
    $exe = Join-Path $Bin 'last7.exe'
    $ours = Join-Path $Dest 'Scripts\last7.exe'
    if ((Test-Path -LiteralPath $exe) -and (Test-Path -LiteralPath $ours)) {
        if ((Get-FileHash -LiteralPath $exe).Hash -eq (Get-FileHash -LiteralPath $ours).Hash) { Remove-Item -LiteralPath $exe -Force }
    }
}

if ($Uninstall) {
    Remove-Launcher
    foreach ($d in @($Dest, "$Dest.prev")) { if ((Test-Path -LiteralPath $d) -and (Owned $d)) { Remove-Item -LiteralPath $d -Recurse -Force } }
    Say 'LAST7 removed (your data and your projects'' .last7 folders are untouched).'
    if ($AsFile) { exit 0 } else { return }
}

function Test-Python($exe, $pre) {
    try {
        $out = & $exe @pre -c "import sys; print(sys.executable) if sys.version_info >= (3, 10) else sys.exit(1)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return ([string]($out | Select-Object -First 1)).Trim() }
    } catch { }
    return $null
}
$py = $null
if ($env:LAST7_PYTHON) { $py = Test-Python $env:LAST7_PYTHON @() }
else {
    foreach ($c in @(@('py', @('-3.14')), @('py', @('-3.13')), @('py', @('-3.12')), @('py', @('-3.11')), @('py', @('-3.10')), @('python', @()), @('python3', @()))) {
        $py = Test-Python $c[0] $c[1]
        if ($py) { break }
    }
}
if (-not $py) { Die 'no usable Python 3.10+ found; nothing was changed. Install Python 3.13 from https://www.python.org/downloads/windows/ (64-bit) and run this again' }
if ((Test-Path -LiteralPath $Dest) -and -not (Owned $Dest)) { Die "$Dest exists and was not created by this script; nothing was changed. Set LAST7_HOME to another folder" }
if ((Test-Path -LiteralPath "$Dest.prev") -and -not (Owned "$Dest.prev")) { Die "$Dest.prev exists and is not ours; nothing was changed" }

# The new build is made at the final path (venvs embed it); the previous install waits at $Dest.prev and is restored on ANY failure.
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $full) | Out-Null
if (Test-Path -LiteralPath "$Dest.prev") { Remove-Item -LiteralPath "$Dest.prev" -Recurse -Force }
if (Test-Path -LiteralPath $Dest) { Move-Item -LiteralPath $Dest -Destination "$Dest.prev" }
function Fail($m) {
    if (Test-Path -LiteralPath $Dest) { Remove-Item -LiteralPath $Dest -Recurse -Force -ErrorAction SilentlyContinue }
    if (Test-Path -LiteralPath "$Dest.prev") { Move-Item -LiteralPath "$Dest.prev" -Destination $Dest }
    Die "$m; your previous install, if any, was restored"
}
& $py -m venv $Dest
if ($LASTEXITCODE -ne 0) { Fail "could not create a virtual environment with $py" }
New-Item -ItemType File -Force -Path (Join-Path $Dest '.last7-venv') | Out-Null
$venvPy = Join-Path $Dest 'Scripts\python.exe'
& $venvPy -m pip install --quiet --disable-pip-version-check $Src 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Fail "pip could not install $Src (check your network)" }
$exe = Join-Path $Dest 'Scripts\last7.exe'
& $exe --version 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) { Fail 'the new build does not run' }
try {   # publishing the launcher is part of the install: on failure the previous install is restored
    New-Item -ItemType Directory -Force -Path $Bin -ErrorAction Stop | Out-Null
    Copy-Item -LiteralPath $exe -Destination (Join-Path $Bin 'last7.exe') -Force -ErrorAction Stop
} catch { Fail "could not write the launcher to $Bin ($($_.Exception.Message))" }
if (Test-Path -LiteralPath "$Dest.prev") { Remove-Item -LiteralPath "$Dest.prev" -Recurse -Force }
$ver = (& $exe --version) -replace '^LAST7 ', ''
$pv = & $venvPy -c "import sys; print('%d.%d' % sys.version_info[:2])"
Say "LAST7 $ver installed (Python $pv)."
if (-not (($env:PATH -split ';') -contains $Bin)) {
    Say "Not on your PATH yet. For this window run:  `$env:PATH = `"$Bin;`$env:PATH`""
    Say '(To keep it, add that folder to your user PATH in Settings > System > About > Advanced system settings > Environment Variables. This script does not edit it.)'
}
& $exe doctor 2>&1 | Select-Object -Last 1
if ($AsFile) { exit 0 }
