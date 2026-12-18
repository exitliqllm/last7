import sys

_HOOK_FLAGS = {"--inject-context", "--observe-only", "--optimize", "--reduce", "--reduce-tools-classic", "--reduce-tools-adaptive", "--gateway"}


def _hook_fast(argv):
    """`guard hook [flags]` is the hot path: skip the CLI's import tree. Anything unusual falls back to the full CLI."""
    from . import guard
    if sys.platform == "win32":   # the host speaks UTF-8; the default console code page would corrupt non-ASCII output and recovery paths
        try:
            sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        except AttributeError:   # not a text stream (embedded use)
            pass
    flags = set(argv[2:])
    try:
        raw = sys.stdin.read(guard.MAX_STDIN)
    except (OSError, ValueError, UnicodeError):
        raw = ""
    out = guard.handle_hook(raw, inject="--inject-context" in flags, observe_only="--observe-only" in flags,
                            verify_reads="--optimize" in flags and "--observe-only" not in flags,
                            reduce="--reduce" in flags and "--observe-only" not in flags,
                            gateway="--gateway" in flags and "--observe-only" not in flags,
                            reduce_tools=(None if "--observe-only" in flags else "classic" if "--reduce-tools-classic" in flags else "adaptive" if "--reduce-tools-adaptive" in flags else None))
    if out:
        print(out)
    return 0


if sys.argv[1:3] == ["guard", "exec"]:
    from . import gateway
    sys.exit(gateway.main(sys.argv[3:]))
if sys.argv[1:3] == ["guard", "hook"] and set(sys.argv[3:]) <= _HOOK_FLAGS:
    sys.exit(_hook_fast(sys.argv[1:]))

from .cli import main

sys.exit(main())
