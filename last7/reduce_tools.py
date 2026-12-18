"""Opt-in reduction of large Read and Grep results, schema recognition for Glob, and per-tool engagement accounting (experimental).

Every rule fails open: an unknown schema, a sensitive path or content, a ranged read, a structured or code file, a foreign PostToolUse hook or any
exception delivers the original result untouched. The full original is spilled with the Bash reducer's owner-only store and stamped with its size
and sha256, so a reduced view can always be recovered and verified.
"""
import hashlib
import json
import os
import re
import time
from collections import Counter
from pathlib import Path

from . import reduce as _bash, store

TOOLS = ("Read", "Grep", "Glob")
COVERED = ("Bash",) + TOOLS
MIN_CHARS = 100000            # economic floor (hypothesis, not a universal constant): LAST7_REDUCE_MIN_CHARS overrides it, never below FLOOR_MIN
FLOOR_MIN = 2000
SELECTIVE_BAND = 4            # floor <= size < floor*SELECTIVE_BAND is "selective": only a clearly smaller view (<= SELECTIVE_RATIO) is worth a possible recovery
SELECTIVE_RATIO = 0.4
# Economic estimate in units of one input token (hypotheses fitted to FC-04.3 evidence, not measured prices): a cache write ~1.6, a cache read 0.1, an output token 5.
W_WRITE, W_READ, W_OUT = 1.6, 0.1, 5.0
COPIES, TURNS = 2, 4          # the same result is cached by the parent and one worker; it is re-read on each later turn
P_RECOVER, RECOVER_OUT = 0.5, 4000   # chance the model must recover, and the extra reasoning output tokens one recovery has cost (1.3k-7k observed)
BREAKER_RECOVERIES, BREAKER_RATIO, BREAKER_COOLDOWN, BREAKER_WINDOW = 3, 1.0, 1800, 3600
_CRIT = re.compile(r"\b(?:ERROR|FATAL|CRITICAL|PANIC|Traceback|Exception|FAILED?)\b")
_SPILL = "/.last7/runtime/spill/"
# Largest host-visible output seen per tool in Claude Code 2.1.311 (Bash 30,000-char cap; Read 25,000-token cap, ~48 KB for log text; Grep 250 lines, ~15 KB).
# Observations, not guarantees: a floor above one means the policy cannot engage on that tool under stock limits.
HOST_VISIBLE_MAX = {"Bash": 30000, "Read": 48000, "Grep": 15134}
RUN_MIN, RUN_HEAD, RUN_TAIL = 40, 10, 3   # Grep: a run of >= RUN_MIN consecutive matches in one file keeps its first and last lines
MAX_RATIO = 0.7               # a view must be at most this share of the original, else it is not worth hiding anything
_READ_KEYS = {"type", "file"}
_FILE_KEYS = {"filePath", "content", "numLines", "startLine", "totalLines"}
_GREP_KEYS = {"mode", "numFiles", "filenames", "content", "numLines", "numMatches", "totalFiles", "totalLines", "appliedLimit", "appliedOffset"}
_GLOB_KEYS = {"filenames", "durationMs", "numFiles", "truncated"}
# Read reduction is limited to log-like text. Source code, configuration and data files are what the model asked to see in full.
_READ_EXT = {".log", ".out", ".txt", ".trace", ".jsonl", ".ndjson", ".csv", ".tsv"}
_SENSITIVE_PATH = re.compile(
    r"(?:^|[/\\._-])(?:env|secrets?|credentials?|passwords?|passwd|private|token|tokens|id_rsa|id_ed25519|netrc|npmrc|pypirc|keystore|"
    r"htpasswd|kubeconfig|pem|p12|pfx|key|keys)(?:$|[/\\._-])", re.I)
_SENSITIVE_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bghp_[A-Za-z0-9]{30,}|\bgithub_pat_\w{20,}|\bsk-[A-Za-z0-9_-]{20,}|"
    r"\bxox[abprs]-[A-Za-z0-9-]{10,}|\bAIza[0-9A-Za-z_-]{30,}|(?i:\b(?:password|passwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b\s*[:=]\s*\S{6,})")
_MATCH = re.compile(r"([^\n:]+):(\d+):")
_STAMP = re.compile(r"\[LAST7: original (\d+) bytes, sha256 ([0-9a-f]{64})\]")
_REF = re.compile(r"Full output: (.+?)\]\s*$")


def floor():
    try:
        v = int(os.environ.get("LAST7_REDUCE_MIN_CHARS", ""))
    except ValueError:
        return MIN_CHARS
    return max(FLOOR_MIN, v)


