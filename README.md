<p align="center">
  <img src=".github/assets/hero.svg" alt="LAST7. Make every token count. Same model. Less waste. Open-source AI efficiency engine: free, local-first, MIT licensed." width="100%">
</p>

<p align="center">
  <a href="#install">Install</a> · <a href="#how-it-works">How It Works</a> · <a href="#evidence">Evidence</a> · <a href="#compatibility">Compatibility</a> · <a href="#public-arena">Public Arena</a> · <a href="docs/README.md">Docs</a> · <a href="#optional-support">Support</a>
</p>

<p align="center">
  <a href="https://github.com/vasabiiagent/last7/releases"><img src="https://img.shields.io/github/v/release/vasabiiagent/last7?color=FD5603&labelColor=080808" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/vasabiiagent/last7?color=FD5603&labelColor=080808" alt="MIT license"></a>
  <a href="https://github.com/vasabiiagent/last7/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/vasabiiagent/last7/ci.yml?branch=main&label=CI&labelColor=080808" alt="CI status"></a>
  <a href="https://github.com/vasabiiagent/last7/stargazers"><img src="https://img.shields.io/github/stars/vasabiiagent/last7?color=FD5603&labelColor=080808" alt="GitHub stars"></a>
  <a href="https://github.com/vasabiiagent/last7/graphs/contributors"><img src="https://img.shields.io/github/contributors/vasabiiagent/last7?color=FD5603&labelColor=080808" alt="Contributors"></a>
</p>

**LAST7 is a free, local-first tool that trims large output from a few recognized commands your coding agent runs, keeps the exact original recoverable, and makes no AI calls of its own.** MIT, no signup, no telemetry. v0.9.1 *Experimental Early Access*.

<a id="install"></a>
## Install (free, about 20 seconds; macOS, Linux or Windows x64, Python 3.10+ and Git)

No sudo. Debian/Ubuntu: if creating the virtual environment fails, install the `venv` package matching the selected Python (for example `python3.13-venv`) and run the installer again. The shell installer in this checkout (`sh scripts/install.sh`) skips Python builds missing `venv` or `ensurepip` before changing an existing installation.

```sh
curl -fsSL https://raw.githubusercontent.com/vasabiiagent/last7/v0.10.0/scripts/install.sh | sh
```

**Windows x64** (PowerShell 5.1 or 7; no administrator rights; it never edits PATH, the execution policy or Claude settings; it prints the folder to add to PATH):

```powershell
irm https://raw.githubusercontent.com/vasabiiagent/last7/v0.10.0/scripts/install.ps1 | iex
```

