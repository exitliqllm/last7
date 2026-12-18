"""Project setup, Guard, dashboards, missions and reports."""
import argparse
import json
import math
import sys
import time
from pathlib import Path

from . import dashboard, guard, mission, receipt, setup, store, ui
from .handoff import clean

EXIT_OK, EXIT_BAD_PATH, EXIT_WRITE, EXIT_AUTH, EXIT_EXISTS = 0, 2, 3, 5, 1
COMMANDS = {"guard", "live", "mission", "report", "receipt", "bench", "init", "settings", "uninstall", "demo", "agents", "support"}


def build(cmd: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=f"last7 {cmd}")
    p.add_argument("--path", default=".", help="project directory (default: current)")
    if cmd == "guard":
        p.add_argument("action", choices=["install", "status", "uninstall", "hook", "statusline", "intervene"])
        p.add_argument("--claude", action="store_true", help="install for Claude Code")
        p.add_argument("--shared", action="store_true",
                       help="write .claude/settings.json (committable) instead of settings.local.json")
        p.add_argument("--replace-statusline", action="store_true",
                       help="approve replacing an existing statusLine (this project only)")
        p.add_argument("--checkpoint-at", type=float, metavar="PCT",
                       help="create one local checkpoint when measured usage reaches PCT percent")
        p.add_argument("--observe-only", action="store_true", help=argparse.SUPPRESS)
        p.add_argument("--optimize", action="store_true",
                       help="also add a PreToolUse advisory hook (advisory only; never blocks tools)")
        p.add_argument("--reduce", action="store_true",
                       help="EXPERIMENTAL: shrink large successful Bash output shown to the model; the full output "
                            "is kept in an owner-only, size-capped, expiring .last7/runtime/spill file")
        p.add_argument("--reduce-tools-classic", action="store_true",
                       help="EXPERIMENTAL: also shrink log-like Read results and long same-file Grep match runs (frozen FC-03.3 behavior; never code, config, "
                            "ranged, sensitive or unknown-schema output); the original stays recoverable and sha256-verified in the spill")
        p.add_argument("--reduce-tools-adaptive", action="store_true",
                       help="EXPERIMENTAL: like --reduce-tools-classic, but each result passes an economic gate (size floor, saving estimate, recovery "
                            "circuit breaker). The default floor is high; see docs/USAGE.md. Choose one policy, not both")
        p.add_argument("--profile", choices=("standard", "adaptive", "survival"), help="opt-in operating profile. standard: only the flags you give. adaptive: --reduce and --gateway. "
                       "survival: adaptive plus --inject-context and a progress checkpoint at 85%% measured usage (unless --checkpoint-at is given). "
                       "Profiles only choose existing opt-in LAST7 hooks: they never change your model, effort, permissions or task")
        p.add_argument("--gateway", action="store_true",
                       help="EXPERIMENTAL: pre-execution gateway; recognized read-only `git diff`/`git log` and `pytest` commands run through "
                            "`last7 guard exec` so large output is reduced before the host persists it (needs an allow rule for the wrapper)")
        p.add_argument("--inject-context", action="store_true",
                       help="also add each (deduplicated) alert to the model's context; default: user-visible only")
        p.add_argument("--on", action="store_true", help="intervene: opt in to blocking repeated identical failures once")
        p.add_argument("--off", action="store_true", help="intervene: back to advisory-only (default)")
        p.add_argument("--allow-once", action="store_true", help="intervene: let the next eligible repeat through")
        p.add_argument("--json", action="store_true", help="status: print machine-readable intervention evidence")
        p.add_argument("--yes", action="store_true", help="apply without the confirmation prompt")
        p.add_argument("--dry-run", action="store_true", help="show the planned change only")
        p.add_argument("--purge-runtime", action="store_true", help="uninstall: also delete .last7/runtime")
    elif cmd == "live":
        p.add_argument("--watch", action="store_true", help="refresh until interrupted")
        p.add_argument("--interval", type=float, default=2.0)
        p.add_argument("--plain", action="store_true", help="print a single plain-text snapshot")
    elif cmd in ("init", "uninstall"):
        p.add_argument("--yes", action="store_true", help="approve changes without a terminal prompt")
        p.add_argument("--dry-run", action="store_true", help="preview changes without writing")
        if cmd == "init":
            p.add_argument("--profile", choices=setup.PROFILES)
            p.add_argument("--checkpoint-at", type=float, metavar="PCT", help="smart-guard recovery threshold")
    elif cmd == "demo":
        p.add_argument("--svg", metavar="PATH", help="save the synthetic receipt as an SVG")
        p.add_argument("--html", metavar="PATH", help="save the synthetic HTML report")
        p.add_argument("--force", action="store_true")
    elif cmd == "mission":
        p.add_argument("action", choices=["start", "status", "finish", "confirm", "verify"])
        p.add_argument("arg", nargs="?", help="start: mission title; confirm: objective number")
        p.add_argument("--file", action="append", default=[], help="objective: file must exist (created/changed during the mission)")
        p.add_argument("--test", action="append", default=[], help="objective: command must exit 0 (runs only with --run-tests)")
        p.add_argument("--git-commit", action="store_true", help="objective: at least one new commit")
        p.add_argument("--git-changed", action="append", default=[], help="objective: path changed since start")
        p.add_argument("--manual", action="append", default=[], help="objective you confirm yourself")
        p.add_argument("--run-tests", action="store_true", help="authorize running test objectives (no shell)")
        p.add_argument("--yes", action="store_true", help="skip the run confirmation prompt")
    elif cmd in ("report", "receipt"):
        p.add_argument("--format", choices=["markdown", "json"],
                       help="select an explicit export format")
        p.add_argument("--all-events", action="store_true", help="ignore missions; summarize all stored events")
        detail = p.add_mutually_exclusive_group()
        detail.add_argument("--concise", dest="detailed", action="store_false")
        detail.add_argument("--detailed", dest="detailed", action="store_true")
        p.set_defaults(detailed=cmd == "report")
        p.add_argument("--output", help="write to an explicit file path")
        p.add_argument("--force", action="store_true", help="overwrite an existing regular file")
        if cmd == "report":
            p.add_argument("--html", action="store_true", help="render self-contained HTML (requires --output)")
            p.add_argument("--open", action="store_true", help="open the saved HTML in the default browser")
        else:
            p.add_argument("--include-details", action="store_true", help="include local mission details")
            p.add_argument("--svg", help="write a self-contained SVG receipt to this file")
    elif cmd == "support":
        p.add_argument("--open", action="store_true", help="open the local payment page (same as `last7 buy`)")
        p.add_argument("--dismiss", action="store_true", help="accepted for compatibility; LAST7 shows no support hints")
    elif cmd == "bench":
        p.add_argument("--iterations", type=int, default=200)
        p.add_argument("--json", action="store_true")
    return p


