# LAST7 command reference

## Setup and configuration

| Profile | Behavior |
| --- | --- |
| Smart Guard | Records tool observations and emits rate-limited advisories. Installs the statusline when the settings permit it. `--checkpoint-at 90` enables automatic local checkpoints at a measured 90% in either quota window. |
| Monitor Only | Records tool observations and installs the statusline when compatible. Advisory messages, context injection and automatic checkpoints are off. Reports can still show suspected repetition. |
| Continuity Only | Uses manual handoffs and checkpoints. If LAST7 project integration already exists, setup previews its removal before asking for approval. |

`last7 init` inspects the Git root when available and otherwise uses the current directory. Run monitoring, reports and continuity commands from your project root. `last7 settings` shows settings on disk. Check Claude Code's `/status` and `/hooks` for settings that are active in that session. Claude Code's managed policies and per-session overrides can change effective behavior.

Setup uses `.claude/settings.local.json` and an absolute Python path with isolated imports. You can reopen a shell without activating the environment for hooks to run. The installed package must remain at that path. If your statusline belongs to another integration, LAST7 preserves it and configures only the observation hooks. A recovery threshold requires the LAST7 statusline. Existing LAST7 hooks in shared or user settings must be resolved before setting up another copy.

The existing `last7 guard install --claude`, `last7 guard status` and `last7 guard uninstall` commands remain available. Legacy portable commands may depend on PATH, especially with `--shared`. `last7 uninstall` previews project changes before applying them and retains runtime data.

## Live and reports

```sh
last7 live                     # snapshot
last7 live --watch              # refresh in a capable terminal; Ctrl+C to exit
last7 live --plain              # one plain-text snapshot
last7 report --concise
last7 report --detailed
last7 report --format markdown
last7 report --format json --all-events
last7 report --html --output report.html
last7 report --html --output report.html --open --force
last7 receipt --format json --output receipt.json
last7 receipt --svg receipt.svg
```

Use `--include-details` to put local mission details in a receipt. Review reports before sharing because local reports can include mission titles and evidence. All exports stay local until you share them. Files require an explicit path, and existing regular files require `--force`.

- On a supported terminal, `last7 report` displays a dashboard. Redirected output and `--output` default to Markdown. An explicit `--format` works in terminals and scripts.
- Quota fields are account-wide and depend on the session type and Claude Code version. An absent reading is unknown. A reading over ten minutes old, or one past its window reset, appears stale. HTML reports label each quota reading as historical and assess its staleness as of report generation.
- Context utilization describes a context window. Cost figures come from Claude Code's client-side estimate. A report's estimated cost change uses successive retained readings from the same session.
- Dashboard counts cover locally retained records and can span multiple sessions. Repeated operations are detector findings, and suspected waste may be legitimate. Confirmed failures are observed failure events.
- LAST7 has no baseline for tokens saved. Account-wide quota changes cannot be attributed to individual missions.
- Tool hooks retain timestamps, tool names, coarse categories and salted fingerprints. Prompt text, source, full commands and tool output are excluded. Add `.last7/` and `.claude/settings.local.json` to your project ignore rules.

## Missions and recovery

```sh
last7 mission start "Add login" --file login.py --manual "Reviewed the change"
last7 mission status
last7 mission confirm 2
last7 mission finish
last7 checkpoint --goal "Add login" --next "Add registration tests"
last7 checkpoints
last7 resume
last7 --format both --compact
```

A mission can check file changes, Git commits, test exits or manual confirmation. File checks prove existence or modification, with no check of file correctness. Test objectives execute only with explicit authorization and a mission signed by the current user. See `last7 mission --help` for objective options.

Checkpoints and handoff files transfer project state and developer notes. `last7 resume` prints recovery context and leaves code untouched. See [the handoff schema](SCHEMA.md) and [Agent Kit](AGENT_KIT.md).

## Reproduce the README examples

```sh
last7 demo
last7 demo --html docs/examples/report.html --svg docs/examples/receipt.svg --force
```

