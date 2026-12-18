# Windows installer lifecycle in an isolated folder: previous release -> this tree -> hook -> failed upgrade -> rollback -> uninstall.
# Needs network access to GitHub and PyPI. Usage: powershell -NoProfile -File scripts\ci-lifecycle.ps1 -Tag NAME
param([string]$Tag = 'ps')
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
$prev = if ($env:PREV_REF) { $env:PREV_REF } else { 'v0.9.0' }
$work = Join-Path ([System.IO.Path]::GetTempPath()) ("last7 $Tag t" + [char]0x00E9 + 'st ' + [guid]::NewGuid().ToString('N').Substring(0, 6))
New-Item -ItemType Directory -Path $work | Out-Null
$env:LAST7_HOME = Join-Path $work 'inst dir'
$env:LAST7_BIN = Join-Path $work 'bin dir'
$env:LAST7_PYTHON = (Get-Command python).Source
$ver = & $env:LAST7_PYTHON -c "import sys; print('%d.%d' % sys.version_info[:2])"
$policy = (Get-ExecutionPolicy -List | Out-String)
$self = (Get-Process -Id $PID).Path   # the PowerShell running this script: the installer is tested under both 5.1 and 7
$gitBash = Join-Path $env:ProgramFiles 'Git\bin\bash.exe'
function Install($ref, $src) {
    $env:LAST7_REF = $ref; $env:LAST7_SRC = $src
    $out = & $self -NoProfile -File (Join-Path $root 'scripts\install.ps1') 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0 -or $out -notmatch "installed \(Python $([regex]::Escape($ver))\)") { Write-Host $out; throw "install failed ($ref $src), expected Python $ver" }
    ($out -split "`n" | Where-Object { $_ -match 'installed' }) -join ''
}
function Version { (& (Join-Path $env:LAST7_BIN 'last7.exe') --version) }
Write-Host "== install $prev"; Install $prev ''; if ((Version) -ne "LAST7 $prev") { throw "wrong version $(Version)" }
Write-Host '== upgrade to this tree'; Install $prev $root; $up = Version; Write-Host $up; if ($up -eq "LAST7 $prev") { throw 'upgrade did not change the version' }
Write-Host '== a failed upgrade keeps the previous install'
$env:LAST7_SRC = Join-Path $work 'does-not-exist'
& $self -NoProfile -File (Join-Path $root 'scripts\install.ps1') *> $null
if ($LASTEXITCODE -eq 0) { throw 'a broken source installed' }
if ((Version) -ne $up) { throw "failed upgrade damaged the install: $(Version)" }
Write-Host (Version)
Write-Host '== hook under Git Bash and cmd.exe'
& (Join-Path $env:LAST7_HOME 'Scripts\python.exe') (Join-Path $root 'scripts\ci_hook_check.py') $env:LAST7_BIN $gitBash (Join-Path $work 'hook')
if ($LASTEXITCODE -ne 0) { throw 'hook check failed' }
Write-Host "== rollback to $prev"; Install $prev ''; if ((Version) -ne "LAST7 $prev") { throw "rollback gave $(Version)" }
Write-Host (Version)
Write-Host '== uninstall'
$env:LAST7_SRC = ''
& $self -NoProfile -File (Join-Path $root 'scripts\install.ps1') --uninstall
if ((Test-Path (Join-Path $env:LAST7_BIN 'last7.exe')) -or (Test-Path $env:LAST7_HOME)) { throw 'uninstall left files' }
foreach ($f in '.claude', '.claude.json') { if (Test-Path (Join-Path $env:USERPROFILE $f)) { throw "unexpected global file: $f" } }
if ((Get-ExecutionPolicy -List | Out-String) -ne $policy) { throw 'execution policy changed' }
Write-Host "lifecycle OK: $([System.Environment]::OSVersion.VersionString) $env:PROCESSOR_ARCHITECTURE, Python $ver, PowerShell $($PSVersionTable.PSVersion)"
