"""Bounded, project-local runtime storage under <project>/.last7/.

Everything is plain JSON/JSONL. Each session writes its own files, so
concurrent Claude Code sessions never share a writer. Nothing here holds
prompts, source code, tool output, or full commands.
"""
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Optional

MAX_EVENTS = 1000          # events kept per session file
COMPACT_BYTES = 256 * 1024  # rewrite the file when it grows past this
MAX_SESSIONS = 40
MAX_AGE_S = 30 * 86400
READ_TAIL_BYTES = 512 * 1024
MAX_JSON_BYTES = 1024 * 1024


class StoreError(Exception):
    """Unsafe or unusable runtime directory."""


def sid_key(session_id: str) -> str:
    return hashlib.sha256(str(session_id).encode("utf-8", "replace")).hexdigest()[:16]


def _retry(fn, tries: int = 20):
    """Windows raises PermissionError for races POSIX tolerates (mkdir, open); retry briefly."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.005 * (i + 1))


def append_line(path: Path, line: str) -> None:
    """Append one line. POSIX O_APPEND is atomic; Windows is not, so guard it with a lock file."""
    data = line.encode("utf-8")
    lock = path.with_name(path.name + ".lock")
    held = False
    if os.name == "nt":
        for i in range(400):
            try:
                os.close(os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
                held = True
                break
            except OSError:
                try:
                    if time.time() - lock.stat().st_mtime > 5:
                        lock.unlink()  # stale lock from a crashed writer
                except OSError:
                    pass
                time.sleep(0.005)
    try:
        fd = _retry(lambda: os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600))
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
    finally:
        if held:
            try:
                lock.unlink()
            except OSError:
                pass


def _safe_dir(root: Path, *parts: str, create: bool = False) -> Path:
    cur = root.resolve()
    for part in (".last7", *parts):
        cur = cur / part
        if cur.is_symlink():
            raise StoreError(f"refusing symlinked directory: {cur.name}")
        if create and not cur.exists():
            _retry(lambda: cur.mkdir(mode=0o700, exist_ok=True))  # concurrent sessions may race here
        if cur.exists() and not cur.is_dir():
            raise StoreError(f"not a directory: {cur.name}")
    return cur


def runtime_dir(root: Path, sub: str = "") -> Path:
    """Existing-or-not runtime path; raises StoreError on symlinks. Does not create."""
    return _safe_dir(root, "runtime", *([sub] if sub else []))


def _make(root: Path, sub: str = "") -> Path:
    """Create (if needed) and return .last7/runtime[/sub]."""
    base = _safe_dir(root, "runtime", create=True)
    if os.name == "nt":
        harden(base)
    return _safe_dir(root, "runtime", *([sub] if sub else []), create=True)


# ---- owner-only storage. POSIX: no group/other mode bits. Windows has no such bits; the access list is read and set instead.
_SYSTEM_SIDS = {"S-1-5-18", "S-1-5-32-544"}   # LocalSystem and Administrators: the Windows counterpart of root
_OWNER_ALIASES = {"S-1-3-4", "S-1-3-0"}      # OWNER RIGHTS and CREATOR OWNER: they stand for the object's owner, so they count only when the owner is trusted
LAST_ACL_ERROR = ""   # why the last Windows check could not decide; shown by acl_report


def _win_sids(path: Path):
    """(current user SID, set of SIDs the path's access list grants access to, owner SID), or None when it cannot be read. Reads only; no subprocess."""
    import ctypes
    from ctypes import c_void_p, c_wchar_p, c_ulong, byref, string_at
    adv, k32 = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetCurrentProcess.restype = c_void_p
    k32.LocalFree.argtypes = [c_void_p]
    adv.OpenProcessToken.argtypes = [c_void_p, c_ulong, c_void_p]
    adv.GetTokenInformation.argtypes = [c_void_p, c_ulong, c_void_p, c_ulong, c_void_p]
    adv.ConvertSidToStringSidW.argtypes = [c_void_p, c_void_p]
    adv.GetNamedSecurityInfoW.argtypes = [c_wchar_p, c_ulong, c_ulong, c_void_p, c_void_p, c_void_p, c_void_p, c_void_p]
    k32.CloseHandle.argtypes = [c_void_p]

    def text(sid):
        buf = c_void_p()
        if not adv.ConvertSidToStringSidW(sid, byref(buf)):
            return None
        try:
            return ctypes.wstring_at(buf.value)
        finally:
            k32.LocalFree(buf)
    token = c_void_p()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 8, byref(token)):   # TOKEN_QUERY
        return None
    try:
        buf = ctypes.create_string_buffer(1024)
        if not adv.GetTokenInformation(token, 1, buf, 1024, byref(c_ulong())):   # TokenUser
            return None
        user = text(c_void_p.from_buffer(buf).value)
    finally:
        k32.CloseHandle(token)
    owner, dacl, sd = c_void_p(), c_void_p(), c_void_p()
    if adv.GetNamedSecurityInfoW(str(path), 1, 5, byref(owner), None, byref(dacl), None, byref(sd)) != 0:   # SE_FILE_OBJECT, OWNER | DACL
        return None
    try:
        who = text(owner.value) if owner.value else None
        if not dacl.value:
            return user, {"S-1-1-0"}, who   # no list at all: everyone
        head = string_at(dacl.value, 8)
        count, offset, granted = int.from_bytes(head[4:6], "little"), 8, set()
        for _ in range(count):
            ace = string_at(dacl.value + offset, 8)
            size = int.from_bytes(ace[2:4], "little")
            if ace[0] != 0:   # anything but a plain "allow" entry: not provably private
                granted.add("unrecognized-ace-%d" % ace[0])
            else:
                granted.add(text(dacl.value + offset + 8))
            offset += size
        return user, granted, who
    finally:
        k32.LocalFree(sd)


