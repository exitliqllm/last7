"""Pre-execution gateway (experimental, opt-in): optimize large output of a few strictly recognized read-only commands BEFORE the host persists it.

A PreToolUse hook rewrites one recognized, authorized Bash command to `<launcher> guard exec -- <original tokens>`. The host then runs that
wrapper inside its own sandbox and permission system. The wrapper re-validates the tokens, runs the original argv exactly once (no shell),
forwards signals, keeps the exit status, spills the exact stdout to the owner-only spill store and prints a reduced view. Anything else is
left unchanged: unsupported syntax, uncertain permissions, other rewriting hooks, kill switch, background or unsandboxed requests.
"""
import hashlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import reduce, store

KILL_ENV, KILL_FILE, ACTIVE_ENV = "LAST7_NO_GATEWAY", "gateway.off", "LAST7_GATEWAY_ACTIVE"
MAX_CAPTURE = 64 * 1024 * 1024   # beyond this the stream is passed through raw (nothing is dropped)
_CMD = re.compile(r"[A-Za-z0-9_./:@=+,^~ -]{1,400}")
_TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./:@=+,^~-]*")
_DOTDOT = re.compile(r"(^|/)\.\.(/|$)")
_GIT_OPTS = {"diff": {"--stat", "--name-only", "--name-status", "--cached", "--staged", "--shortstat", "--numstat", "--no-color", "--no-renames", "--patch", "-p", "--minimal"},
             "log": {"--stat", "--oneline", "--name-only", "--name-status", "--no-color", "--shortstat", "--numstat", "--patch", "-p"}}
_GIT_NUM = {"diff": re.compile(r"-U\d{1,3}|--unified=\d{1,3}"), "log": re.compile(r"-\d{1,4}|--max-count=\d{1,4}")}
_PYTEST_OPTS = {"-v", "-vv", "-q", "-x", "--no-header", "-s"}
_PYTEST_TB = re.compile(r"--tb=(?:short|long|line|no|auto|native)")


def parse(command):
    """argv list for a strictly recognized command, else None. No quoting, no shell syntax, single spaces only."""
    if not isinstance(command, str) or not _CMD.fullmatch(command):
        return None
    t = command.split(" ")
    if "" in t:
        return None
    if t[0] == "git" and len(t) > 1 and t[1] in _GIT_OPTS:
        sub, rest, paths = t[1], t[2:], False
        for tok in rest:
            if paths or (not tok.startswith("-")):
                if tok == "--" and not paths:
                    paths = True
                    continue
                if not _TOKEN.fullmatch(tok) or _DOTDOT.search(tok):
                    return None
            elif tok == "--":
                paths = True
            elif tok not in _GIT_OPTS[sub] and not _GIT_NUM[sub].fullmatch(tok):
                return None
        return t
    head = t[:3] if t[:3] == ["python3", "-m", "pytest"] else t[:1] if t[0] == "pytest" else None
    if head:
        for tok in t[len(head):]:
            if tok.startswith("-"):
                if tok not in _PYTEST_OPTS and not _PYTEST_TB.fullmatch(tok):
                    return None
            elif not _TOKEN.fullmatch(tok) or _DOTDOT.search(tok):
                return None
        return t
    return None


def runtime(root):
    """The dedicated read-only runtime named by .last7/runtime/gateway.json, verified against its manifest (every file hash, exact file set).
    None when no runtime is configured (installed or development package); raises when one is configured but fails verification."""
    try:
        cfg = json.loads((store.runtime_dir(root) / "gateway.json").read_text())
    except FileNotFoundError:
        return None
    path = Path(cfg["runtime"]).resolve()
    manifest = json.loads((path / "MANIFEST.json").read_text())
    pkg = path / "last7"
    if {p.name for p in pkg.iterdir() if p.name != "__pycache__"} != set(manifest["files"]):
        raise ValueError("runtime file set differs from its manifest")
    for name, h in manifest["files"].items():
        if hashlib.sha256((pkg / name).read_bytes()).hexdigest() != h:
            raise ValueError("runtime file differs from its manifest")
    return path


