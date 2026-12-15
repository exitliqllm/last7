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
MIN_CHARS = 12000             # a deliberate Read or Grep below this is cheaper to deliver than to recover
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
    if len(text) < MIN_CHARS:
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
    if _binary_like(text) or _bash._structured(text) or "[LAST7 reduced" in text:
        return None, "content"
    numbered = "\n".join("L%d| %s" % (i + 1, l) for i, l in enumerate(text.split("\n")))   # kept lines carry their original line number, labelled so the host's own view numbering cannot be mistaken for it

    def build(ref):
        v = _bash.reduce(numbered, ref, 0, structured=False)
        return v and "[LAST7: the file's real line numbers are the 'L<n>|' labels and 'original lines a-b' notes; the host's leading numbers only count lines of this view]\n" + v
    view = _finish(root, now, text, build)
    if not view or len(view) > MAX_RATIO * len(text):
        return None, "ratio"
    return {"type": "text", "file": {**f, "content": view}}, view


def _fold_runs(text):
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
            out += ls[i:i + RUN_HEAD]
            hid = j - i - RUN_HEAD - RUN_TAIL
            out.append("[... %d more matches in %s omitted (file lines %s-%s; lines %d-%d of the full output) ...]"
                       % (hid, m[1], parsed[i + RUN_HEAD][2], parsed[j - RUN_TAIL - 1][2], i + RUN_HEAD + 1, j - RUN_TAIL))
            out += ls[j - RUN_TAIL:j]
            folded += hid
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
    if len(text) < MIN_CHARS:
        return None, "small"
    if _sensitive("", text):
        return None, "sensitive"
    if _binary_like(text) or "[LAST7 reduced" in text:
        return None, "content"
    out = _fold_runs(text)
    if not out:
        return None, "shape"

    def build(ref):
        return "\n".join(out) + "\n[LAST7 reduced successful output: %d of %d lines shown. Full output: %s]" % (len(out), text.count("\n") + 1, ref)
    view = _finish(root, now, text, build)
    if not view or len(view) > MAX_RATIO * len(text):
        return None, "ratio"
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
        new, view = _HANDLERS[tool](payload, root, time.time() if now is None else now)
        if new is None:
            return None, {"skip": view}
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