def owner_only(path) -> bool:
    """True when only the current user (and the system's own administrators) can access `path`."""
    path = Path(path)
    if os.name != "nt":
        return not path.stat().st_mode & 0o077
    global LAST_ACL_ERROR
    try:
        got = _win_sids(path)
    except Exception:  # noqa: BLE001 - cannot verify: not private
        import traceback
        LAST_ACL_ERROR = traceback.format_exc()
        return False
    return bool(got) and _private(*got)


def _private(user, granted, owner) -> bool:
    """Decision rule, fail closed: the object is owned by the current user or a system administrator, and every entry is a plain allow
    for the current user, SYSTEM, Administrators, or (only given such an owner) an alias for the owner. Anyone else, any deny/unknown entry
    or an unreadable owner is not private."""
    if not user or not owner or owner not in ({user} | _SYSTEM_SIDS):
        return False
    return granted <= ({user} | _SYSTEM_SIDS | _OWNER_ALIASES)


def acl_report(path) -> str:
    """Windows diagnostics for a failed owner-only check: the access list as read, the user, and the tool's own listing."""
    import subprocess
    try:
        got = _win_sids(Path(path))
    except Exception:  # noqa: BLE001
        got = "raises: " + __import__("traceback").format_exc()
    shown = subprocess.run(["icacls", str(path)], capture_output=True, text=True).stdout
    return f"read={got!r} last_error={LAST_ACL_ERROR!r}\nicacls:\n{shown}"


def harden(path: Path) -> None:
    """Windows: drop inherited access and grant the current user alone, for the folder and everything created in it. Idempotent; no-op elsewhere."""
    if os.name != "nt" or owner_only(path):
        return
    import subprocess
    got = _win_sids(path)
    if not got or not got[0] or got[2] not in ({got[0]} | _SYSTEM_SIDS):   # never grant on something another account owns
        return
    global LAST_ACL_ERROR
    try:
        done = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"*{got[0]}:(OI)(CI)F", "/remove:g", "*S-1-1-0", "*S-1-5-32-545", "*S-1-5-11"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:   # the caller re-checks owner_only: an unhardened folder is simply not used
        LAST_ACL_ERROR = f"icacls failed: {exc}"
        return
    if done.returncode:
        LAST_ACL_ERROR = f"icacls exit {done.returncode}: {done.stdout} {done.stderr}"


