# Early Adopter evidence program (opt-in, local-first)

Goal: find out whether real work contains waste LAST7 can remove. In every measured session so far LAST7 had nothing to act on, so real data is the missing piece. Reports showing no benefit are as useful as ones showing a benefit.

## What happens to your data

- Everything stays on your machine. LAST7 has no telemetry and never uploads anything.
- The only existing capability used is `last7 guard status --json`, which prints counts only (advisories, denials, overrides, repeated operations and failures, oversized outputs, advisory bytes, hook milliseconds). It contains no code, prompts, commands, file paths or secrets.
- You review the output yourself. Share it only if you choose to, by pasting it into a GitHub issue. If you do not share, nothing leaves your machine.

## How to take part

1. Install v0.10.0 and run `last7 guard install --claude --optimize`. Intervention is off; add `last7 guard intervene --on` only if you want to test the circuit breaker.
2. Work normally for at least a few real sessions. Do not set up loops or artificial failures.
3. Run `last7 guard status --json`. Read it and remove anything you do not want to share.
4. Optionally add: agent and model, rough session cost from your provider, and whether the task succeeded. Never include code, prompts, paths or secrets.
5. Remove everything any time with `last7 guard uninstall`.

## How the data will be used

- Only counts are pooled, and only reports you chose to post. A controlled live comparison will be proposed only if real sessions show repeated failures, redundant reads or oversized outputs often enough to matter (suggested threshold: waste present in a meaningful share of at least 20 long sessions).
- No savings will be claimed from replayed or denied calls. Quota and cost claims need paired, independently accepted, same-task measurements.

## Independent validation (consenting users, weekly quota)
Weekly quota savings are **unmeasured**. To help measure them without sharing anything sensitive: follow `benchmarks/evidence/mission-14-3-5/weekly-protocol.md` (your own account only, idle account, equal workloads, seeded randomized arm order, no account pooling), run `last7 quota outcome success|failure` after each task, then review `last7 quota evidence --export FILE` (counts, percentages, hashed ids and times only) and send it yourself if you choose. Nothing is uploaded automatically. Session records flagged `eligible_for_controlled_comparison: false` (window reset, several models, overlapping sessions, no recorded outcome) are excluded.
