# Windows live acceptance (one real host, about 10 minutes)

Purpose: confirm that a real Claude Code session on Windows x64 runs LAST7's hook. CI used simulated payloads only. Use a throwaway Git project; send nothing anywhere.

1. Install (PowerShell, normal user): `irm https://raw.githubusercontent.com/vasabiiagent/last7/v0.10.0/scripts/install.ps1 | iex`, then follow its PATH line. Expect `LAST7 0.10.0 installed`.
2. In a throwaway repo with at least three commits: `last7 guard install --claude --reduce --yes`, then `last7 doctor`.
3. Start Claude Code in that folder. Ask it to run exactly: `git log -p` (a command that prints well over 100 lines).
4. Pass if the result ends with `[LAST7 reduced ... Full output: <path>]`.
5. Check the file in PowerShell, `Get-FileHash <path> -Algorithm SHA256`; the hash must match the `sha256` in the `[LAST7: original ... sha256 ...]` line.
6. Ask Claude to run `git log -p; git status`. Pass if the output is complete and has no LAST7 notice (compound commands stay native).
7. Cleanup: `last7 guard uninstall`, then `$env:LAST7_UNINSTALL=1; irm .../install.ps1 | iex`.

Report: Windows build, PowerShell version, Claude Code version, and pass/fail for steps 4, 5 and 6. A pass upgrades "CI-validated" to "live-verified" for that Claude Code version only.