def atomic_write(path: Path, data: str, mode: int = 0o600) -> None:
    if path.is_symlink():
        raise StoreError(f"refusing to write through symlink: {path.name}")
    tmp = path.with_name(f".{path.name}.{os.urandom(4).hex()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:   # newline="": Windows must not turn \n into \r\n, or a retained original stops matching its hash
            fh.write(data)
        _retry(lambda: os.replace(tmp, path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def read_json(path: Path, default=None):
    """Load a JSON object from an untrusted file; any problem yields `default`."""
    try:
        if path.is_symlink() or path.stat().st_size > MAX_JSON_BYTES:
            return default
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data if isinstance(data, dict) else default


def salt(root: Path) -> str:
    """Per-project random salt so operation fingerprints cannot be dictionary-reversed."""
    d = _make(root)
    path = d / "salt"
    try:
        s = path.read_text(encoding="utf-8").strip()
        if len(s) == 32:
            return s
    except OSError:
        pass
    s = os.urandom(16).hex()
    try:  # first writer wins; losers read the winner's value
        fd = _retry(lambda: os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(s)
        return s
    except FileExistsError:
        pass
    for _ in range(50):
        try:
            cur = path.read_text(encoding="utf-8").strip()
            if len(cur) == 32:
                return cur
        except OSError:
            pass
        time.sleep(0.01)
    return s


def fingerprint(salt_value: str, *parts) -> str:
    h = hashlib.sha256(salt_value.encode())
    for p in parts:
        h.update(b"\0" + str(p).encode("utf-8", "replace"))
    return h.hexdigest()[:16]


def append_event(root: Path, session_id: str, event: dict) -> None:
    d = _make(root, "events")
    path = d / f"{sid_key(session_id)}.jsonl"
    if path.is_symlink():
        raise StoreError("refusing symlinked event file")
    line = json.dumps(event, separators=(",", ":")) + "\n"
    new = not path.exists()
    append_line(path, line)
    if new:
        _prune(d)
    elif path.stat().st_size > COMPACT_BYTES:
        events = read_events(path)[-MAX_EVENTS // 2:]
        atomic_write(path, "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in events))


def _prune(d: Path) -> None:
    files = sorted((p for p in d.glob("*.jsonl") if not p.is_symlink()),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    cutoff = time.time() - MAX_AGE_S
    for i, p in enumerate(files):
        if i >= MAX_SESSIONS or p.stat().st_mtime < cutoff:
            try:
                p.unlink()
            except OSError:
                pass


def read_events(path: Path) -> list:
    """Parse the tail of an event file; malformed lines are skipped."""
    try:
        if path.is_symlink():
            return []
        size = path.stat().st_size
        with open(path, "rb") as fh:
            if size > READ_TAIL_BYTES:
                fh.seek(size - READ_TAIL_BYTES)
                fh.readline()  # drop the partial first line
            raw = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    out = []
    for line in reversed(raw.splitlines()):  # only the newest MAX_EVENTS valid events are kept, so stop parsing there
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and isinstance(e.get("t"), (int, float)):
            out.append(e)
            if len(out) == MAX_EVENTS:
                break
    out.reverse()
    return out


def incremental_findings(root: Path, session_id: str, analyzer_cls) -> Optional[list]:
    """Findings for a session via a validated incremental sidecar, or None to make the caller run the full analysis.

    The sidecar is a consistent snapshot (offset, checksum of the preceding bytes, analyzer state) written atomically.
    Anything uncertain (missing, corrupt, rewritten or compacted file, more than MAX_EVENTS events) returns None.
    """
    try:
        path = runtime_dir(root, "events") / f"{sid_key(session_id)}.jsonl"
        side = _make(root, "state") / f"{sid_key(session_id)}.an.json"
        if path.is_symlink() or side.is_symlink():
            return None
        size = path.stat().st_size
        if size > READ_TAIL_BYTES:
            return None
        snap = read_json(side, {}) if side.exists() else {}
        offset, count, analyzer = 0, 0, analyzer_cls()
        with open(path, "rb") as fh:
            if snap:
                try:
                    off, n = snap["offset"], snap["n"]
                    if type(off) is not int or type(n) is not int or not 0 <= off <= size:
                        raise ValueError
                    fh.seek(max(0, off - 256))
                    if hashlib.sha256(fh.read(min(256, off))).hexdigest() != snap["tail"]:
                        raise ValueError
                    if snap.get("big"):
                        return None  # known to exceed MAX_EVENTS; the file is append-only until compaction
                    analyzer, offset, count = analyzer_cls.load(snap["state"]), off, n
                except (KeyError, TypeError, ValueError, IndexError):
                    offset, count, analyzer = 0, 0, analyzer_cls()
            fh.seek(offset)
            data = fh.read()
        end = data.rfind(b"\n") + 1
        if end != len(data):
            return None  # trailing partial line: leave to the full path
        chunk = data[:end]
        for line in chunk.decode("utf-8", "replace").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict) and isinstance(e.get("t"), (int, float)):
                analyzer.feed(e)
                count += 1
        new_off = offset + end
        if count > MAX_EVENTS:  # the full path only sees the newest MAX_EVENTS: remember that, answer via the full path
            with open(path, "rb") as fh:
                fh.seek(max(0, new_off - 256))
                tail = hashlib.sha256(fh.read(min(256, new_off))).hexdigest()
            atomic_write(side, json.dumps({"offset": new_off, "n": count, "tail": tail, "big": True}, separators=(",", ":")))
            return None
        if new_off != (snap.get("offset") if snap else 0):
            with open(path, "rb") as fh:
                fh.seek(max(0, new_off - 256))
                tail = hashlib.sha256(fh.read(min(256, new_off))).hexdigest()
            atomic_write(side, json.dumps({"offset": new_off, "n": count, "tail": tail, "state": analyzer.dump()},
                                          separators=(",", ":")))
        return analyzer.findings()
    except (OSError, StoreError, ValueError, KeyError, TypeError):
        return None


def session_events(root: Path, session_id: str) -> list:
    return read_events(runtime_dir(root, "events") / f"{sid_key(session_id)}.jsonl")


def all_events(root: Path) -> list:
    """Events from every session in this project, oldest first, tagged with `sid`."""
    try:
        d = runtime_dir(root, "events")
    except StoreError:
        return []
    out = []
    if d.is_dir():
        for p in d.glob("*.jsonl"):
            for e in read_events(p):
                e["sid"] = p.stem
                out.append(e)
    out.sort(key=lambda e: e["t"])
    return out


def sample_files(root: Path) -> list:
    try:
        d = runtime_dir(root, "usage")
    except StoreError:
        return []
    return sorted(p for p in d.glob("*.jsonl") if not p.is_symlink()) if d.is_dir() else []


def project_root(payload_cwd: Optional[str]) -> Path:
    """Project dir: $CLAUDE_PROJECT_DIR (documented), else the payload cwd, else cwd."""
    for cand in (os.environ.get("CLAUDE_PROJECT_DIR"), payload_cwd, os.getcwd()):
        if cand and isinstance(cand, str) and os.path.isdir(cand):
            return Path(cand).resolve()
    return Path(os.getcwd()).resolve()
