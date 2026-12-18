"""Reversible reduction of large successful Bash output (experimental, opt-in).

A bounded preview, never lossless compression: the caller must keep the full text recoverable.
"""
import os
import re
from collections import Counter

from . import apex

HEAD, TAIL = 900, 700
_DIAG = re.compile(
    r"error|fail|fatal|panic|traceback|exception|assert|warn|denied|forbidden|refused|timed? ?out|"
    r"deprecat|vulnerab|secret|token|passed|skipped|\bexit\b|\d+ (?:tests?|errors?|files?)|^\s*(?:E|F)\s", re.I)


_KV = re.compile(r"[A-Za-z_][\w.-]*=\S*")
_TESTLINE = re.compile(r"(?:\.\.\. |::\S+ )(\w+)\s*(?:\[\s*\d+%\])?\s*$")   # unittest `name ... ok` and pytest -v `path::test PASSED [ 3%]`
_FOLD_NOTE = "[folded %d '%s' %s with no exceptional content; line numbers are original]"


def _row(line):
    """(lead tokens, [(key, value)]) for a clean 'lead... k=v k=v ...' record line, else None."""
    t = re.sub(r"=\s+(?=\S)", "=", line).split()
    i = next((j for j, x in enumerate(t) if _KV.fullmatch(x)), None)
    if i is None or len(t) - i < 3 or not all(_KV.fullmatch(x) for x in t[i:]):
        return None
    return t[:i], [tuple(x.split("=", 1)) for x in t[i:]]


