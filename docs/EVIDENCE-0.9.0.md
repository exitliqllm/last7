# v0.9.0 economic evidence (experimental reduce-tools policies)

Everything below was measured on one setup: Claude Code 2.1.311, macOS, Sonnet 5.5 with Ultracode (parent `xhigh`, one dynamic worker at `max`), Read/Grep/Workflow tools only, synthetic log and source fixtures.
Costs are the host-reported estimated cost per run. Every listed run was valid and its answer was correct. Sample sizes are 1 to 3 per arm: **none of this is statistically significant and none of it is a universal result.**
Arms: **A** native (LAST7 off), **B** Classic policy (`--reduce-tools-classic`), **C1** Adaptive policy with the experimental floor `LAST7_REDUCE_MIN_CHARS=20000`, **C0** Adaptive with its default floor. Raw per-run numbers: `benchmarks/evidence/fc045/results.csv` (no transcripts, paths or session identifiers are published).

## Results by workload
| Workload | A | Classic (B) | Adaptive, 20,000 floor (C1) | Reading |
| --- | --- | --- | --- | --- |
| W1: small, 12 KB log + grep (n=1 each) | $0.109 | $0.100 | $0.080 | **Negative for Classic:** 2 extra worker turns, 60% more time. Adaptive passed everything through and behaved like native. |
| W2: one 37 KB log read + grep (n=3 each, order-balanced) | mean $0.189, median $0.170 | mean $0.090, median $0.089 | mean $0.171, median $0.177 | **Positive for Classic:** cheaper in all three blocks (45 to 62%). **Inconclusive for Adaptive:** no consistent difference; 2 of 3 runs had 11k to 19k output tokens. |
| W3: three sequential 28 KB logs + grep (n=1 each) | $0.230 | $0.198 | $0.202 | **Negative:** both reducers tripled output tokens and time (about 32 s to 105 s) for a cost difference smaller than the cache-position effect. |
| W2 default Adaptive floor (C0, n=1) | $0.135 | | | The default floor never engaged: it passed everything through. A single observation, not a baseline. |
| Earlier Bash-tool ABBA (FC-04.2.2, n=2 each) | mean $0.234 | mean $0.241 | | Inconclusive: reduced tool output by 84% and total tokens by 13%, but cost +3% and time about 2x. |

## What explains the numbers
- Reduction removes cache-write tokens (about 17k to 22k per run on W2), which costs less than the extra output tokens it can induce when the model re-reasons about a reduced view. Output tokens cost several times more than cache writes.
- A cold first position inflated native cost by about 29k cache-write tokens (about $0.06) on one run, so single comparisons are confounded. Output varied 2x to 4x within an arm.
- No run needed to read a recovery file (0 recovery calls), so recovery recipes and the circuit breaker were only unit-tested. Every reduction's SHA-256 stamp verified.

## Host limits that decide where reduction can work (Claude Code 2.1.311, observed)
Bash output is capped at 30,000 characters; a whole-file Read at 25,000 tokens (about 48 KB for this log text); Grep returns 250 lines (about 15 KB). The Adaptive default floor (100,000 characters) is above all three, so it cannot engage under stock limits. `guard install --reduce-tools-adaptive` prints this warning.

## Not claimed
Universal savings, savings on code or JSON, Fable or other-model results, other Claude Code versions, subscription quota reductions (the five-hour window moved during testing and cannot be attributed to a policy), or any Codex result.
