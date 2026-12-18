# LAST7 v0.10.0: The Universal Release (Windows x64 Preview, CI-validated)

## What changed
- Windows x64: `scripts/install.ps1` installs, upgrades (a failed upgrade or launcher write restores the previous install), rolls back and uninstalls. No administrator rights; no change to PATH, the execution policy or Claude settings.
- Retained-output safety on Windows: the storage folder and files must be private by access list (current user, SYSTEM, Administrators); a widened folder is repaired or refused before anything is written. Recovery is byte-exact and SHA-256 verified.
- macOS arm64 and Intel are covered by CI with Linux.

## Verified (GitHub Actions, final commit of PR #21)
Windows x64 (Python 3.10 and 3.13): full suite, installer lifecycle in Windows PowerShell 5.1 and PowerShell 7, simulated hook payloads under Git Bash and cmd (spaces and non-ASCII paths, CRLF, compound and wrapper pass-through, access-list detection). macOS, Linux and Docker green. Independent Codex review of the final commit: no findings.

## Not verified
Live Claude Code on Windows; PowerShell as the hook shell; Windows ARM64; WSL2. The Gateway remains disabled on Windows. Economic evidence remains inconclusive: no savings claim.

## Upgrade
Run the installer again (`install.sh` or `install.ps1`). To return: `LAST7_REF=v0.9.1`.