Both commands use bundled synthetic fixtures. You can copy the dashboard text from stdout or capture it with your terminal recorder. The demo leaves project runtime data untouched. To verify a real Claude Code session, follow [the live verification protocol](BENCHMARK.md).

## Time machine (v0.6.0)

```
last7 snapshot "before refactor"      # manual snapshot
last7 record --yes                    # opt-in; Ctrl-C to stop
last7 timeline
last7 rewind                          # list; then:
last7 rewind <id>                     # preview + integrity check
last7 rewind <id> --to ../restored --yes
last7 replay                          # .last7/replay.html
last7 timemachine-demo                # synthetic offline demo
```
Recovery targets must be new or empty directories outside the project. Add `.last7/` to `.gitignore`.


---

# Extended reference (moved from the README in v0.8.4)

### The problem, and what LAST7 does

AI coding agents run into limits: a usage quota, a full context window, repeated work, and sessions that end mid-task. LAST7 reads only local measurements, labels every number by how it was obtained, and turns them into one next action. It never blocks a tool, bypasses a limit, or calls an AI service.

```sh
last7                    # intelligence status: HEALTHY / CAUTION / CRITICAL / UNKNOWN + next action
last7 preserve --goal "..." --next "..."   # save progress as a local checkpoint (add --snapshot for a Time Machine snapshot)
last7 continue --for codex                 # compact, untrusted-labelled handoff for any agent
last7 share                                # preview a privacy-safe progress receipt; save only with --approve --output FILE
last7 status --demo                        # offline demo, clearly labelled synthetic
```

Quota, context and freshness readings are verified live on Claude Code (interactive session, one maintainer test) and need `last7 init`; without them LAST7 reports UNKNOWN rather than guessing. Codex usage monitoring is unsupported and Cursor has no usage source: they can use `continue` handoffs only. A sample share receipt is in [docs/examples/share-receipt.md](docs/examples/share-receipt.md). Thresholds are configurable with `LAST7_QUOTA_CAUTION`, `LAST7_QUOTA_CRITICAL`, `LAST7_CONTEXT_CAUTION`, `LAST7_CONTEXT_CRITICAL`. Token savings are not measured or claimed. See the [compatibility matrix](docs/COMPATIBILITY.md) and [release notes](docs/RELEASE-0.7.0.md).

### Time Machine

Agents edit fast and sometimes break things. LAST7 records what your project looked like, so you can look back and recover.

- **Record:** `last7 snapshot` for a manual snapshot, or opt in to `last7 record` (Ctrl-C stops it). Content is deduplicated, SHA-256 verified and size-bounded.
- **Timeline:** `last7 timeline` lists real recorded snapshots with times and changed-file counts.
- **Replay:** `last7 replay --open` builds an interactive offline dashboard with a slider, play/pause and added/modified/deleted counts. `last7 replay --share` strips paths, labels and snapshot IDs. See the [synthetic example page](docs/examples/timemachine-replay.html) (download and open locally).
- **Recover safely:** `last7 rewind <id>` previews and verifies a snapshot. `last7 rewind <id> --to ../restored --yes` restores only into a new, empty directory outside your project. It never overwrites the original or runs recovered code, and the browser page cannot restore files.

Real output of `last7 timemachine-demo` (fake project in a temporary directory; **all data is synthetic**):

```text
Make every token count.

SYNTHETIC DEMO: fake project in a temporary directory; no real data.

1. Original state     -> snapshot 2de782162071 (2 files; .env excluded)
2. Modified           -> snapshot 50b8f81148c3 (2 files changed)
3. Recorded timeline:
   ID            TIME                  CHANGED  FILES  KIND
   2de782162071  2026-12-07 21:52:42         2      2  manual  original
   50b8f81148c3  2026-12-07 21:52:42         2      3  manual  after edits
4. Isolated recovery  -> .../recovered
   recovered app.py: print('v1')
   original  app.py: print('v2 - broken') (untouched)
```