def launcher(root=None):
    rt = runtime(root) if root else None
    f = rt or Path(__file__).resolve().parent.parent
    pre = "" if not rt and "-packages" in str(f) else f"env PYTHONPATH={shlex.quote(str(f))} "
    return f"{pre}{shlex.quote(sys.executable)} -B -m last7 guard exec --"


def _bash_rules(data, key):
    perms = data.get("permissions") if isinstance(data, dict) else None
    rules = perms.get(key, []) if isinstance(perms, dict) else []
    return [r for r in rules if isinstance(r, str) and (r == "Bash" or r.startswith("Bash("))] if isinstance(rules, list) else None


def _match(rule, command, *, conservative):
    if rule == "Bash":
        return True
    p = rule[5:-1] if rule.endswith(")") else rule[5:]
    if p.endswith((":*", " *")):
        base = p[:-2]
        return command == base or command.startswith(base + " ")
    if "*" in p:
        return conservative and p.split(" ")[0] == command.split(" ")[0]
    return p == command


def _ancestor_cmdlines():
    """Command lines of this hook's ancestors (the host's own flags), or None when they cannot be read."""
    out, pid = [], os.getppid()
    for _ in range(6):
        if pid <= 1:
            break
        try:
            r = subprocess.run(["ps", "-ww", "-o", "ppid=,command=", "-p", str(pid)], capture_output=True, text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            return None
        parts = r.stdout.strip().split(None, 1)
        if r.returncode or len(parts) != 2 or not parts[0].isdigit():
            return None
        out.append(parts[1])
        pid = int(parts[0])
    return out


_CLI = {"allow": re.compile(r"(?:^|\s)--allowed-?[tT]ools(?:[= ](.*?))?(?=\s--[A-Za-z]|$)"), "deny": re.compile(r"(?:^|\s)--disallowed-?[tT]ools(?:[= ](.*?))?(?=\s--[A-Za-z]|$)"),
        "settings": re.compile(r"(?:^|\s)--settings[= ](\S+)"), "bypass": re.compile(r"--dangerously-skip-permissions|--permission-mode[= ](?:bypassPermissions|dontAsk)")}


def _split_rules(value):
    items, depth, cur = [], 0, ""
    for ch in value:
        depth += (ch == "(") - (ch == ")")
        if ch in ", " and depth == 0:
            if cur:
                items.append(cur)
            cur = ""
        else:
            cur += ch
    return [*items, *([cur] if cur else [])]


def _collect(root):
    """(allow, deny, ask) Bash rules the host will apply: the settings files AND the host's own command-line flags (--allowedTools, --disallowedTools,
    --settings FILE). None when anything that could carry a rule cannot be read or parsed."""
    allow, deny, ask = [], [], []

    def take(data):
        got = [_bash_rules(data, k) for k in ("allow", "deny", "ask")]
        if any(g is None for g in got):
            return False
        allow.extend(got[0]), deny.extend(got[1]), ask.extend(got[2])
        return True
    for f in (Path(os.path.expanduser("~")) / ".claude" / "settings.json", root / ".claude" / "settings.json", root / ".claude" / "settings.local.json"):
        try:
            data = json.loads(f.read_text())
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return None
        if not take(data):
            return None
    cmds = _ancestor_cmdlines()
    if cmds is None:
        return None
    for c in cmds:
        if _CLI["bypass"].search(c):
            return None
        for kind, bucket in (("allow", allow), ("deny", deny)):
            for m in _CLI[kind].finditer(c):
                rules = _split_rules((m.group(1) or "").strip())
                if not rules and kind == "deny":
                    return None
                bucket.extend(r for r in rules if r == "Bash" or r.startswith("Bash("))
        for m in _CLI["settings"].finditer(c):
            v = m.group(1).strip("'\"")
            try:
                if v.startswith("{") or not take(json.loads(Path(v).read_text())):
                    return None
            except (OSError, ValueError):
                return None
    return allow, deny, ask


def _authorized(rules, command):
    allow, deny, ask = rules
    return not any(_match(r, command, conservative=True) for r in (*deny, *ask)) and any(_match(r, command, conservative=False) for r in allow)


def _foreign_pre_hook(root):
    from .guard import OWNED_RE
    for f in (Path(os.path.expanduser("~")) / ".claude" / "settings.json", root / ".claude" / "settings.json", root / ".claude" / "settings.local.json"):
        try:
            data = json.loads(f.read_text())
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            return True
        groups = (data.get("hooks") or {}).get("PreToolUse", []) if isinstance(data, dict) else []
        if not isinstance(groups, list):
            return True
        for g in groups:
            if not isinstance(g, dict):
                return True
            if g.get("matcher", "*") not in ("", "*") and "Bash" not in str(g.get("matcher")):
                continue
            for h in g.get("hooks", []) or []:
                if not (isinstance(h, dict) and isinstance(h.get("command"), str) and OWNED_RE.fullmatch(h["command"])):
                    return True
    return False


def disabled(root):
    return bool(os.environ.get(KILL_ENV) or os.environ.get(ACTIVE_ENV) or (store.runtime_dir(root) / KILL_FILE).exists())


def _diag(root, code):
    """Append a reason code (never paths or content) to .last7/runtime/gateway.diag; bounded, owner-only, best effort."""
    try:
        f = store.runtime_dir(root) / "gateway.diag"
        if f.is_symlink() or (f.exists() and f.stat().st_size > 2048):
            return
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)   # absent on Windows; symlinks are rejected above
        with os.fdopen(fd, "a") as fh:
            fh.write("%d %s\n" % (time.time(), code))
    except Exception:  # noqa: BLE001
        pass


