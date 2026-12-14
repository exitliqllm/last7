# Contributing

Thanks for helping. LAST7 stays small on purpose.

## Ground rules

- Python 3.10+, **standard library only** (zero runtime dependencies).
- No network access, no telemetry, no external AI calls.
- Never store prompts, source, tool output, credentials or full commands.
- Never fabricate metrics: absent data is `None`/`n/a`, never zero; no savings claim without a baseline.
- Hooks must fail open (exit 0) and stay fast.

## Setup

```bash
git clone https://github.com/vasabiiagent/last7.git && cd last7
python3 -m unittest discover -s tests -v
python3 -m last7 bench
```

## Pull requests

1. One focused change; add or update tests (`tests/`). Heuristic changes need a
   synthetic fixture in `last7/bench.py` for both the detection and a false-positive case.
2. All tests pass on your machine; CI covers Linux and macOS on Python 3.10 and 3.13. Windows support is deferred to a future release.
3. Update `CHANGELOG.md` and docs for user-visible changes.
4. Do not commit `.last7/`, `LAST7.md`, or local Claude settings.

## Reporting false positives

Waste heuristics will sometimes be wrong. Open a "False positive" issue with the
*counts and kinds* from `last7 report` (not file names or commands) and what the agent
was legitimately doing. Those reports directly improve the thresholds in `last7/waste.py`.

## Reporting measurements

Real before/after mission comparisons are the most valuable contribution. Follow
[docs/BENCHMARK.md](docs/BENCHMARK.md) and include the limitations you observed.
