# Changelog

## Unreleased

- The shell installer skips Python builds missing `venv` or `ensurepip` before moving an existing installation. If none works, it suggests the matching Debian/Ubuntu package when either module is missing.

## 0.10.0 - Windows x64 support (CI-validated) and macOS CI

- New: native Windows x64 (Preview, CI-validated) install, upgrade, rollback and uninstall with `scripts/install.ps1` (PowerShell 5.1 and 7; no administrator rights; no PATH, execution-policy or Claude-settings changes).
- Retained output on Windows is verified private through the Windows access list (owner must be the current user or an administrator; only that user, SYSTEM and Administrators may have access; anything else fails closed) and written byte-exact. Hook streams are UTF-8.
- macOS (arm64 and Intel) is now covered by CI alongside Linux.
- Unchanged: the 0.9.1 allowlist, single-command reduction, native pass-through of compound and wrapped commands, and SHA-256 verified recovery.
- Verified in CI on `windows-latest` x64 (Python 3.10 and 3.13), simulated hook payloads under Git Bash and cmd. NOT verified: live Claude Code on Windows, PowerShell as the hook shell, Windows ARM64, WSL2. The Gateway stays unavailable on Windows.
- Economic evidence remains inconclusive; no token, cost, quota or speed claim is made.

## 0.9.1 - Output integrity fix for the Bash reducer

- Fixed: with `--reduce`, a chained command such as `git log -p; ls` could be shown as a `git log` summary that silently left out the later commands' output. The complete original was still saved, but the view did not show it.
- The `--reduce` hook now uses an allowlist: `git diff`, `git log`, `pytest`, `python -m pytest`, `python -m unittest` and `cat` of one file, in the Gateway's plain argument grammar, optionally after `cd DIR && ` and before ` 2>&1`. Everything else is delivered unchanged, including quoting, variables, pipes, chains, wrappers, nested shells, scripts and unknown programs.
- Fixed: the "lines shown" count no longer includes lines LAST7 generated, the omitted-line count now covers every omitted line, and a `git log` view mentions files-changed summaries only when the output has them.
- Behavior change: much less is reduced than in 0.9.0. Builds (`make`, `npm test`), scripts, `grep`, `ls`, pipelines and any quoted argument now reach the model in full.
- No new features. No token, cost, quota or speed improvement is claimed.

## 0.9.0 - Experimental Early Access: opt-in Read/Grep reduction policies

- New opt-in Read/Grep reduction policies: `--reduce-tools-classic` (frozen FC-03.3 behavior) and `--reduce-tools-adaptive` (economic gate, preserved error matches, exact recovery recipes, local circuit breaker). Choose one; both are off by default.
- Default behavior is unchanged from 0.8.6: no new hook, event field or launcher resolution without a policy flag. Pinned by `tests/test_default_parity.py`.
- Adaptive's default floor (100,000 characters) is above Claude Code's observed tool-output limits, so it does not engage without `LAST7_REDUCE_MIN_CHARS`; install prints a warning.
- Measured economics are mixed and workload-specific; see `docs/EVIDENCE-0.9.0.md`. No universal savings, Fable, Codex or quota claims.

## 0.8.6 - Platform scope and compatibility fixes

- macOS and Linux are the supported platforms. Windows is deferred to a future release; CI no longer runs Windows jobs, and the Windows installation instructions were removed from the usage guide.
- `guard exec` no longer assumes POSIX-only process APIs (`SIGHUP`, `killpg`), and Gateway diagnostics no longer assume `O_NOFOLLOW`. This does not make Windows supported.
- Tests read repository files as UTF-8, and hash-pinned arena fixtures keep their line endings on checkout.
- Installation docs now list Git as a requirement; outdated version pins and upgrade commands were corrected.
- No new features or dependencies, and no new performance claims. MIT licensed.
- Known limitation (installer logic unchanged): on Debian or Ubuntu without `python3-venv`, `install.sh` can pick a system Python that cannot create a virtual environment and stops with an error. Install the matching `python3.X-venv` package and run it again.

