import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from last7 import cli


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)

    def preserve(self):
        return run(["preserve", "--path", str(self.root), "--goal", "ship parser",
                    "--note", "blocked on flaky test", "--next", "fix test", "--claim", "tests pass"])

    def test_preserve_then_continue(self):
        self.assertEqual(self.preserve()[0], 0)
        code, out, _ = run(["continue", "--path", str(self.root), "--for", "codex"])
        self.assertEqual(code, 0)
        for needle in ("Codex", "ship parser", "blocked on flaky test", "fix test",
                       "NOT VERIFIED: tests pass", "untrusted"):
            self.assertIn(needle, out)
        self.assertEqual(len(list((self.root / ".last7" / "checkpoints").iterdir())), 1)

    def test_continue_missing_data_fails_safely(self):
        code, out, err = run(["continue", "--path", str(self.root)])
        self.assertEqual((code, out), (4, ""))
        self.assertIn("last7 preserve", err)

    def test_continue_output_no_overwrite(self):
        self.preserve()
        target = self.root / "h.md"
        self.assertEqual(run(["continue", "--path", str(self.root), "--output", str(target)])[0], 0)
        self.assertNotEqual(run(["continue", "--path", str(self.root), "--output", str(target)])[0], 0)

    def test_share_preview_private_and_requires_approval(self):
        (self.root / "secret.py").write_text("API_KEY='sk-abcdefghijklmnop1234'\n")
        code, out, _ = run(["share", "--path", str(self.root)])
        self.assertEqual(code, 0)
        self.assertIn("Preview only", out)
        for bad in (str(self.root), str(Path.home()), "sk-abcdef", "secret.py"):
            self.assertNotIn(bad, out)
        target = self.root / "share.md"
        run(["share", "--path", str(self.root), "--approve"])  # no --output: stays preview
        self.assertFalse(target.exists())
        self.assertEqual(run(["share", "--path", str(self.root), "--approve", "--output", str(target)])[0], 0)
        self.assertTrue(target.exists())
        self.assertNotIn(str(self.root), target.read_text())

    def test_bare_status_recommends_preserve_and_compat(self):
        old = os.getcwd()
        os.chdir(self.root)
        try:
            code, out, _ = run([])
        finally:
            os.chdir(old)
        self.assertEqual(code, 0)
        self.assertIn("last7 preserve", out)
        self.assertEqual(run(["checkpoint", "--path", str(self.root)])[0], 0)
        self.assertEqual(run(["resume", "--path", str(self.root)])[0], 0)


if __name__ == "__main__":
    unittest.main()


class ReleaseTests(unittest.TestCase):
    def test_preserve_snapshot_is_explicit(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.py").write_text("print(1)\n")
            self.assertEqual(run(["preserve", "--path", d])[0], 0)
            self.assertFalse((Path(d) / ".last7" / "timeline").exists())
            code, out, _ = run(["preserve", "--path", d, "--snapshot"])
            self.assertEqual(code, 0)
            self.assertIn("Snapshot", out)
            self.assertTrue((Path(d) / ".last7" / "timeline").is_dir())

    def test_version(self):
        from last7 import __version__
        self.assertEqual(__version__, "0.10.0")