def _root(path: str):
    r = Path(path).expanduser()
    if not r.is_dir():
        print(f"error: not a directory: {path}", file=sys.stderr)
        return None
    return r.resolve()


def _read_stdin() -> str:
    guard.utf8_streams()
    try:
        return sys.stdin.read(guard.MAX_STDIN)
    except (OSError, ValueError, UnicodeError):
        return ""


def _confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _agents() -> int:
    from . import providers
    found = providers.detect()
    for name, feats in providers.MATRIX.items():
        info = found[name]
        print(f"{name}: {'v' + info['version'] if info['version'] else ('installed' if info['installed'] else 'NOT AVAILABLE')}")
        for feat, status in feats.items():
            print(f"  {feat:<24}{status}")
    return 0


def _rt_policy(a, hook=False):
    if a.reduce_tools_classic and a.reduce_tools_adaptive:
        if hook:
            return None   # a hook never fails the agent: conflicting flags mean no tool reduction
        raise ValueError("choose one of --reduce-tools-classic or --reduce-tools-adaptive")
    return "classic" if a.reduce_tools_classic else "adaptive" if a.reduce_tools_adaptive else None


def _guard(a, root: Path) -> int:
    if a.action == "hook":
        out = guard.handle_hook(_read_stdin(), inject=a.inject_context, observe_only=a.observe_only,
                                verify_reads=a.optimize and not a.observe_only,
                                reduce=a.reduce and not a.observe_only, gateway=a.gateway and not a.observe_only,
                                reduce_tools=_rt_policy(a, hook=True) if not a.observe_only else None)
        if out:
            print(out)
        return 0
    if a.action == "statusline":
        print(sanitize_line(guard.handle_statusline(_read_stdin(), a.checkpoint_at)))
        return 0
    if a.action == "intervene":
        if a.on == a.off and not a.allow_once:
            print("error: use `last7 guard intervene --on`, `--off` or `--allow-once`", file=sys.stderr)
            return 2
        try:
            cfg = guard.set_intervene(root, on=True if a.on else False if a.off else None,
                                      allow_once=a.allow_once)
        except (OSError, store.StoreError) as exc:
            print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
            return EXIT_WRITE
        print(ui.status("ok", f"intervention: {cfg['mode']}" + (" (next eligible repeat allowed)" if cfg["allow"] else "")))
        if cfg["mode"] == "active" and not any(e == "PreToolUse" for e, _ in guard.configuration(root)["hooks"]):
            print(ui.status("warn", "PreToolUse hook not installed: run `last7 guard install --claude --optimize`"))
        return 0
    if a.action == "status" and a.json:
        print(json.dumps(guard.intervention_summary(root)["evidence"], indent=2))
        return 0
    if a.action == "status":
        print(ui.banner())
        res = guard.status(root)
        for lvl, msg in res:
            print(ui.status(lvl, msg))
        return 0
    if a.action == "uninstall":
        for lvl, msg in guard.uninstall(root, a.purge_runtime):
            print(ui.status(lvl, msg))
        print("Only LAST7-owned entries were touched. Global Claude settings are never modified.")
        return 0
    if not a.claude:
        print("error: specify the provider: `last7 guard install --claude`", file=sys.stderr)
        return 2
    try:
        if a.profile in ("adaptive", "survival"):
            a.reduce = a.gateway = True
        if a.profile == "survival":
            a.inject_context = True
            if a.checkpoint_at is None:
                a.checkpoint_at = 85.0
        plan = guard.plan_install(root, a.shared, a.replace_statusline, a.checkpoint_at, a.inject_context,
                                  optimize=a.optimize, reduce=a.reduce, gateway=a.gateway, reduce_tools=_rt_policy(a))
    except ValueError as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_WRITE
    rel = plan["path"].relative_to(root).as_posix()
    print(ui.banner())
    for lvl, msg in guard.status(root)[:1]:
        print(ui.status(lvl, msg))
    for lvl, msg in plan["notes"]:
        print(ui.status(lvl, msg))
    d = guard.diff_text(plan, root)
    if not d:
        print(ui.status("ok", f"{rel} already up to date; nothing to change"))
        return 0
    print(f"Planned change to {rel} (project-local; global settings untouched):\n")
    print(d)
    if a.dry_run:
        print("Dry run: nothing was written.")
        return 0
    if not (a.yes or _confirm("Apply this change?")):
        print("Not applied (re-run with --yes to apply non-interactively).")
        return 0
    try:
        backup = guard.apply_install(root, plan)
    except (OSError, ValueError, store.StoreError) as exc:
        print(f"error: could not write settings: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_WRITE
    print(ui.status("ok", f"Installed: {rel}"))
    if backup:
        print(ui.status("ok", f"Backup: {backup.relative_to(root).as_posix()}"))
    print("Advisory only: LAST7 never kills processes or blocks tools. Remove with `last7 guard uninstall`.")
    print("Add `.last7/` and `.claude/settings.local.json` to your .gitignore (LAST7 does not edit it).")
    print("Restart Claude Code (or open /hooks) so the new configuration is loaded.")
    return 0


def sanitize_line(text: str) -> str:
    return " ".join(str(text).split())


def _live(a, root: Path) -> int:
    if not math.isfinite(a.interval) or a.interval <= 0:
        raise ValueError("--interval must be a positive number")
    plain = a.plain or not ui.terminal_enabled()
    watch = a.watch and not plain
    previous = None
    try:
        if watch:
            print("\x1b[?1049h", end="", flush=True)
        while True:
            frame = dashboard.render(dashboard.collect(root), plain=plain)
            if frame != previous:
                print(("\x1b[H" if watch else "") + frame + ("\x1b[J" if watch else "\n"),
                      end="", flush=True)
                previous = frame
            if not watch:
                return EXIT_OK
            time.sleep(max(0.5, a.interval))
    except KeyboardInterrupt:
        return EXIT_OK
    finally:
        if watch:
            print("\x1b[?1049l", end="", flush=True)


def _print_mission(m: dict, root: Path) -> None:
    pr = mission.progress(m)
    print(f"Mission: {m['title']}  [{'finished' if m.get('finished_at') else 'active'}]  id {m['id']}")
    for o in m["objectives"]:
        r = o.get("result") or {}
        st = r.get("status", "unverified")
        kind = {"verified": "ok", "failed": "fail"}.get(st, "skip")
        label = o["spec"] if o["type"] in ("file", "git_changed", "manual") else (
            "tests: " + o["spec"] if o["type"] == "test" else "new commit")
        print(ui.status(kind, f"#{o['id']} {o['type']}: {clean(label, 80)} -> {st} "
                              f"[{r.get('evidence', 'none')}] {clean(r.get('detail', ''), 100)}"))
    if pr["total"]:
        print(f"Progress: {pr['verified']}/{pr['total']} verified ({pr['automatic']} automatic, "
              f"{pr['manual']} manual); {pr['failed']} failed, {pr['unverified']} unverified")
    else:
        print("Progress: not calculable (no objectives defined)")


def _authorize_tests(m: dict, a) -> bool:
    cmds = [o["spec"] for o in m["objectives"] if o["type"] == "test"]
    if not cmds:
        return True
    print("Test objectives to run (no shell; output is discarded; exit code 0 = pass):")
    for c in cmds:
        print(f"  $ {clean(c, 200)}")
    if a.yes or _confirm("Run these commands?"):
        return True
    print("error: running tests requires explicit authorization (--yes, or answer y on a terminal).",
          file=sys.stderr)
    return False


def _mission(a, root: Path) -> int:
    try:
        if a.action == "start":
            objs = ([("file", f) for f in a.file] + [("test", t) for t in a.test]
                    + ([("git_commit", "")] if a.git_commit else [])
                    + [("git_changed", g) for g in a.git_changed] + [("manual", x) for x in a.manual])
            m = mission.start(root, a.arg or "", objs)
            print(ui.status("ok", f"Mission started: {m['title']}"))
            print(f"  {len(objs)} objective(s) defined" if objs else
                  "  No objectives: progress will be reported as not calculable.")
            if m["usage_start"] is None:
                print(ui.status("skip", "no usage reading at start (usage deltas unavailable)"))
            print("Track with `last7 mission status`; close with `last7 mission finish`.")
            return 0
        if a.action == "confirm":
            if not (a.arg or "").isdigit():
                print("error: usage: last7 mission confirm <objective number>", file=sys.stderr)
                return 2
            m = mission.confirm(root, int(a.arg))
            print(ui.status("ok", f"Objective {a.arg} confirmed manually (recorded as manual evidence)."))
            return 0
        m = mission.active(root)
        if a.action == "status":
            m = m or mission.latest_finished(root)
            if not m:
                print("No mission. Start one with `last7 mission start \"title\" --file path`.")
                return 0
            if not m.get("finished_at"):
                mission.evaluate(root, m)
            _print_mission(m, root)
            return 0
        if not m:
            print("error: no active mission", file=sys.stderr)
            return 1
        if a.run_tests and not _authorize_tests(m, a):
            return EXIT_AUTH
        if a.action == "verify":
            mission.evaluate(root, m, a.run_tests)
            mission._save_active(root, m)
            _print_mission(m, root)
            return 0
        m = mission.finish(root, a.run_tests)
        _print_mission(m, root)
        print("\nGenerate the receipt: `last7 receipt` (printed only; nothing is shared automatically).")
        return 0
    except mission.MissionError as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_WRITE


def _data(a, root: Path, *, for_html: bool = False) -> dict:
    m = None
    if not a.all_events:
        m = mission.active(root) or mission.latest_finished(root)
        if m and not m.get("finished_at"):
            mission.evaluate(root, m)
    return receipt.collect(root, m, for_html=for_html)


def _write_explicit(path_s: str, text: str, force: bool) -> int:
    p = Path(path_s).expanduser()
    try:
        if force and p.exists() and p.is_file() and not p.is_symlink():
            store.atomic_write(p, text)
        else:
            with p.open("x", encoding="utf-8") as file:
                file.write(text)
    except FileExistsError:
        print(f"error: {p} exists. --force only overwrites regular files.", file=sys.stderr)
        return EXIT_EXISTS
    except (OSError, store.StoreError) as exc:
        print(f"error: could not write {p}: {clean(str(exc), 150)}", file=sys.stderr)
        return EXIT_WRITE
    print(f"Wrote {p}. Review before sharing; LAST7 never uploads anything.", file=sys.stderr)
    return 0


def _report(a, root: Path, is_receipt: bool) -> int:
    if not is_receipt and (a.html or a.open):
        if not a.html or not a.output or a.format == "json":
            raise ValueError("--html requires --output PATH and cannot be combined with --format json")
        from . import html_report
        rc = _write_explicit(a.output, html_report.render(_data(a, root, for_html=True), a.detailed), a.force)
        if not rc and a.open:
            import webbrowser
            if not webbrowser.open(Path(a.output).expanduser().resolve().as_uri()):
                print("Report saved. Could not launch the default browser.", file=sys.stderr)
                return EXIT_WRITE
        return rc
    data = _data(a, root)
    if not is_receipt and not a.format and not a.output and ui.terminal_enabled():
        print(dashboard.render_report(data, a.detailed))
        return EXIT_OK
    if is_receipt and not a.include_details:
        data = receipt.shareable(data)
    text = (receipt.to_json(data) if a.format == "json" else receipt.to_markdown(data, a.detailed, local_report=not is_receipt))
    if a.output:
        rc = _write_explicit(a.output, text, a.force)
        if rc:
            return rc
    if is_receipt and a.svg:
        return _write_explicit(a.svg, receipt.to_svg(data, include_details=a.include_details), a.force)
    if not a.output:
        print(text, end="")
    return EXIT_OK


def main(cmd: str, argv: list) -> int:
    a = build(cmd).parse_args(argv)
    if cmd == "bench":
        from . import bench
        return bench.run_cli(a)
    if cmd == "support":   # retired: one voluntary-payment path only
        from . import pay
        return pay.run([] if a.open else ["--print"])
    if cmd == "demo":
        from . import demo, html_report
        records = demo.fixture()
        sections, svg = demo.run(records)
        print("\n\n".join(sections))
        if a.svg:
            rc = _write_explicit(a.svg, svg, a.force)
            if rc:
                return rc
        if a.html:
            return _write_explicit(a.html, html_report.render(records[0], True, demo=True), a.force)
        return EXIT_OK
    root = _root(a.path)
    if root is None:
        return EXIT_BAD_PATH
    try:
        if cmd == "init":
            return setup.initialize(a, setup.project(root), _confirm)
        if cmd == "settings":
            return setup.settings(setup.project(root))
        if cmd == "uninstall":
            return setup.remove_integration(a, setup.project(root), _confirm)
        if cmd == "agents":
            return _agents()
        if cmd == "guard":
            return _guard(a, root)
        if cmd == "live":
            return _live(a, root)
        if cmd == "mission":
            return _mission(a, root)
        return _report(a, root, cmd == "receipt")
    except KeyboardInterrupt:
        return 130
    except (store.StoreError, mission.MissionError, OSError, ValueError, EOFError) as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_WRITE