def rewrite(payload, root):
    """PreToolUse output dict with updatedInput, or None (leave the command unchanged). Grants no permission. Stand-down reasons are recorded as codes."""
    def stand(code):
        _diag(root, code)
        return None
    try:
        ti = payload.get("tool_input")
        if payload.get("tool_name") != "Bash" or not isinstance(ti, dict) or not isinstance(ti.get("command"), str):
            return None
        if disabled(root):
            return stand("disabled")
        if os.name == "nt":
            return stand("unsupported_platform")   # relies on process groups and `ps`: commands run unchanged
        if ti.get("run_in_background") or ti.get("dangerouslyDisableSandbox") or payload.get("permission_mode") in ("bypassPermissions", "dontAsk"):
            return stand("mode_or_background")
        if not parse(ti["command"]):
            return stand("not_recognized")
        if _foreign_pre_hook(root) or reduce._foreign_rewriter_possible(root):
            return stand("conflicting_hook")
        try:
            wrapped = f"{launcher(root)} {ti['command']}"
        except Exception:  # noqa: BLE001 - a configured runtime that fails verification
            return stand("runtime_invalid")
        rules = _collect(root)   # both the ORIGINAL and the REWRITTEN command must be visibly authorized and visibly not denied
        if rules is None:
            return stand("permissions_uncertain")
        if not _authorized(rules, ti["command"]) or not _authorized(rules, wrapped):
            return stand("not_authorized")
        _diag(root, "rewritten")
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {**ti, "command": wrapped}}}
    except Exception:  # noqa: BLE001 - fail open: the original command runs unchanged
        return stand("error")


def _pump(fd, out, buf, st):
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            return
        if st["over"]:
            out.write(chunk)
            out.flush()
            continue
        buf.append(chunk)
        st["n"] += len(chunk)
        if st["n"] > MAX_CAPTURE:
            st["over"] = True
            out.write(b"".join(buf))
            out.flush()
            buf.clear()


def _signal_group(proc, sig):
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, sig)
        else:   # Windows: no process groups to signal; end the original command itself
            proc.terminate()
    except OSError:
        pass