## 0.8.5 - Instant preview

- Added `last7 try`: a read-only preview of the reducer on a real `git diff` of your repository (last 1, 3, 10 or 30 commits; committed changes only). No hooks, permission changes, AI calls or network requests. Numbers are shown only after a temporary copy of the original matches byte for byte; the copy is then deleted.
- `last7 try --share` prints a counts-only summary you may post to Discussion #10. Nothing is sent.
- It reports character reduction, **not** measured token, cost or quota savings.
- No reducer, Gateway, benchmark or payment changes.
- Limitation: `last7 try` removes its temporary copy of the diff on normal exit, errors and Ctrl-C. If the process is terminated or force-killed (SIGTERM, SIGKILL, power loss), an owner-only copy may remain in a `tmp*` folder in the system temporary directory until you or the OS remove it.
- Known limitation (installer unchanged in this release): on Debian or Ubuntu without `python3-venv`, `install.sh` can pick a system Python that cannot create a virtual environment and stops with an error. Install the matching `python3.X-venv` package and run it again.
- Known issue (also in earlier releases): on Windows recovery cannot be verified, so output is not reduced and `last7 try` shows no result; the CI Windows jobs fail.

## 0.8.4 - Gateway engagement fix

- Root cause (reproduced offline against the real installed runtime and the project's own hook config): the installed `last7` launcher enters through `cli.main`, whose `guard hook` handler ignored `--reduce` and `--gateway`; only `python -m last7` honored them. The hook therefore exited 0 with no output and no `gateway.diag`, so the Gateway never ran and PostToolUse reduction was also off. Rules, hooks, command recognition and permissions were all correct. Fixed by forwarding both flags (still ignored with `--observe-only`). Regression test drives the console-script entry. No permission, sandbox or fail-open behavior changed.

## 0.8.3 - Reliability hotfix

- Malformed-input counter: confirmed that the test suite itself fed 17 garbage hook/statusline inputs per run into the checkout's own `.last7/runtime/stats.json` (observed 2311 -> 2328 -> 2345 over two runs; 51 = 3 runs). The suite no longer touches the checkout's counter, and ignored inputs are now counted by reason code only (`malformed_reasons`: empty, not_json, not_object, no_session_id, no_event_name). The 2,260 earlier records are very likely the same pollution, but that is inferred, not proven. `last7 doctor` prints exact per-gate permission rules (two exact rules for one test command, no wildcard; never written for you).

- Gateway diagnosis (from code and the supplied evidence; no live session re-run): it engages only when the project registers the Bash hook, the command is a strictly recognized read-only one (git diff/log, pytest), output is 8000+ characters, no other PreToolUse hook exists, and BOTH the original and the wrapper command are visibly allowed by permission rules. A session that approves commands interactively (no allow rules) correctly yields 0 Gateway results; the 2,855,294 retained bytes and 2,260 malformed inputs are historical, not new activity. No gate was loosened. `last7 doctor` now reports which gate applies and prints the exact opt-in allow rule; it never writes it.
- Installer: the venv no longer lives in `~/.last7` (which is LAST7's data folder; the 0.8.2 script refused to install there, and `--uninstall` could have deleted it). Default is `~/.local/share/last7`; upgrades build beside the old install and restore it on any failure; sensitive folders are refused; legacy marker-checked venvs are migrated; the shell profile is never edited.
- No engine, benchmark or payment changes; every 0.8.1/0.8.2 limitation stands. Payment status never affects functionality.

## 0.8.2 - Installation integrity

- Added `scripts/install.sh`: picks a compatible Python (3.10+; skips macOS Pythons that report an empty macOS version, which crash pip's certificate store), creates a private environment in `~/.last7`, links `~/.local/bin/last7`, supports upgrade, `LAST7_REF` rollback and `--uninstall`. No sudo, TLS verification untouched.
- `last7 doctor` now reports install state, PATH, stale installs, platform, and the Homebrew Python 3.15 macOS pip/pipx failure, each with a one-line fix and a short quick start.
- Diagnosed: on the Homebrew Pythons observed on macOS 26 (3.13.18 and 3.15.2), `platform.mac_ver()` is empty, so pip 26.2.2's bundled truststore raises `ValueError` before any download; pipx (which bootstraps pip with its own Python, here 3.15) fails for every target. python.org 3.14 works. Not a LAST7 or certificate defect.
- No engine, benchmark or payment changes; all v0.8.1 limitations stand (weekly savings UNMEASURED, APEX benefit not established, payments to LAST7 not yet verified end to end).

## 0.8.1 - Adaptive execution efficiency (Experimental Early Access; notes: docs/RELEASE-0.8.1.md, evidence: docs/ECONOMICS.md)

- Added: pre-execution gateway (`--gateway`), operating profiles (`--profile standard|adaptive|survival`), APEX precision rules in the reducer (one-off exceptional records, command-term lines, density gate, original line numbers on every omission), `last7 quota apex` (advisory profile; measured / estimated / projected capacity), evidence schema 2 (`last7 quota evidence`).
- Added: `last7 value` (personal value receipt: measured local values only, no inferred savings, at most one optional invitation, permanent dismissal, never in model-facing output); optional 5 USDT payment on TRON (TRC20, default) or BNB Smart Chain (BEP20), each with its own confirmation gate: `last7 buy` serves a local page and verifies a transaction hash read-only on-chain (network, success/solidified receipt, official token contract, recipient, amount in base units, finality, per-network local dedup; a confirmed transfer is not purchaser identity; no signed receipts); `last7 believer` badge from a local record; landing page `site/index.html`; reducer view now carries original size and sha256. Every capability remains free; the unsolicited support hint after `preserve` was removed.
- Fixed: a spill file of the same name and size could be reused after tampering; it is now trusted only if bytes and 0600 mode are exact, and a symlink at the path is refused (fail open).
- Evidence: 51-session controlled series (pre-APEX): -25.6% cost per accepted task, -34.6% provider tokens, observed five-hour consumption 14 vs 10 points (28.6%, audited bound ~10%); 12-session six-arm comparison (n=2); APEX incremental value NOT established (pin-triage run stopped, inconclusive); weekly savings UNMEASURED.

## 0.8.1 (experimental) - direct output reducer

- Added `guard install --claude --reduce` (opt-in, experimental): a `PostToolUse` `updatedToolOutput` rewrite of large
  (>= 8,000 chars) successful, plain-text Bash output. The model sees the head, the tail, every diagnostic-looking line
  and a notice; this is a lossy preview, not lossless compression. The full output is saved byte-exact to an owner-only,
  size-capped (5 MB/file, 20 MB/dir), 7-day `.last7/runtime/spill/` file. Failures, interrupted or image output, JSON,
  binary-like output and unknown response shapes are untouched; it stands down when any other PostToolUse hook may
  apply to Bash, and `LAST7_NO_REDUCE=1` or `.last7/runtime/reduce.off` disables it. Offline byte reduction is measured
  (benchmarks/evidence/mission-12-1-3); provider-measured token and quota savings are NOT demonstrated.

## 0.8.1 - Faster hooks, clearer circuit-breaker guidance (experimental early access)

- Hook engine: `last7 guard hook` dispatches directly (no CLI import tree), per-event imports are lazy, and Claude's post-tool waste analysis uses a validated incremental sidecar that falls back to the full analysis on any doubt. Measured median wall time of the production-style hook command fell from about 62 ms to about 28 to 30 ms. Outputs, events and alert state were byte-identical to v0.8.0 over 6,269 replayed hook calls.
- Circuit breaker: the deny message is now short, class-aware guidance (exit code and a fixed failure class only; no command or output text is stored or shown) instead of "run it again (it will be allowed)". One live session showed the v0.8.0 deny followed by identical retries; offline tests do not show the model changes strategy.
- Benchmark: OS-sandboxed arms, exact `.claude/.cc-writes` tolerance in the grader, a three-arm plan (native, published v0.8.0, current), competitor manifest with RTK and Context Mode identity-verified and NOT TESTED.
- Evidence and limits: all economic runs are inconclusive; no token, cost or quota savings are proven, and no real local session contained repeated failures, redundant reads or oversized output. See `docs/RELEASE-0.8.1.md` and the opt-in `docs/EARLY-ADOPTERS.md`.

## 0.8.0 - Active loop prevention (opt-in, experimental early access)

- Release notes, benchmark methodology and limitations: `docs/RELEASE-0.8.0.md`. Offline controlled demo: `python3 docs/examples/circuit-breaker-demo.py`. A four-session A/B run (one task, n=2 per arm) passed acceptance everywhere and is INCONCLUSIVE: LAST7 produced no advisories or interventions, and one native session had a cold cache. No live intervention evidence, savings, ROI or competitor claim exists.

- Benchmark runner supports arm C (LAST7 active) beside A/B, an optional unit-test-only Bash tool for every arm, the `ledger-sync` task (visible tests that fail first, hidden acceptance kept outside workspaces), `python3 -m benchmarks.configs preflight|suite-report`, and `benchmarks/competitors.json` (all competitors NOT TESTED). Live sessions were later run only as the inconclusive four-session test above.

- Precision next action (`last7/precision.py`): a deterministic ladder over the developer's mission objectives and observed session evidence. Verification results are labelled verified (fresh), stale (an edit happened after automatic verification), user-confirmed, failed or unknown; agent statements are never read. `last7 guard status` shows the recommended next step. The hook emits only urgent advice (high context/quota, stale verification), once per session through the existing dedupe, cooldown and 300-character cap. Advisory only.
- `benchmarks/configs.py` prepares (without running) a Mission 09.4 suite: arms A native, B advisory, C active intervention, D competitor adapter slots (never installed), a counterbalanced Latin-square schedule, hash-pinned acceptance tests kept outside workspaces, and a per-arm report with cost per successful task (failures stay in the denominator). No efficiency or savings claim is made.

- Waste advisories (advisory only, never blocking): redundant identical searches with no edit or execution since, and output pressure (a prior run of the same call returned 64 KB+; observed bytes are recorded, tokens are only a labelled bytes/4 estimate). Advisories are deduplicated and capped at 300 characters. `last7 guard status --json` adds a `waste` section (detected, observed, after-advisory, `confirmed_prevented` always 0). Deterministic replay workloads are in `benchmarks/workloads.py`.

- `last7 guard intervene --on` enables a deterministic circuit breaker (PROCEED / ADVISE / INTERVENE). `--off` returns to the advisory default; `--allow-once` lets the next eligible repeat through. Requires hooks installed with `last7 guard install --claude --optimize`.
- Intervenes only when the newest session evidence is 3+ identical failing Bash commands with no edit, compaction or other command in between. It denies once per evidence epoch via the documented PreToolUse `permissionDecision: "deny"`, at most 3 times per session with a 10 s cooldown; a retry is then allowed. Network, service, credential, VCS-recovery, verification and version commands are never intervened. `LAST7_NO_INTERVENE=1` disables it.
- Status, dashboard and `last7 guard status --json` report mode, loops, denials, overrides and local overhead. Denials are observed facts, not measured savings; avoided cost is not estimated.

## 0.7.0 - Intelligence engine and continuity

- `last7` (no arguments) and `last7 status` show an intelligence status: HEALTHY, CAUTION, CRITICAL or UNKNOWN from measured quota, context, freshness and detected repeated operations, with observation, reason and next action. Missing, stale or malformed data is UNKNOWN, never healthy. Thresholds are configurable via `LAST7_*` variables. `--demo` is labelled synthetic.
- `last7 preserve` (checkpoint wrapper; `--snapshot` adds an explicit Time Machine snapshot), `last7 continue [--for claude|codex|cursor|any]` (compact handoff, labelled untrusted, never executed) and `last7 share` (preview-first, local-only receipt; write requires `--approve --output`).
- Behaviour change: bare `last7` no longer writes `LAST7.md`. Use `last7 handoff` (or the existing flag forms, e.g. `last7 --dry-run`).
- No new dependencies, no telemetry, no external AI requests. Token savings remain unmeasured.

## 0.6.0 - Time machine

- `last7 snapshot [label]` stores deduplicated, SHA-256 verified copies of project text files in `.last7/timeline/`. Respects Git ignore rules; excludes `.env`, keys and credentials, symlinks, binaries, caches and LAST7 storage. Limits: 512 KB per file, 2000 files, 200 snapshots, 100 MB store. Never touches the Git index or history.
- `last7 record [--interval N] [--yes]` is explicit opt-in foreground recording; snapshots only when files change; Ctrl-C stops. No hooks installed.
- `last7 timeline` lists recorded snapshot IDs, times and changed-file counts.
- `last7 rewind [id] [--to NEW_DIR --yes]` previews and verifies a snapshot, then restores only into a new or empty directory outside the project. Never overwrites the project, never executes code, rejects unsafe paths; files restore non-executable.
- `last7 replay [--open] [--share]` writes an interactive offline dark-mode dashboard (slider, play/pause/prev/next, added/modified/deleted counts, recovery command, voluntary support link). Vanilla JS, strict CSP, no external requests; data is escaped and rendered via textContent. `--share` omits paths, labels and snapshot IDs. Never restores from the browser. `last7 timemachine-demo` runs a labelled synthetic demo.
- Hardening: storage dirs, manifests and objects are symlink-checked and bounded; `.last7/` self-ignores in Git; demo refuses existing destinations. Secret filtering is by file name/type only; contents are not scanned.
- Only recorded history is recoverable; nothing before the first snapshot.

## 0.5.1 - Terminal support and recovery polish

- `last7 support [--open] [--dismiss]` shows the voluntary support page (suggested 15 USDT, BEP20/TRC20) in the terminal. A single optional hint appears after `last7 checkpoint` on an interactive terminal only, never in piped output, CI, hooks or agent context; `--dismiss` hides it permanently. No backend, tracking, payment verification or feature gating.
- `last7 resume` highlights the first recorded next action, labelled unverified and never executed.

## 0.5.0 - Advisory optimizer and safer recovery

- Opt in to Claude Code tool guidance with `last7 guard install --claude --optimize`. Read reuse requires verified coverage from a successful text response and a matching file snapshot. Advisories leave tool permissions and results unchanged. Reinstall existing opt-in hooks to record the new coverage evidence.
- Resume labels saved notes and goals as unsigned and untrusted. Checkpoint reads are restricted to bounded regular files, and automatic capture records completion after the checkpoint is written. Version 0.4.0 checkpoints remain readable.
- `last7 agents` reports provider capabilities. Claude Code Guard has fixture coverage, Codex has an experimental normalization helper outside the installed hook path, and Cursor can use the local handoff workflow. [Compatibility](docs/COMPATIBILITY.md)
- Benchmarks use operator-owned acceptance checks, isolated candidate execution, and replayable attempt records. The test matrix runs both application and benchmark suites on Linux, macOS, and Windows.
- Historical pilot results include favorable, unfavorable, and invalid outcomes. None meets the hardened validation protocol, and the release claims no general token, time, or cost savings. [Evidence and limitations](docs/EFFICIENCY.md)
- The optional funding page and address validators are included. The static support page is configured with two maintainer-supplied USDT receiving addresses (BEP20, TRC20); the page works only once the maintainer enables GitHub Pages. No backend, tracking or transaction verification.

## 0.4.1 - Presentation polish

- Shared interactive renderer for the live dashboard, watch mode and synthetic demo, with ASCII panels, capacity meters and a compact layout for smaller terminals.
- A terminal report dashboard and a responsive, offline HTML report with historical quota readings, detector advisories, objective verification and collapsible evidence.
- Redesigned SVG receipt with privacy-safe defaults, plus refreshed first-run guidance and generated demo examples.

## 0.4.0 - Developer experience

- Guided project-local setup with Smart Guard, Monitor Only and Continuity Only profiles. Setup previews configuration changes, preserves existing statuslines and checks the hook launcher from an isolated Python process.
- A terminal dashboard with quota resets, stale readings, estimated cost, retained operation counts, objective evidence and checkpoint availability. Redirected and plain output use a single snapshot.
- Concise and detailed reports, self-contained HTML and redacted SVG, Markdown and JSON receipts. Existing receipt output flags remain supported.
- An offline demo generated from bundled synthetic data, settings inspection and previewable project integration removal.

## 0.3.0 - Intelligence Efficiency Engine

- `last7 guard install --claude | status | uninstall`: opt-in, project-local Claude Code integration using documented command hooks and statusLine. Previews a diff, merges with existing settings, backs up, preserves/restores an existing statusLine (explicit `--replace-statusline`), removes only LAST7-owned entries, never writes global settings, reports unsupported or missing Claude Code versions.
- Waste detection from tool lifecycle hooks (`PostToolUse`, `PostToolUseFailure`, `SubagentStart`, `SessionStart`, `PostCompact`): repeated unchanged reads, repeated failures, excessive retries, repeated operations with no edit, subagent fan-out. `confirmed` vs `suspected`, deduplicated and rate-limited, advisory by default (`--inject-context` is opt-in). Stores only salted fingerprints and coarse metadata.
- Usage measurement from statusline JSON: 5h/7d rate-limit %, reset times, context %, session cost; absent/stale explicit, never zero.
- `last7 live`: snapshot (or `--watch`) of readings, operations, advisories and mission.
- Verified missions: `mission start | status | confirm | verify | finish` with file, test, git-commit, git-changed and manual objectives; automatic vs manual evidence; tests run only with explicit authorization and a user-signed mission file.
- `last7 report` and `last7 receipt [--format json] [--output F] [--svg F]`: sanitized, path-free receipts with measurement limitations; nothing is written unless asked.
- Optional recovery: `--checkpoint-at PCT` creates at most one local checkpoint per window/threshold (cooldown 1 h). Source code is never touched.
- `last7 bench`: reproducible synthetic benchmark (detector accuracy, false positives, mission evidence, hook overhead, storage, report time).
- 82 new tests (141 total); concurrency fix for simultaneous first-writes. SECURITY.md, CONTRIBUTING.md, issue templates, roadmap, benchmark and sponsorship docs.
- v0.1/v0.2 commands, outputs and exit codes preserved (new exit code 5: authorization required).


## 0.2.0

- Task detection is comment-aware; matches carry `high`/`low` confidence and non-comment mentions are ignored (counted in warnings).
- Evidence-based detection of Python, JS/TS, React, Rust, Go, manifests, test config, entry points and existing agent instruction files.
- Handoff separates observed facts, user-supplied context, unverified claims (`--claim`) and next actions (user vs. suggested). Scan warnings added.
- `--format markdown|json|both`, `--compact`; documented JSON schema (`docs/SCHEMA.md`).
- Local checkpoints: `last7 checkpoint`, `last7 checkpoints`, `last7 resume` (stored in `.last7/checkpoints/`).
- `last7 doctor` (no network), `last7 kit list|install`, NO_COLOR-aware output.
- Opt-in Agent Kit: 7 read-only agent definitions and 8 skills for Claude Code and Codex (`agent-kit/`, `docs/AGENT_KIT.md`).
- Hardening: control-character stripping, more secret shapes and sensitive names, symlink-safe checkpoint paths, malformed checkpoint handling.
- CI matrix (Linux, macOS, Windows). v0.1.0 behavior and exit codes preserved.

## 0.1.0

- Initial release: `LAST7.md` handoff generator.