def _outliers(recs, top, ncol):
    """Dominant-class rows holding an extreme numeric value (beyond 3 interquartile ranges of the column): kept so a hidden
    anomaly needs no recovery call. Skipped for a column where more than 2% of rows qualify (a heavy-tailed column, not anomalies)."""
    rows = [(i, r) for i, r in recs.items() if r[0][0] == top]
    found = set()
    for c in range(ncol):
        try:
            xs = sorted((float(r[1][c][1]), i) for i, r in rows)
        except ValueError:
            continue
        v = [x for x, _ in xs]
        q1, q3 = v[len(v) // 4], v[3 * len(v) // 4]
        if q3 <= q1 or len(set(v)) < 10:
            continue
        lo, hi = q1 - 3 * (q3 - q1), q3 + 3 * (q3 - q1)
        hit = {i for x, i in xs if x < lo or x > hi}
        if hit and len(hit) <= 0.02 * len(rows):
            found |= hit
    return found


class _Note(str):
    """A line LAST7 generated, as opposed to one of the original's: never counted as a line shown."""


def _table(ls):
    """Columnar view of repeated key=value records: every record outside the dominant class (and any with diagnostic words or
    a rare value of a low-cardinality field) is kept in full, in order, as one table; the dominant class is counted. None if the
    output is not clearly such a report. Lossless for the shown rows (whitespace aside); the full text stays in the spill."""
    rows = [_row(l) for l in ls]
    shape = lambda r: (len(r[0]), tuple(k for k, _ in r[1]))  # noqa: E731
    modal = Counter(shape(r) for r in rows if r).most_common(1)
    if not modal or modal[0][1] < 20 or modal[0][1] < 0.6 * sum(1 for l in ls if l.strip()):
        return None
    recs = {i: r for i, r in enumerate(rows) if r and shape(r) == modal[0][0] and r[0]}
    cls = Counter(r[0][0] for r in recs.values())
    top, n_top = cls.most_common(1)[0]
    if len(recs) < 20 or len(cls) > 8 or n_top < 0.5 * len(recs):
        return None
    keys = modal[0][0][1]
    rare = set()
    for c in range(len(keys)):
        cnt = Counter(r[1][c][1] for r in recs.values())
        if 2 <= len(cnt) <= 12:
            rare |= {(c, v) for v, n in cnt.items() if n <= 2}
    keep = {i for i, r in recs.items() if r[0][0] != top or _DIAG.search(ls[i]) or any((c, v) in rare for c, (_, v) in enumerate(r[1]))}
    out_ = _outliers(recs, top, len(keys))
    keep |= out_
    if len(cls) == 1 and not out_:
        return None   # one class and no extreme value: nothing exceptional to preserve
    others = [i for i, l in enumerate(ls) if i not in recs and l.strip()]
    if len(others) > 40:
        return None
    nlead = modal[0][0][0]
    names = [f"_{j + 1}" for j in range(nlead)] + list(keys)
    cells = {i: [*recs[i][0], *(v for _, v in recs[i][1])] for i in keep}
    rows_ = list(cells.values())
    const, pref = {}, {}
    if len(rows_) >= 3:   # lossless column factoring: values identical in every shown row, and common prefixes of the rest
        const = {c: rows_[0][c] for c in range(len(names)) if all(r[c] == rows_[0][c] for r in rows_)}
        for c in range(len(names)):
            p_ = os.path.commonprefix([r[c] for r in rows_]) if c not in const else ""
            if len(p_) >= 2 and all(len(r[c]) > len(p_) for r in rows_) and len(p_) * len(rows_) > len(p_) + len(names[c]) + 4:
                pref[c] = p_
    cols = [names[c] for c in range(len(names)) if c not in const]
    head_ = "[table: n %s" % " ".join(cols)
    if const:
        head_ += "; same in every row: " + " ".join(f"{names[c]}={v}" for c, v in const.items())
    if pref:
        head_ += "; each value of these columns starts with: " + " ".join(f"{names[c]}={v}" for c, v in pref.items())
    out, head, table_rows = [], False, []
    for i in sorted(keep | set(others)):
        if i in recs:
            if not head:
                out.append(_Note(head_ + "]"))
                head = True
            out.append(" ".join([str(i + 1), *(cells[i][c][len(pref.get(c, "")):] for c in range(len(names)) if c not in const)]))
            table_rows.append(out[-1])
        else:
            out.append(ls[i])
    if any(len(r.split()) != len(cols) + 1 for r in table_rows):
        return None   # fail open: a row that does not decode one-to-one with the header
    out.insert(0, _Note(_FOLD_NOTE % (len(recs) - len(keep), top, "rows") + " Shown rows are listed by line number n."))
    return out


def _fold_tests(ls):
    """Verbose test reports ('name ... ok'): runs of passing test lines are counted, everything else is kept."""
    cls = [(_TESTLINE.search(l) or [None, None])[1] for l in ls]
    top = Counter(c for c in cls if c).most_common(1)
    if not top or sum(1 for c in cls if c) < 30 or top[0][1] < 0.5 * sum(1 for c in cls if c):
        return None
    out, run = [], 0
    for l, c in zip(ls, cls):
        if c == top[0][0] and not _DIAG.search(_TESTLINE.sub("", l.rsplit("...", 1)[0])):
            run += 1
            continue
        if run:
            out.append(_Note("[... %d '%s' test lines omitted ...]" % (run, top[0][0])))
            run = 0
        out.append(l)
    if run:
        out.append(_Note("[... %d '%s' test lines omitted ...]" % (run, top[0][0])))
    return out


_DIFFHDR = re.compile(r"diff --git ")
_HUNK = re.compile(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
_COMMIT = re.compile(r"commit [0-9a-f]{40}\b")
_STATLINE = re.compile(r"^ .+\| +(?:\d+|Bin\b)")
DIFF_FILE_BUDGET, NEWFILE_HEAD, LOG_STAT_KEEP = 12, 6, 6


_SIG = re.compile(r"^[+-]\s*(?:async\s+)?(?:def|class|function|fn|func|interface|struct|enum|impl|export|public|private|protected)\b")
_SHAPE_STR, _SHAPE_NUM, _NOISE = re.compile(r"\"[^\"]*\"|'[^']*'"), re.compile(r"\d+"), re.compile(r"^(?:#|//|\*|/\*|--)")
DIFF_BUDGET, NEW_HEAD, SHAPE_REPEATS, HOST_LIMIT = 18000, 4, 3, 30000   # budget well below the host limit (headers, context lines, line-number prefixes and omission notes add ~50% to it): a delivered view must itself stay below the host persist threshold


def _shape(line):
    return _SHAPE_NUM.sub("N", _SHAPE_STR.sub("S", line.strip()))


def _git_diff(ls):
    """Format-aware `git diff`. Every file header, hunk header (with its function context), deletion, signature line and relation line is kept.
    Changes in modified files come first and in full; new files keep their meaningful lines (blank and comment-only lines and the 4th+ repeat
    of a line shape are folded). One char budget is shared by all files, smallest first. Each omission names the exact line range of the full
    output that holds it, so the model can read just that range. Fails open (False: deliver untouched) when more than half of the changed
    lines of modified files would be cut, unless the output is larger than the host's native limit, where an untouched output would only be
    replaced by the host's preview (then the budgeted view is delivered); None when the text is not a diff or a header would be lost."""
    starts = [i for i, l in enumerate(ls) if _DIFFHDR.match(l)]
    if len(starts) < 2 or any(ls[i].strip() for i in range(starts[0])):
        return None
    secs = []
    for k, a in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else len(ls)
        sec = ls[a:end]
        h = next((i for i, l in enumerate(sec) if l.startswith("@@")), len(sec))
        new = any(l.startswith(("new file mode", "deleted file mode")) for l in sec[:h])   # a whole file added or removed: bulk content
        body = sec[h:]
        nums, o, n = [], 0, 0   # line number of every body line: new-file number for ' ' and '+', old-file number for '-'
        for l in body:
            m = _HUNK.match(l)
            if m:
                o, n = int(m[1]), int(m[2])
                nums.append(0)
            elif l[:1] == "-":
                nums.append(o)
                o += 1
            elif l[:1] == "+":
                nums.append(n)
                n += 1
            elif l[:1] == " ":
                nums.append(n)
                o, n = o + 1, n + 1
            else:
                nums.append(0)
        mand = [x for x, l in enumerate(body) if l.startswith(("@@", "\\")) or (not new and (l[:1] == "-" or _SIG.match(l)))]
        chg = [x for x, l in enumerate(body) if l[:1] in "+-" and x not in mand]
        if new:
            seen, cand = {}, []
            for x in chg:
                t = body[x][1:].strip()
                if not t or _NOISE.match(t):
                    continue
                sh = _shape(t)
                seen[sh] = seen.get(sh, 0) + 1
                if seen[sh] <= SHAPE_REPEATS:
                    cand.append(x)
            cand = [x for x in cand if _SIG.match(body[x])] + [x for x in cand if not _SIG.match(body[x])]   # signatures are taken first
            secs.append((sec[:h], body, set(mand), cand, new, a + h, end, nums))
        else:
            secs.append((sec[:h], body, set(mand), chg, new, a + h, end, nums))
    budget = DIFF_BUDGET - sum(len(sc[1][x]) + 1 for sc in secs for x in sc[2])
    want = sorted((sum(len(secs[k][1][x]) + 1 for x in secs[k][3]), k) for k in range(len(secs)) if secs[k][3])
    for pass_new in (False, True):   # modified files first, then new files, each smallest first
        cut = 0
        for cost, k in want:
            if secs[k][4] != pass_new:
                continue
            if cost <= budget:
                secs[k][2].update(secs[k][3])
                budget -= cost
                continue
            take = 0
            for x in secs[k][3]:   # the remainder of an over-budget file: its first lines in order
                if len(secs[k][1][x]) + 1 > budget:
                    break
                secs[k][2].add(x)
                budget -= len(secs[k][1][x]) + 1
                take += 1
            cut += len(secs[k][3]) - take
        if not pass_new and cut > 0.5 * sum(len(sc[3]) for sc in secs if not sc[4]) and sum(len(l) + 1 for l in ls) <= HOST_LIMIT:
            return False
    out = []
    for head, body, keep, _chg, new, b0, end, nums in secs:
        if not new:   # the unchanged line next to a change often carries its meaning (a reordered check, a moved guard)
            keep.update(y for x in list(keep) for y in (x - 1, x + 1) if 0 <= y < len(body) and body[y][:1] == " ")
        out += head + [("%s%d: %s" % (body[x][0], nums[x], body[x][1:])) if nums[x] and body[x][:1] in "+- " else body[x] for x in sorted(keep)]
        n = len(body) - len(keep)
        if n:
            out.append(_Note("[... %d lines omitted in this file (context, blank or comment-only, repeated shape, over budget); the file is lines %d-%d of the full output ...]"
                             % (n, b0 - len(head) + 1, end)))
    if sum(1 for l in out if _DIFFHDR.match(l)) != len(starts):
        return None
    out.insert(0, _Note("[LAST7: kept lines are prefixed with their line number: new-file for '+' and ' ', old-file for '-'; omitted lines are counted in each omission note]"))
    return out


def _git_log(ls):
    """Format-aware `git log --stat`: commit, author, date and message lines are kept; per-commit file stat lines beyond a few are counted."""
    if sum(1 for l in ls if _COMMIT.match(l)) < 3:
        return None
    out, run = [], []

    def flush():
        out.extend(run[:LOG_STAT_KEEP])
        if len(run) > LOG_STAT_KEEP:
            out.append(_Note("[... %d more file stat lines omitted; the summary line below counts them ...]" % (len(run) - LOG_STAT_KEEP)))
        run.clear()
    for l in ls:
        if _STATLINE.match(l):
            run.append(l)
        else:
            flush()
            out.append(l)
    flush()
    if sum(len(l) + 1 for l in out) > 0.4 * sum(len(l) + 1 for l in ls):   # message bodies dominate: keep each commit's header and subject only
        out, subj, summaries = [], False, False
        for l in ls:
            if _COMMIT.match(l):
                subj = False
            summary = not l.startswith(" " * 4) and re.match(r" \d+ files? changed", l) is not None
            if _COMMIT.match(l) or l.startswith(("Author:", "Date:", "Merge:")) or summary:
                out.append(l)
                summaries |= summary
            elif l.startswith("    ") and not subj:
                out.append(l)
                subj = True
        omitted = len(ls) - len(out) - (not ls[-1])   # every original line not shown, blank ones included
        out.append(_Note("[... %d original lines omitted (message bodies, file stats and patches); each commit's header%s kept ...]"
                         % (omitted, ", subject and files-changed summary are" if summaries else " and subject are")))
    return out if sum(1 for l in out if _COMMIT.match(l)) == sum(1 for l in ls if _COMMIT.match(l)) else None


def _structured_view(text, ls, ref):
    out = _table(ls) or _fold_tests(ls)
    share, d = 0.4, None
    if not out:
        d = _git_diff(ls)
        if d is False:
            return False   # information-dense diff: the generic head/tail preview would drop file names, so deliver it untouched
        out, share = d or _git_log(ls), 0.5 if len(text) <= HOST_LIMIT else 0.9   # identifiers survive here, unlike the generic head/tail preview; above the host limit any real saving beats the host's own preview
    if not out:
        return None
    body = "\n".join(out)
    if len(body) > share * len(text) and not (len(text) > HOST_LIMIT and len(body) + 400 < HOST_LIMIT):   # above the host limit a view that fits under it beats the host's preview, whatever the ratio
        return False if share >= 0.5 else None   # git views that do not shrink enough are delivered untouched (the generic preview drops identifiers)
    return body + "\n[LAST7 reduced successful output: %d of %d chars shown, %d of %d lines. Full output: %s]" % (len(body), len(text), sum(not isinstance(l, _Note) for l in out), len(ls) - text.endswith("\n"), ref)


def reduce(text, ref, limit=4000, structured=True, command=None):
    """Return the model-facing view of `text`, or None to leave it untouched. `command` is the Bash command the model issued (task context)."""
    if len(text) <= limit or "\x00" in text[:4096]:
        return None
    ls = text.split("\n")
    if structured:
        v = _structured_view(text, ls, ref)
        if v is False:
            return None
        if v:
            return v
    n, keep, used = len(ls), set(), 0
    for rng in (range(n), range(n - 1, -1, -1)):
        used = 0
        for i in rng:
            used += len(ls[i]) + 1
            if used > (HEAD if rng[0] == 0 else TAIL) and i not in keep:
                break
            keep.add(i)
    keep.update([i for i in range(n) if ls[i].strip()][-3:])  # the final summary lines, whatever their length
    for i, l in enumerate(ls):
        if i not in keep and _DIAG.search(l):
            keep.add(i)
    sh = apex.shapes(ls)
    keep |= apex.rare_records(ls, keep, sh) | apex.task_lines(ls, keep, apex.terms(command))   # APEX: exceptional records and lines the command asked about
    if len(text) <= HOST_LIMIT and apex.dense(ls, keep, sh):
        return None  # APEX: the hidden lines are mostly distinct content: a recovery turn would cost more than delivering it
    out, prev = [], -1
    for i in sorted(keep):
        if i != prev + 1:
            out.append("[... %d lines omitted (original lines %d-%d) ...]" % (i - prev - 1, prev + 2, i))
        out.append(ls[i])
        prev = i
    if prev != n - 1:
        out.append("[... %d lines omitted (original lines %d-%d) ...]" % (n - 1 - prev, prev + 2, n))
    if sum(len(x) for x in out) > len(text) // 2:
        return None  # not worth hiding anything
    out.append("[LAST7 reduced successful output: %d of %d chars shown, %d of %d lines. Full output: %s]"
               % (sum(len(x) for x in out), len(text), len(keep), n, ref))
    return "\n".join(out)


# ---- PostToolUse hook entry (experimental, opt-in via `guard install --reduce`) ----
import hashlib
import json
import os
import time
from pathlib import Path

from . import store

KILL_ENV, KILL_FILE = "LAST7_NO_REDUCE", "reduce.off"  # env var, or an empty file in .last7/runtime/
MIN_CHARS = 8000              # adaptive floor: never touch output the model can cheaply hold
MAX_SPILL_FILE = 5 * 1024 * 1024
MAX_SPILL_DIR = 20 * 1024 * 1024
SPILL_TTL_S = 7 * 86400
_SCHEMA = {"stdout", "stderr", "interrupted", "isImage", "noOutputExpected", "returnCodeInterpretation",
           "backgroundTaskId", "persistedOutputPath", "persistedOutputSize", "dangerouslyDisableSandbox",
           "backgroundedByUser", "assistantAutoBackgrounded"}


def _foreign_rewriter_possible(root):
    """True when any non-LAST7 PostToolUse hook could apply to Bash: we cannot prove it won't rewrite output."""
    from .guard import OWNED_RE
    home = Path(os.path.expanduser("~")) / ".claude"
    for f in (home / "settings.json", root / ".claude" / "settings.json", root / ".claude" / "settings.local.json"):
        try:
            data = json.loads(f.read_text())
        except OSError:
            continue
        except ValueError:
            return True  # unreadable configuration: uncertain
        groups = (data.get("hooks") or {}).get("PostToolUse", []) if isinstance(data, dict) else []
        if not isinstance(groups, list):
            return True
        for g in groups:
            if not isinstance(g, dict):
                return True
            m = g.get("matcher", "*")
            if m not in ("", "*") and "Bash" not in str(m):
                continue
            for h in g.get("hooks", []) or []:
                if not (isinstance(h, dict) and isinstance(h.get("command"), str) and OWNED_RE.fullmatch(h["command"])):
                    return True
    return False


def _structured(text):
    s = text.lstrip()
    if s[:1] in ("{", "["):
        try:
            json.loads(s)
            return True
        except ValueError:
            pass
    return False


def _spill(root, text, now):
    d = store._make(root, "spill")
    data = text.encode("utf-8", "surrogateescape")
    if len(data) > MAX_SPILL_FILE:
        return None
    total = 0
    for f in d.iterdir():
        try:
            st = f.stat()
        except OSError:
            continue
        if now - st.st_mtime > SPILL_TTL_S:
            f.unlink(missing_ok=True)
        else:
            total += st.st_size
    if total + len(data) > MAX_SPILL_DIR:
        return None
    path = d / (hashlib.sha256(data).hexdigest()[:24] + ".txt")
    if path.is_symlink():
        return None   # never serve or follow a link at the recovery path
    if not store.owner_only(d):
        return None   # never write sensitive output into a folder that is not private (Windows cannot enforce the 0o600 creation mode)
    if not path.is_file() or not store.owner_only(path) or path.read_bytes() != data:   # a planted or altered file of the same name is replaced, never trusted
        store.atomic_write(path, text, 0o600)
    return path if path.read_bytes() == data and store.owner_only(path) and store.owner_only(d) else None


def stamp(view, text):
    """Add the original's size and sha256 before the recovery notice (which stays last), so a recovered spill can be verified by the reader."""
    raw = text.encode("utf-8", "surrogateescape")
    head, sep, notice = view.rpartition("\n[LAST7 reduced")
    line = "\n[LAST7: original %d bytes, sha256 %s]" % (len(raw), hashlib.sha256(raw).hexdigest())
    return head + line + sep + notice if sep else view + line


_PATH = r"[A-Za-z0-9_./][A-Za-z0-9_./-]*"
_WRAPPED = re.compile(r"(?:cd %s && )?(.*?)(?: 2>&1)?" % _PATH)
_CAT = re.compile(r"cat %s" % _PATH)   # one file: a view shaped by one file's content must not cover a second one
_UNITTEST = re.compile(r"python3? -m unittest(?: discover)?(?: -v| -q| [A-Za-z_][A-Za-z0-9_.]*)*")


def single_command(cmd):
    """Allowlist. True only for a command written exactly as one of: `git diff|log` or `pytest` in the Gateway's grammar, `python -m unittest`, or
    `cat ONEFILE`, optionally after `cd DIR && ` and before ` 2>&1`. Anything else stays native: quoting, variables, substitutions, operators,
    wrappers, scripts and unknown programs. A shell alias, function or PATH shim using one of these names cannot be seen from here."""
    if not isinstance(cmd, str):
        return False
    m = _WRAPPED.fullmatch(cmd.strip())
    if not m:
        return False
    body = m.group(1)
    from . import gateway   # imported here: gateway imports this module
    return bool(_CAT.fullmatch(body) or _UNITTEST.fullmatch(body) or gateway.parse(body))


def post(payload, root, now=None):
    """Hook output dict rewriting a large, successful, plain-text Bash result, or None (fail open)."""
    try:
        if os.environ.get(KILL_ENV) or store.runtime_dir(root, KILL_FILE).exists():
            return None
        resp = payload.get("tool_response")
        if payload.get("tool_name") != "Bash" or not isinstance(resp, dict) or not set(resp) <= _SCHEMA:
            return None
        text = resp.get("stdout")
        if (not isinstance(text, str) or len(text) < MIN_CHARS or resp.get("interrupted") or resp.get("isImage")
                or resp.get("persistedOutputPath") or _structured(text) or "[LAST7 reduced" in text):
            return None
        if sum(c < " " and c not in "\n\r\t\x1b" for c in text[:2000]) > 20:
            return None  # binary-like
        if _foreign_rewriter_possible(root):
            return None
        cmd = (payload.get("tool_input") or {}).get("command")
        if not single_command(cmd):
            return None
        if reduce(text, "", 0, command=cmd) is None:
            return None
        path = _spill(root, text, time.time() if now is None else now)
        view = path and reduce(text, str(path), 0, command=cmd)
        if not view:
            return None
        view = stamp(view, text)
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": {**resp, "stdout": view}}}
    except Exception:  # noqa: BLE001 - fail open
        return None
