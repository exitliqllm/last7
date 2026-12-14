"""Command-line interface for LAST7."""
import argparse
import os
import sys
from pathlib import Path
from typing import Optional

from . import TAGLINE, __version__, checkpoint, cli3, continuity, doctor, git, handoff, kit, scanner, ui
from .handoff import clean

EXIT_OK, EXIT_EXISTS, EXIT_BAD_PATH, EXIT_WRITE, EXIT_CHECKPOINT = 0, 1, 2, 3, 4
TM_COMMANDS = {"record", "snapshot", "timeline", "rewind", "replay", "timemachine-demo"}
SUBCOMMANDS = {"checkpoint", "checkpoints", "resume", "doctor", "kit"}


def _context_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--path", default=".", help="project directory (default: current)")
    p.add_argument("--goal", help="current objective")
    p.add_argument("--note", action="append", default=[], help="important context (repeatable)")
    p.add_argument("--next", action="append", default=[], dest="next_steps",
                   help="next action (repeatable)")
    p.add_argument("--claim", action="append", default=[],
                   help="a claim you have not verified, e.g. 'tests pass' (repeatable)")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="last7",
        description=f"{TAGLINE} Start with last7 try (read-only preview), then last7 doctor. "
                    "Run last7 alone for intelligence status. Workflows: preserve, continue, share.",
        epilog="More commands: try, status, preserve, continue, share, handoff, record, snapshot, timeline, rewind, replay, timemachine-demo, demo, support, buy, value, believer, receipt, checkpoint, checkpoints, resume, doctor, kit, settings, uninstall, guard, mission, bench "
               "(see `last7 <cmd> --help`)",
    )
    p.add_argument("--version", action="version", version=f"LAST7 v{__version__}")
    _context_args(p)
    p.add_argument("--output", help="output file (default: <path>/LAST7.md)")
    p.add_argument("--format", choices=["markdown", "json", "both"], default="markdown",
                   help="handoff format (default: markdown)")
    p.add_argument("--compact", action="store_true", help="shorter handoff")
    p.add_argument("--dry-run", action="store_true", help="print the handoff; write nothing")
    p.add_argument("--force", action="store_true", help="overwrite an existing handoff")
    return p


def _sub_parser(cmd: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=f"last7 {cmd}")
    if cmd == "checkpoint":
        _context_args(p)
    elif cmd in ("checkpoints", "doctor"):
        p.add_argument("--path", default=".")
    elif cmd == "resume":
        p.add_argument("--path", default=".")
        p.add_argument("--id", help="checkpoint id (default: newest)")
    elif cmd == "kit":
        p.add_argument("action", choices=["list", "install"])
        p.add_argument("--provider", choices=["claude", "codex", "both"], default="both")
        p.add_argument("--dest", default=".", help="project directory to install into")
        p.add_argument("--dry-run", action="store_true")
    return p


def _root(path: str) -> Optional[Path]:
    root = Path(path).expanduser()
    if not root.is_dir():
        print(f"error: not a directory: {path}", file=sys.stderr)
        return None
    return root.resolve()


def _outputs(root: Path, args) -> list:
    base = Path(args.output).expanduser() if args.output else root / "LAST7.md"
    if args.format == "markdown":
        return [(base, "markdown")]
    if args.format == "json":
        return [(base if args.output else root / "LAST7.json", "json")]
    return [(base, "markdown"), (base.with_suffix(".json"), "json")]


def _handoff(args) -> int:
    root = _root(args.path)
    if root is None:
        return EXIT_BAD_PATH
    outs = _outputs(root, args)
    if not args.dry_run:
        for path, _ in outs:
            if os.path.lexists(path):
                if path.is_symlink():
                    print(f"error: refusing to write through symlink: {path}", file=sys.stderr)
                    return EXIT_EXISTS
                if not args.force:
                    print(f"error: {path} already exists. Use --force to overwrite.", file=sys.stderr)
                    return EXIT_EXISTS
        # Both outputs must be unambiguous before any file is written.
        if len({p.resolve() for p, _ in outs}) != len(outs):
            print("error: markdown and json outputs resolve to the same file", file=sys.stderr)
            return EXIT_EXISTS

    print(ui.banner())
    scan = scanner.scan(root, skip=[p for p, _ in outs])
    print(ui.status("ok", "Project structure scanned"))
    git_info = git.collect(root)
    print(ui.status("ok", "Git state collected") if git_info
          else ui.status("skip", "Git not available (skipped)"))
    print(ui.status("ok", "Task locations identified (heuristic)"))
    ctx = handoff.build_context(scan, git_info, args.goal, args.note, args.next_steps,
                                args.claim, root=root, compact=args.compact)
    print(ui.status("ok", "Privacy filters applied"))
    texts = {"markdown": handoff.to_markdown(ctx), "json": handoff.to_json(ctx)}
    for w in ctx["warnings"]:
        print(ui.status("warn", w))

    if args.dry_run:
        print(ui.status("ok", "Handoff generated (dry run)") + "\n")
        for _, kind in outs:
            print(texts[kind])
        print("Dry run: nothing was written.")
        return EXIT_OK
    for path, kind in outs:
        try:
            path.write_text(texts[kind], encoding="utf-8")
        except OSError as exc:
            print(f"error: could not write {path}: {exc}", file=sys.stderr)
            return EXIT_WRITE
    print(ui.status("ok", "Handoff generated"))
    for path, kind in outs:
        print(f"\nSaved: {path} ({len(texts[kind])} characters)")
    print("Review before sharing: secret detection is not perfect.")
    for line in ui.engines_summary(len(kit.AGENTS), len(kit.SKILLS)):
        print(ui.paint(line, "dim"))
    print("\nNew agent. Same mission.")
    return EXIT_OK