def decide(orig_len, view_len=None):
    """'preserve' | 'selective' | 'reduce'. Below the floor, or when the estimated saving does not cover the expected recovery cost, the original is delivered."""
    f = floor()
    if orig_len < f:
        return "preserve"
    mode = "selective" if orig_len < f * SELECTIVE_BAND else "reduce"
    if view_len is None:
        return mode
    saved = max(0, orig_len - view_len) / 4.0
    if saved * (COPIES * W_WRITE + TURNS * W_READ) <= P_RECOVER * RECOVER_OUT * W_OUT:
        return "preserve"
    return "preserve" if view_len > (SELECTIVE_RATIO if mode == "selective" else MAX_RATIO) * orig_len else mode


def _is_recovery(payload):
    """A Read or Grep aimed at a stored original: it is the model recovering, never something to shorten again."""
    tin = payload.get("tool_input")
    if not isinstance(tin, dict):
        return False
    return any(isinstance(tin.get(k), str) and _SPILL in "/" + tin[k].replace("\\", "/") for k in ("file_path", "path", "command"))


def _econ(root):
    return store.runtime_dir(root) / "econ.json"


def _econ_load(root, now):
    st = store.read_json(_econ(root), {})
    if not all(type(st.get(k)) in (int, float) for k in ("reduced", "recovered", "since", "open_until")) or now - st["since"] > BREAKER_WINDOW:
        st = {"reduced": 0, "recovered": 0, "since": now, "open_until": st.get("open_until", 0) if isinstance(st.get("open_until"), (int, float)) else 0}
    return st


def _econ_save(root, st):
    store._make(root)
    store.atomic_write(_econ(root), json.dumps(st))


def breaker_open(root, now):
    try:
        return now < _econ_load(root, now)["open_until"]
    except Exception:  # noqa: BLE001 - fail open (reduction stays allowed only by the other gates)
        return False


def unreachable(floor_chars=None):
    """Tools whose largest host-visible output is below the floor: the policy can never reduce them under stock host limits."""
    f = floor() if floor_chars is None else floor_chars
    return sorted(t for t, cap in HOST_VISIBLE_MAX.items() if cap < f)


