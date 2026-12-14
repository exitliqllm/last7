"""`last7 try`: read-only preview of the reducer on a real `git diff` of this repository.

Nothing is installed or written into the project. The original is saved by the Gateway's own routine into a
temporary directory, checked byte for byte, and deleted with it.
"""
import argparse
import os
import platform
import subprocess
import tempfile
from pathlib import Path

from . import __version__, gateway, reduce

RANGES = (1, 3, 10, 30)  # HEAD~N..HEAD, smallest first
ARENA = "https://github.com/vasabiiagent/last7/discussions/10"


def _git(root: Path, *args: str):
    """stdout bytes, or None. No external diff or textconv programs, and no transport (a partial clone cannot fetch)."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}
    try:
        p = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
                           capture_output=True, timeout=30, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def summary(n: int, before: int, after: int) -> str:
    """Shareable text. Built only from counts and versions: never content, names, paths or hashes."""
    return ("LAST7 quick check (`last7 try`, preview only, not a benchmark)\n"
            f"- LAST7 {__version__}, {platform.system()}\n"
            f"- input: git diff HEAD~{n} HEAD\n"
            f"- characters: {before:,} -> {after:,} ({(before - after) / before:.1%} fewer)\n"
            "- original recovered byte-identical: yes\n"
            "- token savings: not measured")


def run(argv: list) -> int:
    p = argparse.ArgumentParser(prog="last7 try", description="Preview the reducer on a real git diff (read-only).")
    p.add_argument("--path", default=".", help="repository directory (default: current)")
    p.add_argument("--share", action="store_true", help="also print a privacy-safe summary you may post yourself")
    a = p.parse_args(argv)
    root = Path(a.path).expanduser()
    if not root.is_dir() or _git(root, "rev-parse", "--verify", "-q", "HEAD") is None:
        print("last7 try: needs a Git repository with at least one commit (and git installed).")
        return 2
    largest, failed = 0, None
    for n in RANGES:
        if _git(root, "rev-parse", "--verify", "-q", f"HEAD~{n}^{{commit}}") is None:
            break
        args = ["diff", "--no-ext-diff", "--no-textconv", "--no-color", "--submodule=short", f"HEAD~{n}", "HEAD"]
        raw = _git(root, *args)
        if raw is None:
            continue
        before = len(raw.decode("utf-8", "surrogateescape"))
        largest = max(largest, before)
        with tempfile.TemporaryDirectory() as tmp:  # _view returns a view only after the saved original matches
            view, why = gateway._view(Path(tmp).resolve(), raw, 0, command=f"git diff HEAD~{n} HEAD")
        if view is None:
            if why == "killed":
                print(f"last7 try: reduction is switched off ({reduce.KILL_ENV} is set).")
                return 0
            failed = why if why.startswith("fail:") else failed
            continue
        after = len(view.decode("utf-8", "surrogateescape"))
        if after >= before:
            continue
        print(f"git diff HEAD~{n} HEAD (committed changes only)\n"
              f"  before: {before:,} characters\n"
              f"  after:  {after:,} characters ({(before - after) / before:.1%} fewer)\n"
              "  recovery: verified; a temporary copy of the original matched byte for byte, then was deleted\n"
              "This is character reduction, not measured token, cost or quota savings.\n"
              "Nothing was installed or changed. To use it with Claude Code, see `last7 doctor`.")
        if a.share:
            print(f"\n--- optional: review, then paste into {ARENA} ---\n{summary(n, before, after)}")
        else:
            print("Shareable summary (nothing is sent): last7 try --share")
        return 0
    if failed:
        print(f"last7 try: could not verify recovery ({failed[5:]}), so no result is shown.")
        return 1
    print(f"last7 try: no eligible diff in recent commits (largest checked: {largest:,} characters).\n"
          f"LAST7 leaves output under {reduce.MIN_CHARS:,} characters, or not worth reducing, unchanged. That is expected.\n"
          "Try a repository with larger commits (--path DIR), or `last7 demo` for a synthetic example.")
    return 0