Windows x64 is a **Preview**: CI-validated, not yet accepted in a live Claude Code session: see [Windows](docs/COMPATIBILITY.md#windows) and [the acceptance procedure](docs/WINDOWS-ACCEPTANCE.md).

Prefer to read it first: `curl -fsSLO https://raw.githubusercontent.com/vasabiiagent/last7/v0.10.0/scripts/install.sh && less install.sh && sh install.sh`. TLS is never weakened, your `~/.last7` data is never touched, a failed upgrade restores the previous install. If `last7: command not found`, add `~/.local/bin` to your PATH (the installer prints the line).

<img src=".github/assets/onboarding.svg" alt="Onboarding: install, activate, verify, work, measure. Three states: Installed, Observing, Gateway engaged." width="100%">

### Quickstart

```sh
last7 doctor     # 1. checks Python, PATH and setup; prints the fix for anything off
last7 try        # 2. read-only preview on a real git diff of your repository
last7 guard install --claude --profile adaptive   # 3. in your project: wire the Claude Code hooks
```

Then **restart Claude Code** in that project so the hooks load.

`last7 try` compares characters before and after on recent commits, checks that the original is recoverable, and installs nothing. It is not a token-savings measurement. `last7 try --share` prints a counts-only summary you may post to [Discussion #10](https://github.com/vasabiiagent/last7/discussions/10). No large diff? `last7 demo` shows a synthetic example.

### Installed is not engaged

1. **Installed:** `last7 doctor` is green. Nothing is optimized yet.
2. **Observing:** the guard hooks are registered in the project; LAST7 reads local measurements.
3. **Gateway engaged:** only when the project's `.claude/settings.local.json` *visibly allows* both an exact read-only command and its LAST7 wrapper. LAST7 never grants permissions and stands down otherwise. `last7 doctor` prints the exact two rules for your project; example shape (copy yours from doctor):

```json
{"permissions": {"allow": ["Bash(git diff HEAD~3 HEAD)", "Bash(<launcher printed by doctor> git diff HEAD~3 HEAD)"]}}
```

Exact commands only: never wildcards, never broad `Bash`, no sandbox changes. Only git diff/log and pytest output of 8,000+ characters is reduced; everything else is delivered unchanged, and any uncertainty fails open.

**Real eligible test:** after the restart, ask Claude Code to run the exact `git diff` command you allowed, on a diff large enough to exceed 8,000 characters. Then run `last7 status` and `last7 value` to confirm the Gateway engaged.

## How It Works

<img src=".github/assets/architecture.svg" alt="Architecture: AI coding agent, LAST7 intelligence layer with nine capabilities classified active, advisory or experimental, efficient workflow." width="100%">

| Capability | Class | What it is |
|---|---|---|
| Output Optimization (Reducer, Gateway) | Experimental, opt-in | Reduces large output of recognized commands only (`git diff`, `git log`, `pytest`, `python -m pytest`, `python -m unittest` and `cat` of one file); everything else is left unchanged. Exact original is kept. Live-verified once, see below |
| Read/Grep Reduction (Classic, Adaptive) | Experimental, opt-in, off by default | Mixed measured results: cheaper on one large read, overhead on small and sequential tasks. See [evidence](docs/EVIDENCE-0.9.0.md) |
| Loop Prevention | Experimental, opt-in | Denies once a command that failed 3+ times identically. Off until `last7 guard intervene --on`; no live cost evidence |
| Precision Retrieval | Advisory | Next-action ladder suggestions; never blocks |
| Waste Detection | Advisory | Flags repeated reads and oversized output as *suspected* |
| Budget Intelligence | Advisory | `last7 quota apex` pressure level; never changes model or limits |
| Economic Evidence | Active (on demand) | Benchmark and live-evidence records |
| Intelligence Continuity | Active (on demand) | `last7 preserve` / `last7 continue` |
| Time Machine | Active (on demand) | `last7 snapshot`, `timeline`, `rewind`, `replay` |
| Agent Handoff | Active (on demand) | Claude-oriented; Codex text is experimental |
| Cursor, Antigravity adapters | Planned | Not available |

Deeper detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/USAGE.md](docs/USAGE.md).

## Evidence

Two separate records. Do not mix them.

### Historical benchmark (pre-APEX LAST7)

<img src=".github/assets/benchmark.svg" alt="51-session controlled benchmark: 34.6% fewer provider tokens, 25.6% lower estimated cost, 32.9% lower completion time, 58.2% fewer tool calls, 28.6% lower observed five-hour quota. One workload family, pre-APEX, estimated cost, weekly unmeasured, APEX unproven." width="100%">

| Controlled workload (51 Claude Code sessions, pre-APEX bundle) | Native | + LAST7 | Change |
|---|---|---|---|
| Provider tokens | 105,689 | 69,087 | **-34.6%** |
| API-equivalent est. cost per task | $0.0726 | $0.0540 | **-25.6%** |
| Completion time | 23.4 s | 15.7 s | **-32.9%** |
| Tool calls | 12.2 | 5.1 | **-58.2%** |
| Observed five-hour quota (1-pt readings) | 14 pts | 10 pts | **-28.6%** |

Measured on one workload (reviewing a 35-54 KB `git diff`); about **1.40x** task capacity is a *projection*, not a measurement. **Weekly quota savings are unmeasured**, APEX's added value is unproven, and other workloads may see no benefit. Cost is an API-equivalent estimate, not subscription billing. Not a universal claim, and no superiority over RTK or any other tool is implied. Details and negative results: [docs/ECONOMICS.md](docs/ECONOMICS.md).

### Current v0.8.4 live evidence

<img src=".github/assets/before-after.svg" alt="v0.8.4 live Gateway session: original 35,088 characters, reduced view 27,665 characters, 21.16 percent character reduction, original SHA-256 verified." width="100%">

**Verified live (v0.8.4, one Mac):** Gateway engaged, original SHA-256 matched the retained spill, 7/7 retained-file integrity checks, 35,088 -> 27,665 characters (-21.16%), 0 AI requests, 0 new malformed inputs. This is character reduction, *not* measured token savings, and 7/7 is not seven agent recovery operations. [Sanitized evidence](docs/EVIDENCE-0.8.4.md).

## Measure your own value

<img src=".github/assets/terminal.svg" alt="Synthetic offline demo output of last7 status, showing measured, estimated, projected and unavailable metrics kept separate." width="100%">

| Command | Does |
|---|---|
| `last7 status` | Intelligence status and next action |
| `last7 quota` | Quota readings: measured / estimated / projected, kept separate |
| `last7 value` | What LAST7 did in this project (measured values only) |
| `last7 live` | Live dashboard of the current session |
| `last7 preserve` | Save a checkpoint of goal, notes and next steps |
| `last7 continue` | Print a handoff to resume in a new session |
| `last7 share` | Local, privacy-safe progress artifact (nothing sent) |
| `last7 doctor` / `last7 demo` | Diagnose setup / offline synthetic demo |
| `last7 guard install --claude --profile adaptive` | Enable hooks in this project |
| `last7 buy` | Optional one-time payment page (local) |

More: [docs/USAGE.md](docs/USAGE.md).

## Compatibility

<img src=".github/assets/compatibility.svg" alt="Verified: Claude Code on macOS. Experimental: Codex handoff text. Planned: Cursor, Antigravity. Gemini, Grok and others are not integrated." width="100%">

| Integration | Status |
|---|---|
| Claude Code 2.1.311 on macOS, Python 3.10+ | **Supported**, **Verified** live |
| macOS Apple Silicon and Intel | **Supported**: CI on `macos-15` (arm64) and `macos-15-intel` |
| Linux | **Supported**: test suite in CI on Ubuntu; live behavior **unverified** |
| Windows x64 | **Preview, CI-validated** on `windows-latest` (Python 3.10, 3.13): full suite, PowerShell 5.1 and 7 installer lifecycle, hook under Git Bash and cmd. Not yet accepted in a live Claude Code session. Gateway is not available. ARM64 and WSL2 are untested. See [COMPATIBILITY](docs/COMPATIBILITY.md#windows) |
| Other Claude Code versions | Unverified; features fail open |
| Codex handoff text | **Experimental**, not verified live |
| Cursor, Antigravity | **Planned**, not available |

Gemini, Grok and other agents are not integrated. No partnerships or endorsements. Details: [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## Public Arena

<img src=".github/assets/arena.svg" alt="Public Arena: Native Claude vs RTK vs Context Mode vs LAST7. Don't trust our benchmarks. Run your own." width="100%">

Run the same task with each tool, then publish the result, win or loss. Privacy-safe screenshots, independent videos and reproducible benchmarks are welcome, voluntarily. Independent submissions so far: **0**.

- [Public Arena discussion](https://github.com/vasabiiagent/last7/discussions/10) · [protocol and scoreboard](docs/PUBLIC-ARENA.md)
- [Official Challenge](https://github.com/vasabiiagent/last7/discussions/9)
- [First 100 Early Adopters](https://github.com/vasabiiagent/last7/issues/7) · [docs/EARLY-ADOPTERS.md](docs/EARLY-ADOPTERS.md)

## Reproduce

Offline tests: `python3 -m unittest discover -s tests`. Benchmark protocol, six-arm RTK / Context Mode comparison (n=2, including unfavorable and inconclusive results) and commands: [docs/ECONOMICS.md](docs/ECONOMICS.md), [docs/BENCHMARK.md](docs/BENCHMARK.md), raw evidence in `benchmarks/evidence`.

## Security, privacy, rollback

Zero runtime dependencies, zero external AI requests, no telemetry. Originals are saved byte-exact (owner-only, size-capped, 7-day) for recovery. Switch off instantly: `LAST7_NO_REDUCE=1`, `LAST7_NO_GATEWAY=1`; remove per project: `last7 guard uninstall --claude --yes`. Roll back: `LAST7_REF=v0.8.5 sh scripts/install.sh`. Uninstall: `sh scripts/install.sh --uninstall` (or `pipx uninstall last7`), then `last7 guard uninstall --claude --yes` per project.

**Older releases:** upgrade or uninstall with the v0.8.2 installer could use `~/.last7` (LAST7's data folder) as its install folder, so `--uninstall` could delete data. Back up `~/.last7` before upgrading from v0.8.2 or earlier; v0.8.3+ installs to `~/.local/share/last7`. **Known issue:** on macOS 26 the Homebrew Pythons observed (3.13.18, 3.15.2) crash pip/pipx; the installer skips them and picks e.g. python.org 3.14. Details: [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md).

<a id="optional-support"></a>
## Optional: pay $5 only if LAST7 earns it

<img src=".github/assets/pay.svg" alt="$5. Once. For good. Every feature is free. MIT, no signup, no subscription, no paywall, payment unlocks nothing." width="100%">

**Every feature is free. Pay $5 only if LAST7 earns it.** MIT, no signup, no subscription, no paywall, no license key, no artificial limits; payment unlocks nothing; nothing in installation or execution asks for payment, and it never appears in model-facing output. A confirmed on-chain transfer is not proof of who sent it. `last7 buy` opens a local page for one optional 5 USDT payment on **TRC20 (primary)** or **BEP20**. No payment to LAST7 has been verified end to end yet. [docs/PURCHASE.md](docs/PURCHASE.md)

## Community

Stars and contributors are shown live by the badges above; nothing here is curated social proof. Try LAST7 on real work and share privacy-safe evidence (counts and outcomes, never code, prompts or paths): [Early adopters](docs/EARLY-ADOPTERS.md) · [Issues](https://github.com/vasabiiagent/last7/issues/new/choose) · [Contributing](CONTRIBUTING.md) · [All documentation](docs/README.md) · [MIT License](LICENSE)

Founder: **Mehrad Arbab**, Founder of LAST7.

**LAST7. Limited Usage. Unlimited Ambition.**