def note(root, now, event):
    """Count a reduction or a recovery locally; repeated recovery suspends reduction for a cooldown (the breaker re-closes by itself).
    The read-modify-write is serialized with an owner-only advisory lock so parallel hooks do not lose counts; any failure fails open."""
    lock = None
    try:
        d = store._make(root)
        lp = d / "econ.lock"
        if lp.is_symlink():
            return
        lock = os.open(lp, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            if os.name == "nt":
                import msvcrt
                for _ in range(200):
                    try:
                        msvcrt.locking(lock, msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        time.sleep(0.01)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        st = _econ_load(root, now)
        st["reduced" if event == "reduced" else "recovered"] += 1
        if st["recovered"] >= BREAKER_RECOVERIES and st["recovered"] >= BREAKER_RATIO * st["reduced"]:
            st = {"reduced": 0, "recovered": 0, "since": now, "open_until": now + BREAKER_COOLDOWN}
        _econ_save(root, st)
    except Exception:  # noqa: BLE001
        pass
    finally:
        if lock is not None:
            os.close(lock)


def bash_allowed(payload, root, now):
    """Opt-in economic gate for the Bash reducer: preserve small output, recovery commands and anything while the breaker is open."""
    try:
        resp = payload.get("tool_response")
        if _is_recovery(payload):
            note(root, now, "recovered")
            return False
        return not breaker_open(root, now) and isinstance(resp, dict) and isinstance(resp.get("stdout"), str) and len(resp["stdout"]) >= floor()
    except Exception:  # noqa: BLE001
        return False


def _tool_matches(matcher, tool):
    return matcher in ("", "*") or tool in re.split(r"[|,\s]+", str(matcher))


def _foreign_rewriter_possible(root, tool):
    """True when any non-LAST7 PostToolUse hook could apply to `tool`: we cannot prove it will not rewrite the output."""
    from .guard import OWNED_RE
    home = Path(os.path.expanduser("~")) / ".claude"
    for f in (home / "settings.json", root / ".claude" / "settings.json", root / ".claude" / "settings.local.json"):
        try:
            data = json.loads(f.read_text())
        except OSError:
            continue
        except ValueError:
            return True
        groups = (data.get("hooks") or {}).get("PostToolUse", []) if isinstance(data, dict) else []
        if not isinstance(groups, list):
            return True
        for g in groups:
            if not isinstance(g, dict):
                return True
            if not _tool_matches(g.get("matcher", "*"), tool):
                continue
            for h in g.get("hooks", []) or []:
                if not (isinstance(h, dict) and isinstance(h.get("command"), str) and OWNED_RE.fullmatch(h["command"])):
                    return True
    return False


def _tail(path, root):
    """The part of a path the project owns: relative to the root when inside it, else its last three components (a system prefix such as
    /private or /Users/<name> is not evidence about the file)."""
    try:
        return str(Path(path).relative_to(root))
    except ValueError:
        return "/".join(Path(path).parts[-3:])


def _sensitive(path, text):
    return bool(_SENSITIVE_PATH.search(path or "")) or bool(_SENSITIVE_TEXT.search(text))


def _binary_like(text):
    return "\x00" in text[:4096] or sum(c < " " and c not in "\n\r\t\x1b" for c in text[:2000]) > 20


def _finish(root, now, text, view_fn):
    """Spill the original, build the view that points at it, stamp it. Returns the view or None."""
    path = _bash._spill(root, text, now)
    if not path:
        return None
    view = view_fn(str(path))
    return _bash.stamp(view, text) if view else None


def _read(payload, root, now):
    resp, tin = payload.get("tool_response"), payload.get("tool_input")
    if not isinstance(resp, dict) or not set(resp) <= _READ_KEYS or resp.get("type") != "text":
        return None, "schema"
    f = resp.get("file")
    if not isinstance(f, dict) or not set(f) <= _FILE_KEYS or not isinstance(f.get("content"), str) or not isinstance(f.get("filePath"), str):
        return None, "schema"
    text, fp = f["content"], f["filePath"]
    if len(text) < floor():
        return None, "small"
    if not isinstance(tin, dict) or tin.get("offset") is not None or tin.get("limit") is not None:
        return None, "ranged"
    if os.path.splitext(fp)[1].lower() not in _READ_EXT:
        return None, "type"
    start, n, total = f.get("startLine"), f.get("numLines"), f.get("totalLines")
    if start != 1 or n != total or type(n) is not int:
        return None, "partial"   # a truncated read must not be shortened again
    if _sensitive(_tail(fp, root), text):
        return None, "sensitive"
    if _is_recovery(payload):
        return None, "recovery"
    if _binary_like(text) or _bash._structured(text) or "[LAST7 reduced" in text:
        return None, "content"
    numbered = "\n".join("L%d| %s" % (i + 1, l) for i, l in enumerate(text.split("\n")))   # kept lines carry their original line number, labelled so the host's own view numbering cannot be mistaken for it

    def build(ref):
        v = _bash.reduce(numbered, ref, 0, structured=False)
        return v and "[LAST7: 'L<n>|' is real line n (the host's leading numbers count this view). Recover line n: Read %s offset=n limit=1 (recovery line n = source line n); batch ranges in one step]\n" % ref + v
    view = _finish(root, now, text, build)
    if not view or decide(len(text), len(view)) == "preserve":
        return None, "economic"
    return {"type": "text", "file": {**f, "content": view}}, view


def _fold_runs(text, token):
    ls = text.split("\n")
    parsed = [_MATCH.match(l) for l in ls]
    if sum(1 for m in parsed if m) < 0.9 * sum(1 for l in ls if l.strip()):
        return None
    out, i, folded = [], 0, 0
    while i < len(ls):
        m = parsed[i]
        j = i
        while m and j < len(ls) and parsed[j] and parsed[j][1] == m[1]:
            j += 1
        if m and j - i >= RUN_MIN:
            keep = set(range(i, i + RUN_HEAD)) | set(range(j - RUN_TAIL, j)) | {k for k in range(i, j) if _CRIT.search(ls[k])}   # error-like matches are never folded
            k = i
            while k < j:
                if k in keep:
                    out.append(ls[k])
                    k += 1
                    continue
                a = k
                while k < j and k not in keep:
                    k += 1
                out.append("[... %d more matches in %s omitted (file lines %s-%s; recover: Read %s offset=%d limit=%d) ...]"
                           % (k - a, m[1], parsed[a][2], parsed[k - 1][2], token, a + 1, k - a))   # offset/limit address the full-output file, whose line n is result line n
                folded += k - a
            i = j
        else:
            out.append(ls[i])
            i += 1
    if not folded:
        return None
    return out


def _grep(payload, root, now):
    resp = payload.get("tool_response")
    if not isinstance(resp, dict) or not set(resp) <= _GREP_KEYS or resp.get("mode") != "content" or not isinstance(resp.get("content"), str):
        return None, "schema"   # files_with_matches and count outputs are path lists: the paths are the payload
    text = resp["content"]
    if len(text) < floor():
        return None, "small"
    if resp.get("appliedLimit") is not None or resp.get("appliedOffset") not in (None, 0):
        return None, "host-limited"   # the host already truncated this result: it is not a complete original to hide
    if _is_recovery(payload):
        return None, "recovery"
    if _sensitive("", text):
        return None, "sensitive"
    if _binary_like(text) or "[LAST7 reduced" in text:
        return None, "content"
    token = "@REF%s@" % os.urandom(8).hex()   # per-call placeholder: matched lines are never rewritten, even if they contain a fixed marker
    out = _fold_runs(text, token)
    if not out:
        return None, "shape"

    def build(ref):
        return "\n".join(out).replace(token, ref) + "\n[LAST7 reduced successful output: %d of %d lines shown. Full output: %s]" % (len(out), text.count("\n") + 1, ref)
    view = _finish(root, now, text, build)
    if not view or decide(len(text), len(view)) == "preserve":
        return None, "economic"
    return {**resp, "content": view}, view


def _glob(payload, root, now):
    resp = payload.get("tool_response")
    if not isinstance(resp, dict) or not set(resp) <= _GLOB_KEYS or not isinstance(resp.get("filenames"), list):
        return None, "schema"
    return None, "paths"   # recognized and counted, never reduced: the paths are the payload and the host already caps the list


_HANDLERS = {"Read": _read, "Grep": _grep, "Glob": _glob}


def post(payload, root, now=None):
    """(hook output dict or None, stats). Stats: {'osz','rsz','rv'} when reduced, else {'skip': reason}; None when the tool is not covered."""
    tool = payload.get("tool_name")
    if tool not in _HANDLERS:
        return None, None
    try:
        if os.environ.get(_bash.KILL_ENV) or store.runtime_dir(root, _bash.KILL_FILE).exists():
            return None, {"skip": "off"}
        if _foreign_rewriter_possible(root, tool):
            return None, {"skip": "foreign"}
        if tool != "Glob" and _is_recovery(payload):
            note(root, now if now is not None else time.time(), "recovered")
        if breaker_open(root, time.time() if now is None else now):
            return None, {"skip": "breaker"}
        new, view = _HANDLERS[tool](payload, root, time.time() if now is None else now)
        if new is None:
            return None, {"skip": view}
        note(root, time.time() if now is None else now, "reduced")
        orig = payload["tool_response"]
        text = orig["file"]["content"] if tool == "Read" else orig["content"]
        return ({"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": new}},
                stats(text, view))
    except Exception:  # noqa: BLE001 - fail open
        return None, {"skip": "error"}


def stats(orig_text, view):
    """Sizes and recovery verification of a reduced view: the stamped sha256 must match the original and the file it points at."""
    raw = orig_text.encode("utf-8", "surrogateescape")
    out = {"osz": len(raw), "rsz": len(view.encode("utf-8", "surrogateescape")), "rv": False}
    try:
        s, ref = _STAMP.search(view), _REF.search(view.rstrip().rsplit("\n", 1)[-1])
        sha = hashlib.sha256(raw).hexdigest()
        out["rv"] = bool(s and ref and s[2] == sha and int(s[1]) == len(raw) and hashlib.sha256(Path(ref[1]).read_bytes()).hexdigest() == sha)
    except (OSError, ValueError):
        pass
    return out


def coverage(events):
    """{tool: {'parent'|'subagent': {calls, engaged, orig_bytes, reduced_bytes, verified, skipped:{reason: n}}}} from recorded events."""
    res = {}
    for e in events:
        if e.get("ev") != "tool" or e.get("tool") not in COVERED:
            continue
        b = res.setdefault(e["tool"], {}).setdefault("subagent" if e.get("scope") else "parent",
                                                     {"calls": 0, "engaged": 0, "orig_bytes": 0, "reduced_bytes": 0, "verified": 0, "skipped": Counter()})
        b["calls"] += 1
        if e.get("opt") == "reducer":
            b["engaged"] += 1
            b["orig_bytes"] += e.get("osz") if type(e.get("osz")) is int else 0
            b["reduced_bytes"] += e.get("rsz") if type(e.get("rsz")) is int else 0
            b["verified"] += 1 if e.get("rv") is True else 0
        elif isinstance(e.get("skip"), str):
            b["skipped"][e["skip"]] += 1
    for t in res.values():
        for b in t.values():
            b["skipped"] = dict(b["skipped"])
    return res