def _checkpoint(args) -> int:
    root = _root(args.path)
    if root is None:
        return EXIT_BAD_PATH
    scan = scanner.scan(root)
    git_info = git.collect(root)
    try:
        path = checkpoint.create(root, scan, git_info, args.goal, args.note,
                                 args.next_steps, args.claim)
    except (checkpoint.CheckpointError, OSError) as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_WRITE
    print(ui.status("ok", f"Checkpoint saved: {path.relative_to(root)}"))
    print("Recommended: add `.last7/` to your .gitignore (LAST7 does not edit it).")
    print("No source code was read into the checkpoint or modified.")
    return EXIT_OK


def _checkpoints(args) -> int:
    root = _root(args.path)
    if root is None:
        return EXIT_BAD_PATH
    try:
        good, bad = checkpoint.list_all(root)
    except checkpoint.CheckpointError as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_CHECKPOINT
    if not good and not bad:
        print("No checkpoints. Create one with `last7 checkpoint`.")
    for cp in good:
        g = cp.get("git") or {}
        print(f"{clean(cp['id'], 40)}  {clean(cp['created_at'], 25)}  "
              f"{clean(g.get('branch') or '-', 30)}@{clean(g.get('commit') or '-', 10)}  "
              f"{clean(cp.get('goal') or '', 50)}")
    for name, problem in bad:
        print(ui.status("warn", f"skipped {name}: {problem}"), file=sys.stderr)
    return EXIT_OK


def _resume(args) -> int:
    root = _root(args.path)
    if root is None:
        return EXIT_BAD_PATH
    try:
        if args.id:
            cp = checkpoint.load(root, args.id)
        else:
            good, bad = checkpoint.list_all(root)
            for name, problem in bad:
                print(ui.status("warn", f"skipped {name}: {problem}"), file=sys.stderr)
            if not good:
                print("error: no valid checkpoint found. Create one with `last7 checkpoint`.",
                      file=sys.stderr)
                return EXIT_CHECKPOINT
            cp = good[0]
    except checkpoint.CheckpointError as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_CHECKPOINT
    same = cp["project"].get("identity") == checkpoint.identity(root)
    print(ui.banner())
    for line in checkpoint.render_resume(cp, git.collect(root), same):
        print(line)
    return EXIT_OK


def _doctor(args) -> int:
    root = Path(args.path).expanduser().resolve()
    print(ui.banner())
    results = doctor.run_checks(root)
    for level, msg in results:
        print(ui.status(level, msg))
    for line in ui.engines_summary(len(kit.AGENTS), len(kit.SKILLS)):
        print(line)
    bad = any(level == "fail" for level, _ in results)
    print("\n" + (doctor.quick_start() if not bad else "Fix the item(s) marked FAIL above, then run `last7 doctor` again."))
    return 1 if bad else EXIT_OK


def _kit(args) -> int:
    if args.action == "list":
        print("Agents (read-only: Read, Grep, Glob): " + ", ".join(kit.AGENTS))
        print("Skills: " + ", ".join(kit.SKILLS))
        print("Install into a project: last7 kit install --provider claude|codex|both [--dry-run]")
        print("Nothing is installed automatically. Global settings are never modified.")
        return EXIT_OK
    root = _root(args.dest)
    if root is None:
        return EXIT_BAD_PATH
    providers = ["claude", "codex"] if args.provider == "both" else [args.provider]
    try:
        written, skipped = kit.install(root, providers, args.dry_run)
    except OSError as exc:
        print(f"error: {clean(str(exc), 200)}", file=sys.stderr)
        return EXIT_WRITE
    verb = "Would write" if args.dry_run else "Wrote"
    print(f"{verb} {len(written)} file(s); skipped {len(skipped)} existing (never overwritten).")
    for rel in written:
        print(f"  + {rel}")
    for rel in skipped:
        print(f"  = {rel} (exists)")
    return EXIT_OK


def main(argv: Optional[list] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] == "status":
        from . import intel
        return intel.run(argv[1:])
    if argv[0] == "quota":
        from . import quota
        return quota.run(argv[1:])
    if argv[0] == "value":
        from . import value
        return value.run(argv[1:])
    if argv[0] == "try":
        from . import trial
        return trial.run(argv[1:])
    if argv[0] == "buy":
        from . import pay
        return pay.run(argv[1:])
    if argv[0] == "believer":
        from . import believer
        return believer.run(argv[1:])
    if argv[0] == "preserve":
        snap = "--snapshot" in argv
        args = _sub_parser("checkpoint").parse_args([x for x in argv[1:] if x != "--snapshot"])
        args.note = args.note + continuity.mission_notes(Path(args.path).expanduser())
        rc = _checkpoint(args)
        return continuity.snapshot_after(args.path, rc) if snap else rc
    if argv[0] == "continue":
        return continuity.run_continue(argv[1:])
    if argv[0] == "share":
        return continuity.run_share(argv[1:])
    if argv[0] == "handoff":
        return _handoff(build_parser().parse_args(argv[1:]))
    if argv and argv[0] in TM_COMMANDS:
        from . import timemachine
        return timemachine.run(argv[0], argv[1:])
    if argv and argv[0] in cli3.COMMANDS:
        return cli3.main(argv[0], argv[1:])
    if argv and argv[0] in SUBCOMMANDS:
        cmd = argv[0]
        args = _sub_parser(cmd).parse_args(argv[1:])
        return {"checkpoint": _checkpoint, "checkpoints": _checkpoints, "resume": _resume,
                "doctor": _doctor, "kit": _kit}[cmd](args)
    return _handoff(build_parser().parse_args(argv))
