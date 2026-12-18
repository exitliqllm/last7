"""Hook acceptance on Windows, run with the installed Python: usage  ci_hook_check.py BIN_DIR GIT_BASH_EXE WORK_DIR
The hook command LAST7 registers is executed as Claude Code would: under Git Bash and under cmd.exe, in a project path with spaces and non-ASCII."""
import json, os, subprocess, sys
from pathlib import Path

bin_dir, git_bash, work = sys.argv[1], sys.argv[2], Path(sys.argv[3])
from last7 import store

proj = work / ("project with spaces \u00fc\u00f1\u00ef")
proj.mkdir(parents=True)
env = {**os.environ, "PATH": bin_dir + os.pathsep + os.environ["PATH"]}   # no PYTHONUTF8: the hook itself must cope with the default code page
last7 = str(Path(bin_dir) / "last7.exe")   # Windows resolves a bare program name with the parent's PATH, not env=


def run(*argv, cwd=proj, **kw):
    return subprocess.run(list(argv), cwd=cwd, env=env, capture_output=True, **kw)


git = lambda *a: run("git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.autocrlf=false", *a, check=True)
git("init", "-q")
for n in range(3):
    for i in range(6):
        (proj / f"f{i}.txt").write_bytes("".join(f"line {k} \u00e9 {k + n * 1000}\r\n" for k in range(300)).encode("utf-8"))   # CRLF and non-ASCII content
    git("add", "-A")
    git("commit", "-qm", f"change {n}")
assert run(last7, "guard", "install", "--claude", "--reduce", "--yes").returncode == 0
hooks = json.loads((proj / ".claude" / "settings.local.json").read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
command = next(h["command"] for g in hooks for h in g["hooks"] if "--reduce" in h["command"])
print("registered hook command:", command)
shells = {"git-bash": lambda c: [git_bash, "-c", c], "cmd": lambda c: ["cmd", "/c", c]}


def hook(shell, cmd):
    out = run(git_bash, "-c", cmd).stdout.decode("utf-8")
    payload = {"session_id": "ci", "hook_event_name": "PostToolUse", "cwd": str(proj), "tool_name": "Bash",
               "tool_input": {"command": cmd}, "tool_response": {"stdout": out}}
    got = run(*shells[shell](command), input=json.dumps(payload).encode("utf-8"))
    assert got.returncode == 0, got.stderr
    return out, got.stdout.decode("utf-8")


for shell in shells:
    for cmd in ("git log -p; echo END", 'bash -c "git log -p; echo END"', "git log -p | cat"):
        out, got = hook(shell, cmd)
        assert len(out) > 8000 and "updatedToolOutput" not in got, (shell, cmd, len(out), got[:200])
    out, got = hook(shell, "git log -p")
    view = json.loads(got)["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
    kept = Path(view.rsplit("Full output: ", 1)[1].rstrip("]"))
    assert len(view) < len(out) // 2, (len(view), len(out))
    assert kept.read_bytes() == out.encode("utf-8"), "retained original differs from the delivered output"
    assert b"\r\n" in kept.read_bytes(), "CRLF lost"
    assert store.owner_only(kept) and store.owner_only(kept.parent), "retained output is not owner-only"
    print(f"{shell}: hook runs; compound, wrapper, pipe, native; {len(out)} -> {len(view)}; recovery exact incl. CRLF and UTF-8; owner-only")
run("icacls", str(kept), "/grant", "*S-1-1-0:R", check=True)   # Everyone may now read it: the check must notice
assert not store.owner_only(kept), "a world-readable retained file was accepted"
out, got = hook("git-bash", "git log -p")
view = json.loads(got)["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
assert store.owner_only(Path(view.rsplit("Full output: ", 1)[1].rstrip("]"))), "a world-readable file was reused"
assert run(last7, "guard", "uninstall").returncode == 0
print("world-readable retained file detected and replaced; guard uninstall ok")
