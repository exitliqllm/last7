# The AI Efficiency Arena: protocol and scoreboard

> **Don't trust our benchmarks. Beat them.**
> Official thread: [Discussion #10](https://github.com/vasabiiagent/last7/discussions/10) · Challenge: [Discussion #9](https://github.com/vasabiiagent/last7/discussions/9)

Same task, different engines: Native Claude, RTK, Context Mode, LAST7, any other tool. Publish wins and losses. No account, payment, star or external website is required, and every LAST7 capability stays free.

## Protocol

1. **Pick one workload** and use it for every arm. Never rank different workloads together.
2. **Arms:** Native (no tool), Native Optimized (your best manual settings, described), and each tool you test, with versions. LAST7: `curl -fsSL https://raw.githubusercontent.com/vasabiiagent/last7/v0.8.6/scripts/install.sh | sh`, then `last7 doctor` ([README](../README.md)). A Gateway only engages when `last7 doctor` says so; report what was engaged.
3. **Repeat in pairs**, alternating order, same model and effort, fresh session per trial. One pair is an anecdote; say how many you ran.
4. **Record** per trial: tool and version; model and effort; OS; workload; task correctness (and how checked); provider tokens (input, output, cache read, cache write); cost, labeled **actual** or **estimated**; completion time; tool calls and repeated operations; recovery reads and output integrity; five-hour and weekly consumption **only when genuinely measurable**.
5. **Disclose** cache conditions, shared-account quota activity, and any other confounder.
6. **Reference harness:** the maintainer methodology is in [BENCHMARK.md](BENCHMARK.md), [ECONOMICS.md](ECONOMICS.md) and [ARENA.md](ARENA.md) (a different, maintainer-run Bottle bug-fix arena).

Rules: character reduction is never token savings. Never fill in a missing measurement; write `not measured`. Quota is measurable only with no other account activity, no window reset, and a change larger than the reading resolution. Paid benchmarks are optional; free local, measured-only results are welcome if labeled. Remove private code, credentials, personal information and sensitive session content before sharing. Cross-posting with #LAST7Challenge is voluntary.

## Submission template

Reply in [Discussion #10](https://github.com/vasabiiagent/last7/discussions/10) with the template pinned in its body (copy it from there).

## Result status

| Status | Meaning |
|---|---|
| Submitted | Posted with the template; not yet checked |
| Reproducible | Commands/workload published and someone can rerun them |
| Independently replicated | A second, unaffiliated person reproduced it on their own setup |

Maintainer results are listed separately and never counted as independent.

## Maintainer benchmarks (not community results)

| Workload | Arms | Result | Status | Limits |
|---|---|---|---|---|
| Git review of a 35-54 KB `git diff`, 51 Claude Code sessions, pre-APEX | Native vs LAST7 | -34.6% provider tokens, -25.6% est. cost, -32.9% time, -58.2% tool calls | Maintainer | One workload family. Weekly savings unmeasured. APEX incremental value unproven. Details: [ECONOMICS.md](ECONOMICS.md) |

## Community scoreboard

**Independent submissions: 0.** Rows appear only when a real submission is posted. Each workload gets its own table; workloads are never merged.

| Workload | Arm | Version | Model / effort | OS | Correct | Provider tokens | Cost (actual / est.) | Time | Tool calls | Status | Link |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none yet | Native Claude | | | | | | | | | | |
| none yet | Native Optimized | | | | | | | | | | |
| none yet | RTK | | | | | | | | | | |
| none yet | Context Mode | | | | | | | | | | |
| none yet | LAST7 | | | | | | | | | | |
| none yet | Other | | | | | | | | | | |

Failures, losses and limitations are listed here too.

## Scope of claims

Claude Code compatibility is verified only in the documented environment. Codex is experimental. Cursor and Antigravity are planned. No universal superiority claim is made.