Only history recorded *after* your first snapshot is recoverable. `.env`, key and credential files (by name), symlinks, binaries and Git-ignored files are skipped, but file **contents are not scanned**: secrets hardcoded in ordinary source files are stored locally. `.last7/` is self-ignored by Git; keep it private. See [usage](docs/USAGE.md#time-machine-v060).

### Quick start

**Prerequisites:** Python 3.10+ and Git (needed only to install from GitHub). Claude Code is needed only for the usage features below.

```sh
# With pipx (recommended)
pipx install git+https://github.com/vasabiiagent/last7.git@v0.10.0
last7 status --demo           # offline synthetic demo, no setup
last7 init                    # in your project: enable local Claude Code usage observation
last7                         # your intelligence status

# Without pipx: run straight from source
git clone --branch v0.10.0 https://github.com/vasabiiagent/last7.git
cd last7 && python3 -m last7 timemachine-demo
```

In your own project:

```sh
last7 snapshot "before refactor"
last7 record --yes            # optional, opt-in; Ctrl-C to stop
last7 timeline
last7 replay --open           # or: last7 replay --share
last7 rewind <id>             # preview; add --to ../restored --yes to recover
```

Add `.last7/` to your `.gitignore` if you track a custom ignore policy (LAST7 also self-ignores it).
### Also in LAST7

- **Context recovery and agent handoffs:** `last7 checkpoint --goal "..." --next "..."`, then `last7 resume` in the next session or agent. Notes are labelled unsigned and untrusted.
- **Claude Code usage insights:** `last7 init`, `last7 live`, `last7 report` show what Claude Code consumed and which operations repeated, with an optional shareable `last7 receipt`. Run `last7 demo` for an offline preview of synthetic data.
- Guard hooks and objectives are opt-in and advisory. Savings are measured on one workload family only; see [the economics](docs/ECONOMICS.md) and [the older evidence](docs/EFFICIENCY.md). Quota readings are account-wide, and detector findings can be heuristic.
### Install, update and remove

If pipx is unavailable, install it with your platform's package manager, such as `brew install pipx` on macOS, or use the [pipx installation guide](https://pipx.pypa.io/stable/installation/). If the shell cannot find a pipx-installed executable, follow pipx's PATH instructions or run the executable using its full path. LAST7 setup makes no system Python or global PATH changes.

To install into a dedicated virtual environment:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install git+https://github.com/vasabiiagent/last7.git@v0.10.0
.venv/bin/last7 init
```

Installing from a Git URL needs Git. macOS and Linux are the supported platforms; Windows x64 is CI-validated, not yet live-accepted: install with `scripts\install.ps1` (PowerShell 5.1 or 7; no administrator rights, no PATH or execution-policy change) and see `docs/COMPATIBILITY.md`.

Examples pin the v0.10.0 tag. Drop `@v0.10.0` to track the default branch:

```sh
pipx install git+https://github.com/vasabiiagent/last7.git@v0.10.0
```

Update with `pipx install --force git+https://github.com/vasabiiagent/last7.git@<newer-tag>` or the virtual environment's `python -m pip install --upgrade git+https://github.com/vasabiiagent/last7.git@<newer-tag>`. After relocating or replacing an environment, rerun `last7 init` to update the launcher path.

Run `last7 uninstall --dry-run` in each configured project, then `last7 uninstall` to approve project integration removal. Run `pipx uninstall last7` to remove the package, or use `python -m pip uninstall last7` inside the installation environment. Checkpoints, reports and locally recorded observations are kept.

### v0.9.0 (experimental): Read/Grep reduction policies
`last7 guard install --reduce --reduce-tools-classic` or `--reduce-tools-adaptive` (not both). Classic reduces log-like Read results of 12,000+ characters and long same-file Grep runs. Adaptive adds an economic gate: floor `LAST7_REDUCE_MIN_CHARS` (default 100,000, which stock Claude Code never returns, so set it deliberately, for example 20000 for a trial), preserved error-like matches, `Read <file> offset=n limit=m` recovery recipes and a recovery circuit breaker (state in `.last7/runtime/econ.json`). Results so far are mixed: see `docs/EVIDENCE-0.9.0.md` before enabling either.

### Optimizer (opt-in, advisory)

`last7 guard install --claude --optimize` enables advisory-only guidance. Read reuse requires a successful text response with verified line coverage and a matching bounded file snapshot. Unknown response formats and changed files do not qualify. LAST7 stores fingerprints and coverage, and the hook leaves tool permissions and results alone. Reinstall existing opt-in hooks to record the new coverage evidence.

**Active loop prevention (opt-in, v0.8.0).** `last7 guard intervene --on` makes the pre-tool hook deny, once, a Bash command that already failed 3+ times identically with no edit or other change in between, using Claude Code's documented `permissionDecision: "deny"` with a short reason. Retrying unchanged is then allowed; `last7 guard intervene --allow-once` overrides explicitly and `last7 guard intervene --off` restores advisory-only mode. LAST7 never runs alternatives or grants permissions, and exempts network, service, credential, VCS-recovery and verification commands. Savings are not measured: `last7 guard status --json` reports observed denials, overrides, what the agent did next and hook overhead only.

Claude Code Guard is fixture-tested. Codex has a fixture-tested experimental normalization helper outside the installed hook path. Cursor can use the provider-neutral checkpoint and text handoff workflow. Checkpoints label stored notes as unsigned and untrusted. [Compatibility matrix](docs/COMPATIBILITY.md)

The historical recovery pilot showed lower estimated cost and wall time on average, with one additional completed pair showing worse results. Waste prevention showed no reduction in repeated operations and took longer on average. These exploratory observations do not support general savings claims. [Reconciled evidence and limitations](docs/EFFICIENCY.md) · [Pinned competitor comparison](docs/AUDIT-0.5.0.md#competitors-and-native-recovery)

### v0.8.0 Early Access: active loop prevention (opt-in, experimental)

v0.8.0 adds three **experimental** capabilities on top of the advisory optimizer: an opt-in circuit breaker for repeated identical failures, waste advisories (redundant searches, oversized outputs) and a precision next-action ladder. **Advisory mode stays the default. Active intervention is off until you run `last7 guard intervene --on`.**

```sh
python3 docs/examples/circuit-breaker-demo.py   # about 1 second, offline, real hook code on a synthetic fixture
```

The demo is a controlled demonstration, not a live agent session, and it measures nothing about savings.

**Evidence status, stated plainly.** The benchmark harness is validated; economic benefit is **not** proven. In the four-session A/B run on one task, all sessions passed independent acceptance, and LAST7 produced zero advisories and zero interventions because the task gave it nothing to act on. The first arm-A session had a cold cache (10,140 cache-creation tokens against about 3,950 in the other three), which accounts for its higher estimated cost; the warm sessions cost the same within $0.0004, plus about 0.8 to 0.9 s of hook time for LAST7. There is **no live evidence that the circuit breaker prevents cost**, and no competitor was tested. [Methodology, results and limitations](docs/RELEASE-0.8.0.md)

**Early adopters wanted.** Try it on real work and share privacy-safe evidence (counts, estimated costs and outcomes, never code, prompts or paths): see [how to contribute evidence](docs/RELEASE-0.8.0.md#contribute-evidence). Install the current Early Access version with `pipx install git+https://github.com/vasabiiagent/last7.git@v0.10.0` (see Quick start).

### v0.8.1 (experimental): faster hooks, clearer breaker guidance

The hook engine is about 54% faster per call (median about 62 ms to about 28 to 30 ms, measured offline), and the circuit breaker's deny message now gives short, class-aware guidance instead of inviting an unchanged retry. **Savings in tokens, cost or quota remain unproven**: every live comparison so far was inconclusive because LAST7 had nothing to act on, and a replay of real local sessions found no repeated failures, redundant reads or oversized outputs. [Release notes and all results](docs/RELEASE-0.8.1.md) · [Opt-in, local-only Early Adopter program](docs/EARLY-ADOPTERS.md)