def run(tokens, out=None, err=None, cwd=None):
    """Execute the recognized original exactly once; return its exit status. Output is reduced only when that is safe."""
    out, err = out or sys.stdout.buffer, err or sys.stderr.buffer
    command = " ".join(tokens)
    argv = parse(command)
    if not argv:
        err.write(b"last7 exec: command not recognized; nothing was run\n")
        return 2
    root = store.project_root(cwd)
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd, env={**os.environ, ACTIVE_ENV: "1"},
                                start_new_session=True)   # own process group: a forwarded signal reaches the whole original command
    except OSError as exc:
        err.write(f"last7 exec: {argv[0]}: {exc.strerror}\n".encode())
        return 127 if isinstance(exc, FileNotFoundError) else 126
    stop = []

    def forward(sig, _frame):
        stop.append(sig)
        _signal_group(proc, sig)
    for sig in ("SIGINT", "SIGTERM", "SIGHUP"):   # Windows has no SIGHUP
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), forward)
    bufs, sts = ([], []), ({"n": 0, "over": False}, {"n": 0, "over": False})
    threads = [threading.Thread(target=_pump, args=(p.fileno(), o, b, s), daemon=True) for p, o, b, s in zip((proc.stdout, proc.stderr), (out, err), bufs, sts)]
    for t in threads:
        t.start()
    rc = proc.wait()
    if stop:   # cancelled: stragglers of the original command must not keep the pipes (and the host) waiting
        _signal_group(proc, getattr(signal, "SIGKILL", None))
    for t in threads:
        t.join()
    proc.stdout.close()
    proc.stderr.close()
    stdout, stderr = b"".join(bufs[0]), b"".join(bufs[1])
    code = 128 - rc if rc < 0 else rc
    view, why = (None, "overflow") if sts[0]["over"] else _view(root, stdout, rc, command)
    out.write(view if view is not None else stdout)
    err.write(stderr)
    if why and why.startswith("fail:"):   # a reduction that should have happened did not: say so, with a code only (no paths, no content)
        err.write(("[LAST7 gateway: delivered unmodified (%s)]\n" % why[5:]).encode())
    out.flush()
    err.flush()
    return code


def _view(root, raw, rc, command=None):
    """(reduced stdout bytes, None) or (None, reason). Reasons starting with 'fail:' are fail-open EVENTS (storage or integrity problems) that are
    reported; the others are ordinary declines (small, not reducible, kill switch)."""
    try:
        if (store.runtime_dir(root) / KILL_FILE).exists() or os.environ.get(KILL_ENV):
            return None, "killed"
        text = raw.decode("utf-8", "surrogateescape")
        if len(text) < reduce.MIN_CHARS or sum(c < " " and c not in "\n\r\t\x1b" for c in text[:2000]) > 20 or reduce._structured(text):
            return None, "not_eligible"
        ls = text.split("\n")
        probe = (lambda ref: reduce.reduce(text, ref, 0, command=command)) if rc == 0 else (lambda ref: reduce._structured_view(text, ls, ref) or None)
        if not probe(""):
            return None, "declined"
        path = reduce._spill(root, text, time.time())
        if path is None:
            return None, "fail:spill_unavailable"
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            return None, "fail:spill_not_a_plain_file"
        view = probe(str(path))
        if not view:
            return None, "declined"
        if path.read_bytes() != raw:
            return None, "fail:spill_mismatch"
        if rc:
            view = view.replace("reduced successful output", "reduced output of a command that exited %d" % rc, 1)
        head, sep, notice = view.rpartition("\n[LAST7 reduced")   # the recovery notice stays the last line
        line = "\n[LAST7 gateway: original %d bytes, sha256 %s]" % (len(raw), hashlib.sha256(raw).hexdigest())
        view = head + line + sep + notice if sep else view + line
        return (view + ("" if view.endswith("\n") else "\n")).encode("utf-8", "surrogateescape"), None
    except Exception as exc:  # noqa: BLE001 - storage or reducer failure: deliver the original
        return None, "fail:" + type(exc).__name__


def main(argv):
    toks = argv[1:] if argv[:1] == ["--"] else argv
    return run(toks, cwd=os.getcwd())
