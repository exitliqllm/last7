# Compatibility

Labels: VERIFIED LIVE, TESTED WITH FIXTURES, EXPERIMENTAL, UNSUPPORTED, NOT AVAILABLE.
Run `last7 agents` for the matrix on your machine. Historical evidence references Claude Code 2.1.311 and Codex CLI 0.174.0. The hardened candidate was tested offline.

| Feature | Claude Code | Codex | Cursor |
| --- | --- | --- | --- |
| Post-tool observation | TESTED WITH FIXTURES | EXPERIMENTAL | UNSUPPORTED |
| Pre-tool advisory (`--optimize`) | TESTED WITH FIXTURES | EXPERIMENTAL | UNSUPPORTED |
| Compaction/session reset | TESTED WITH FIXTURES | EXPERIMENTAL | UNSUPPORTED |
| Usage statusline | VERIFIED LIVE | UNSUPPORTED | UNSUPPORTED |
| Intelligence status (`last7`) | VERIFIED LIVE (statusline usage, see below) | UNSUPPORTED (no verified usage source) | UNSUPPORTED |
| Preserve / continue / share | TESTED WITH FIXTURES | TESTED WITH FIXTURES | TESTED WITH FIXTURES |
| Checkpoint / handoff | TESTED WITH FIXTURES | TESTED WITH FIXTURES | TESTED WITH FIXTURES |
| Project-local install | TESTED WITH FIXTURES | UNSUPPORTED | UNSUPPORTED |
| Blocking a tool / substituting results | UNSUPPORTED | UNSUPPORTED | UNSUPPORTED |

One historical Claude Code session recorded a reuse advisory and a reply containing its decision word. The raw stream is unavailable, the original prompt supplied the decision word as an example, and the hardened advisory has fixture coverage only. [Historical delivery record](../benchmarks/evidence/live-advisory-delivery.json)

## What was observed
- Claude Code 2.1.311: hook behavior is exercised by fixtures that follow the documented stdin/stdout contract.
- Codex 0.174.0: the binary exposes hook events (`PreToolUse`, `PostToolUse`, `PreCompact`, `PostCompact`, `SessionStart`) and a hook-trust gate (`--dangerously-bypass-hook-trust`). The normalization helper has fixture coverage only and is outside the shipped hook dispatch. Codex hook installation is unsupported.
- Cursor has no Guard adapter. Local checkpoint JSON and handoff text can be used independently of the provider.

## Live verification, v0.7.0 gate (Claude Code 2.1.311, macOS)

- VERIFIED LIVE: project-local `last7 init --profile monitor-only` in a fresh directory; a real `claude -p` session fired the SessionStart hook and LAST7 recorded a `startup` event.
- VERIFIED LIVE (manual interactive session, Haiku 5.5, maintainer-reported): `last7` showed 5-hour usage 32% used / 68% remaining, weekly 29% used / 71% remaining, context 5% used, data age 28 seconds, reset timestamps, estimated session cost ~$0.01, and status HEALTHY.
- Automated `claude -p` runs do not execute the statusline; usage readings require an interactive session.
- Still TESTED WITH FIXTURES only: CAUTION/CRITICAL classification against real data, preserve/continue/share inside a live session.
- Codex usage monitoring: UNSUPPORTED (no verified local usage source). Cursor: handoff only.
- Rate-limit fields are provided by Claude Code only for some subscription plans, so readings may be absent even in an interactive session.

## macOS (CI verified, after v0.9.1)

| Runner | Architecture | Python |
|---|---|---|
| `macos-15` | Apple Silicon arm64 | 3.10, 3.13 |
| `macos-15-intel` | Intel x86_64 | 3.10, 3.13 |

Verified on each: the test suite, and `scripts/ci-lifecycle.sh`: install 0.9.0, upgrade, a failed upgrade that keeps the previous install, the `--reduce` hook under bash and zsh (PATH resolution, native pass-through, exact recovery, owner-only file), rollback, uninstall, and no Claude or shell configuration written to the home directory.

Not verified in CI: a live Claude Code session (one host check of 2.1.348 on macOS was done by hand), other macOS releases, and the Claude Code sandbox.

## v0.9.1: Bash reducer integrity fix

- The hook reduces allowlisted commands only (`git diff`, `git log`, `pytest`, `python -m pytest`, `python -m unittest` and `cat` of one file); everything else passes through unchanged. Host check on Claude Code 2.1.348, macOS, covered an earlier build of this fix, not the allowlist. Other hosts and versions: unverified.

## v0.9.0: Read/Grep reduction policies (experimental, opt-in)
- VERIFIED LIVE (Claude Code 2.1.311, macOS, Sonnet 5.5 Ultracode, one dynamic worker): Classic and Adaptive reduce Read and Grep output with verified SHA-256 stamps and parent/worker attribution. Economics are workload-specific and mixed (`docs/EVIDENCE-0.9.0.md`).
- TESTED WITH FIXTURES only: recovery by file read, the circuit breaker, Python 3.10 syntax (the suite itself ran on 3.14).
- NOT VERIFIED: other models including Fable, other Claude Code versions, Codex, and Claude Code on Windows (see Windows below).
- Observed host limits (Bash 30,000 characters, Read 25,000 tokens, Grep 250 lines) bound where any floor can engage.

## v0.8.1 reducer, gateway and profiles
Platform support: macOS and Linux are supported; Windows x64 is a Preview, CI-validated (below).

## Windows

CI-validated (GitHub Actions `windows-latest`, x64, Python 3.10 and 3.13): the full test suite; `scripts/install.ps1` install, upgrade, failed-upgrade keep, rollback and uninstall under Windows PowerShell 5.1 and PowerShell 7 in a path with spaces and a non-ASCII character; the registered hook command run under Git Bash and `cmd.exe` as simulated hook payloads (byte-exact, CRLF-preserving recovery; compound, `bash -c` and piped commands pass through unchanged); retained output is checked against the Windows access list (current user, SYSTEM, Administrators only; a widened folder is detected and repaired).

Not verified: a live Claude Code session on Windows (the hook payloads above are simulated, not produced by the host); Windows ARM64; WSL2 (not tested; it is Linux, but no WSL2 evidence exists); PowerShell as the hook shell.

Limits by design: the Gateway stands down on Windows. Only the Bash tool is reduced, so PowerShell-tool commands pass through unchanged. A `cd` to a drive-letter path (`cd C:/x && git log`) is not in the reducible grammar and stays native. The installer never edits PATH, the execution policy or Claude settings; it prints the folder to add. The `benchmarks/` research harness is not run on Windows.

Verified on Claude Code 2.1.311, macOS, Python 3.10+ (tests run on 3.14). The reducer and gateway were measured only with the `Bash` tool on `git diff` review workloads; the gateway recognizes `git diff`, `git log` and `pytest` only. Other operating systems, Claude Code versions and other agents are untested for these features; hook behavior may change between Claude Code releases, and every feature fails open.
