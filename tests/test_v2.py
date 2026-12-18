import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from last7 import checkpoint, cli, detect, handoff, kit, scanner
from tests.helpers import TempDirCase, needs_git


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TaskDetectionTests(unittest.TestCase):
    def test_classification(self):
        c = scanner.classify_task
        self.assertEqual(c("a.py", "x = 1  # TODO: fix"), ("TODO", "high"))
        self.assertEqual(c("a.js", "// FIXME(bob) later"), ("FIXME", "high"))
        self.assertEqual(c("a.py", "# see the TODO list"), ("TODO", "low"))
        self.assertEqual(c("tests/test_a.py", "# TODO x"), ("TODO", "low"))
        self.assertEqual(c("README.md", "- TODO: write docs"), ("TODO", "low"))
        self.assertIsNone(c("a.py", 'msg = "# TODO inside string"'))
        self.assertIsNone(c("a.py", '_T = re.compile(r"\\b(TODO|FIXME)\\b")'))
        self.assertIsNone(c("a.py", "def todo_fn(): pass  "))

    def test_scan_reports_ignored_mentions(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        root = Path(d.name)
        (root / "a.py").write_text('x = "TODO"\n# TODO real\n', encoding="utf-8")
        r = scanner.scan(root)
        self.assertEqual(r["todo_total"], 1)
        self.assertEqual(r["ignored_mentions"], 1)


class ContextTests(TempDirCase):
    def ctx(self, **kw):
        self.write("a.py", "# TODO x\n")
        scan = scanner.scan(self.root)
        now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        return handoff.build_context(scan, None, goal="G", notes=["N1"], nexts=["X1"],
                                     claims=["tests pass"], root=self.root, now=now, **kw)

    def test_json_schema_and_markdown_consistency(self):
        ctx = self.ctx()
        data = json.loads(handoff.to_json(ctx))
        self.assertEqual((data["schema"], data["schema_version"]), ("last7.handoff", "1.0"))
        for key in ("project", "git", "changed_files", "tasks", "user_context",
                    "unverified_claims", "next_actions", "warnings", "resume_instructions"):
            self.assertIn(key, data)
        md = handoff.to_markdown(ctx)
        for s in ("G", "N1", "X1", "tests pass", "a.py:1"):
            self.assertIn(s, md)
        self.assertEqual(data["user_context"]["goal"], "G")
        self.assertEqual(data["next_actions"]["user"], ["X1"])
        self.assertEqual(data["unverified_claims"], ["tests pass"])

    def test_compact_keeps_essentials(self):
        full, small = self.ctx(), self.ctx(compact=True)
        self.assertTrue(small["compact"])
        self.assertEqual(small["structure"], [])
        for key in ("changed_files", "user_context", "next_actions", "unverified_claims"):
            self.assertEqual(small[key], full[key])
        self.assertLess(len(handoff.to_markdown(small)), len(handoff.to_markdown(full)))

    def test_control_chars_and_secrets_filtered_in_both_formats(self):
        self.write("a.py", "x\n")
        scan = scanner.scan(self.root)
        ctx = handoff.build_context(scan, None, goal="\x1b[31mred\x1b[0m token=abc123supersecret",
                                    root=self.root)
        for text in (handoff.to_markdown(ctx), handoff.to_json(ctx)):
            self.assertNotIn("\x1b", text)
            self.assertNotIn("abc123supersecret", text)

    def test_no_completion_inference(self):
        md = handoff.to_markdown(self.ctx())
        self.assertIn("does not prove any task is complete", md)

    def test_detection_needs_evidence(self):
        self.write("package.json", json.dumps({"dependencies": {"react": "1"}, "scripts": {"test": "x"}}))
        self.write("src/index.js", "x\n")
        self.write("pyproject.toml", '[project]\nname="x"\ndependencies=["flask>=2"]\n[tool.pytest.ini_options]\n')
        self.write("go.mod", "module x\n")
        self.write("CLAUDE.md", "hi\n")
        d = detect.detect(self.root, ["package.json", "src/index.js", "pyproject.toml", "go.mod", "CLAUDE.md"])
        fw = {f["name"] for f in d["frameworks"]}
        self.assertEqual(fw, {"React", "Flask"})
        self.assertNotIn("Django", fw)
        self.assertIn("Go", {s["name"] for s in d["stacks"]})
        self.assertIn("src/index.js", d["entry_points"])
        self.assertIn("CLAUDE.md", d["agent_files"])
        self.assertTrue(d["test_config"])


class CliTests(TempDirCase):
    def test_formats_and_overwrite_protection(self):
        self.write("a.py", "# TODO x\n")
        code, out, _ = run("--path", str(self.root), "--format", "both", "--goal", "G")
        self.assertEqual(code, 0)
        md, js = self.root / "LAST7.md", self.root / "LAST7.json"
        self.assertTrue(md.exists() and js.exists())
        self.assertEqual(json.loads(js.read_text())["user_context"]["goal"], "G")
        js.write_text("keep")
        code, _, err = run("--path", str(self.root), "--format", "both")
        self.assertEqual(code, 1)
        self.assertEqual(js.read_text(), "keep")
        # no partial writes: existing JSON blocks before markdown is rewritten
        self.assertIn("# LAST7 Handoff", md.read_text())

    def test_outputs_excluded_from_scan(self):
        self.write("a.py", "x\n")
        run("--path", str(self.root), "--format", "both")
        code, out, _ = run("--path", str(self.root), "--format", "both", "--force", "--dry-run")
        structure = out.split("## 5.")[1].split("## 6.")[0]
        self.assertNotIn("LAST7.md", structure)
        self.assertNotIn("LAST7.json", structure)

    def test_json_dry_run_valid(self):
        self.write("a.py", "x\n")
        code, out, _ = run("--path", str(self.root), "--format", "json", "--compact", "--dry-run")
        body = out[out.index("{"):out.rindex("}") + 1]
        self.assertTrue(json.loads(body)["compact"])

    def test_doctor(self):
        code, out, _ = run("doctor", "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("Python", out)
        self.assertIn("AI agents executed by LAST7: 0", out)
        self.assertIn("Quick start:", out)

    def test_doctor_install_checks_carry_fixes_and_never_need_network(self):
        from unittest import mock
        from last7 import doctor
        with mock.patch("shutil.which", return_value=None):
            msgs = [m for _, m in doctor.install_checks()]
        if os.name == "nt":
            self.assertTrue(any("last7.exe" in m and "py -m last7" in m for m in msgs))
        else:
            self.assertTrue(any(".local/bin" in m and "python3 -m last7" in m for m in msgs))
        with mock.patch("platform.system", return_value="Linux"):
            self.assertTrue(any("not verified" in m for _, m in doctor.install_checks()))
        with mock.patch("sys.version_info", type("V", (tuple,), {"major": 3, "minor": 9, "micro": 1})((3, 9, 1))):
            res = doctor.run_checks(self.root)
        self.assertEqual(res[0][0], "fail"); self.assertIn("Fix: install Python 3.10+", res[0][1])

    def test_no_color_when_not_a_tty(self):
        _, out, _ = run("doctor", "--path", str(self.root))
        self.assertNotIn("\x1b", out)


class CheckpointTests(TempDirCase):
    def make(self, **kw):
        self.write("a.py", "x\n")
        scan = scanner.scan(self.root)
        return checkpoint.create(self.root, scan, None, **kw)

    def test_create_list_resume(self):
        self.write("a.py", "x\n")
        code, out, _ = run("checkpoint", "--path", str(self.root), "--goal", "Ship",
                           "--note", "n1", "--next", "do x", "--claim", "tests pass")
        self.assertEqual(code, 0)
        self.assertIn(".last7", out)
        code, out, _ = run("checkpoints", "--path", str(self.root))
        self.assertIn("Ship", out)
        code, out, _ = run("resume", "--path", str(self.root))
        self.assertEqual(code, 0)
        for s in ("Ship", "n1", "do x", "tests pass", "untrusted data"):
            self.assertIn(s, out)
        self.assertEqual(sorted(p.name for p in self.root.iterdir() if p.is_file()), ["a.py"])

    def test_collision_and_preservation(self):
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.write("a.py", "x\n")
        scan = scanner.scan(self.root)
        a = checkpoint.create(self.root, scan, None, goal="one", now=now)
        b = checkpoint.create(self.root, scan, None, goal="two", now=now)
        self.assertNotEqual(a, b)
        self.assertEqual(len(list(a.parent.glob("*.json"))), 2)
        self.assertIn("one", a.read_text())

    def test_malformed_checkpoint_handled(self):
        good = self.make(goal="ok")
        bad = good.parent / "20990101T000000Z-deadbeef.json"
        bad.write_text("{not json")
        code, out, err = run("checkpoints", "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("skipped", err)
        code, out, err = run("resume", "--path", str(self.root))
        self.assertEqual(code, 0)
        self.assertIn("ok", out)
        code, _, err = run("resume", "--path", str(self.root), "--id", "20990101T000000Z-deadbeef")
        self.assertEqual(code, 4)

    def test_wrong_schema_and_types_rejected(self):
        good = self.make()
        d = json.loads(good.read_text())
        d["notes"] = "not a list"
        good.write_text(json.dumps(d))
        with self.assertRaises(checkpoint.CheckpointError):
            checkpoint.load(self.root, good.stem)

    def test_unsafe_id_rejected(self):
        for bad in ("../../etc/passwd", "x/../y", "..", ""):
            code, _, err = run("resume", "--path", str(self.root), "--id", bad)
            self.assertEqual(code, 4)

    def test_symlinked_dir_refused(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (self.root / ".last7").symlink_to(outside.name)
        self.write("a.py", "x\n")
        code, _, err = run("checkpoint", "--path", str(self.root))
        self.assertEqual(code, 3)
        self.assertEqual(list(Path(outside.name).iterdir()), [])

    def test_resume_sanitizes_stored_text(self):
        good = self.make()
        d = json.loads(good.read_text())
        d["goal"] = "\x1b]0;pwn\x07 hello token=abc123supersecret"
        good.write_text(json.dumps(d))
        _, out, _ = run("resume", "--path", str(self.root))
        self.assertNotIn("\x1b", out)
        self.assertNotIn("abc123supersecret", out)

    def test_resume_labels_unsigned_notes_before_showing_them(self):
        good = self.make(notes=["unsigned marker"])
        _, out, _ = run("resume", "--path", str(self.root), "--id", good.stem)
        self.assertIn("Developer notes (unverified)", out)
        self.assertLess(out.index("unsigned checkpoint"), out.index("unsigned marker"))

    def test_oversize_checkpoint_and_invalid_id_are_rejected(self):
        good = self.make()
        with self.assertRaises(checkpoint.CheckpointError):
            checkpoint.load(self.root, good.stem + "\n")
        good.write_bytes(b" " * (checkpoint.MAX_BYTES + 1))
        with self.assertRaises(checkpoint.CheckpointError):
            checkpoint.load(self.root, good.stem)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires a POSIX FIFO")
    def test_non_regular_checkpoint_is_refused(self):
        good = self.make()
        good.unlink()
        os.mkfifo(good)
        with self.assertRaises(checkpoint.CheckpointError):
            checkpoint.load(self.root, good.stem)

    def test_checkpoint_dir_not_scanned(self):
        self.make(goal="TODO in checkpoint")
        r = scanner.scan(self.root)
        self.assertFalse(any(f.startswith(".last7") for f in r["files"]))

    @needs_git
    def test_resume_reports_drift(self):
        self.write("a.py", "x\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", ".")
        self.git("commit", "-qm", "one")
        run("checkpoint", "--path", str(self.root))
        self.write("b.py", "y\n")
        self.git("add", ".")
        self.git("commit", "-qm", "two")
        _, out, _ = run("resume", "--path", str(self.root))
        self.assertIn("Drift:", out)
        self.assertIn("verify before trusting", out)


class AgentKitTests(TempDirCase):
    def test_counts_and_structure(self):
        self.assertEqual(len(kit.AGENTS), 7)
        self.assertEqual(len(kit.SKILLS), 8)
        claude, codex = kit.files_for("claude"), kit.files_for("codex")
        self.assertEqual(len(claude), 15)
        self.assertEqual(len(codex), 15)
        for n in kit.AGENTS:
            text = claude[f".claude/agents/{n}.md"]
            self.assertRegex(text, rf"^---\nname: {n}\ndescription: [^\n]+\ntools: Read, Grep, Glob\n---\n")
            self.assertNotIn("model:", text)
            for h in ("Purpose", "Invocation conditions", "Inputs", "Responsibilities",
                      "Constraints", "Expected output", "Evidence requirements"):
                self.assertIn(h, text)
            toml = codex[f".codex/agents/{n}.toml"]
            self.assertIn(f'name = "{n}"', toml)
            self.assertIn("developer_instructions", toml)
            self.assertNotIn("model =", toml)
        self.assertNotIn("Edit", "".join(claude[f".claude/agents/{n}.md"].split("tools:")[1].split("\n")[0]
                                         for n in kit.AGENTS))

    def test_toml_parses_when_available(self):
        try:
            import tomllib
        except ImportError:
            self.skipTest("tomllib needs Python 3.11+")
        for rel, text in kit.files_for("codex").items():
            if rel.endswith(".toml"):
                d = tomllib.loads(text)
                self.assertTrue(d["name"] and d["description"] and d["developer_instructions"])

    def test_skills_have_required_sections_and_valid_frontmatter(self):
        for provider in ("claude", "codex"):
            for rel, text in kit.files_for(provider).items():
                if not rel.endswith("SKILL.md"):
                    continue
                m = re.match(r"^---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\n(.*?)---\n", text, re.S)
                self.assertTrue(m, rel)
                self.assertNotIn(": ", m.group(2), rel)  # plain YAML scalar must stay valid
                self.assertTrue(rel.split("/")[-2] == m.group(1))
                for h in ("When to use", "Workflow", "Output", "If something fails", "Security constraints"):
                    self.assertIn(h, text, rel)
        c = kit.files_for("claude")
        self.assertIn("disable-model-invocation: true", c[".claude/skills/last7-capture/SKILL.md"])
        self.assertIn("disable-model-invocation: true", c[".claude/skills/last7-checkpoint/SKILL.md"])
        self.assertNotIn("disable-model-invocation", c[".claude/skills/last7-verify/SKILL.md"])

    def test_install_never_overwrites(self):
        existing = self.root / ".claude/agents/last7-bug-hunter.md"
        existing.parent.mkdir(parents=True)
        existing.write_text("mine")
        code, out, _ = run("kit", "install", "--dest", str(self.root), "--provider", "both")
        self.assertEqual(code, 0)
        self.assertEqual(existing.read_text(), "mine")
        self.assertIn("skipped 1 existing", out)
        self.assertTrue((self.root / ".agents/skills/last7-compact/SKILL.md").exists())
        self.assertTrue((self.root / ".codex/agents/last7-resume-strategist.toml").exists())

    def test_install_dry_run_writes_nothing(self):
        run("kit", "install", "--dest", str(self.root), "--dry-run")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_committed_kit_matches_generator(self):
        base = Path(__file__).resolve().parent.parent / "agent-kit"
        if not base.is_dir():
            self.skipTest("agent-kit/ not present (installed package)")
        for provider in ("claude", "codex"):
            for rel, text in kit.files_for(provider).items():
                self.assertEqual((base / provider / rel).read_text(encoding="utf-8"), text, rel)


class PrivacyRegressionTests(unittest.TestCase):
    def test_new_secret_shapes(self):
        from last7.privacy import redact
        self.assertNotIn("abcdefghij1234", redact("k=sk_live_abcdefghij1234"))
        self.assertNotIn("AIza" + "A" * 35, redact("AIza" + "A" * 35))

    def test_sensitive_names(self):
        from last7.privacy import is_sensitive_path
        for p in ("a/terraform.tfstate", "x.tfvars", ".last7/checkpoints/a.json", "kubeconfig"):
            self.assertTrue(is_sensitive_path(p), p)


if __name__ == "__main__":
    unittest.main()
