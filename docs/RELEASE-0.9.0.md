# LAST7 v0.9.0: two opt-in Read/Grep reduction policies

**Status: Experimental Early Access. Default behavior is identical to v0.8.6.** Nothing changes unless you install a policy flag. A parity test pins default hook settings, the hook command grammar and recorded event keys to the v0.8.6 release.

## New, opt-in, experimental
- `last7 guard install --reduce --reduce-tools-classic`: shrinks large log-like Read results and long same-file Grep match runs. Frozen reference behavior (floor 12,000 characters). The module is byte-identical to the benchmarked build.
- `last7 guard install --reduce --reduce-tools-adaptive`: the same reducer behind an economic gate: a size floor (default 100,000 characters, override with `LAST7_REDUCE_MIN_CHARS`, minimum 2,000), a saving-versus-recovery estimate, preserved error-like Grep matches, exact recovery recipes, and a local circuit breaker that suspends reduction after repeated recovery. Install warns when the floor is above what Claude Code lets a tool return.
- Choose one policy, not both. Both install a `SubagentStop` hook for parent and worker attribution; without a policy flag no new hook is installed.
- The full original stays in an owner-only, size-capped, expiring spill file with a stamped SHA-256. Code, config, ranged, sensitive, partial, host-truncated or unknown-schema output is never reduced; any error delivers the original.

## Verified, and what is not
- Verified live on Claude Code 2.1.311, macOS, Sonnet 5.5 with Ultracode and one dynamic worker: both policies reduce Read and Grep output, attribute parent and worker events, and every reduction verified. Economic results are workload-specific and mixed: see [EVIDENCE-0.9.0.md](EVIDENCE-0.9.0.md).
- Not verified: other models (including Fable), other Claude Code versions, Windows, Codex, code or JSON workloads, recovery by file read in a live session.
- Not claimed: universal savings or subscription-quota reductions.

## Security notes
State files are owner-only and refuse symlinks; breaker updates are serialized with an advisory lock and fail open; a path that merely looks like a recovery file can only make output pass through unreduced.
