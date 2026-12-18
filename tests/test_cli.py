import contextlib
import io
import os
import unittest

from last7 import cli
from tests.helpers import TempDirCase, needs_git


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class CliTests(TempDirCase):
    def test_end_to_end(self):
        self.write("app.py", "# TODO\n")
        code, out, _ = run("--path", str(self.root), "--goal", "G", "--note", "N", "--next", "X")
        self.assertEqual(code, 0)
        text = (self.root / "LAST7.md").read_text(encoding="utf-8")
        for s in ("G", "N", "X", "app.py"):
            self.assertIn(s, text)
        self.assertIn("[OK] Handoff generated", out)
        self.assertIn("[--] Git not available", out)
        self.assertNotIn("[OK] Git state collected", out)
        self.assertNotIn("LAST7.md", text.split("## 5.")[1].split("## 6.")[0])

    @needs_git
    def test_git_step_reported(self):
        self.git("init", "-q")
        self.write("a.py")
        _, out, _ = run("--path", str(self.root), "--dry-run")
        self.assertIn("[OK] Git state collected", out)

    def test_dry_run_writes_nothing(self):
        self.write("a.py")
        code, out, _ = run("--path", str(self.root), "--dry-run")
        self.assertEqual(code, 0)
        self.assertFalse((self.root / "LAST7.md").exists())
        self.assertIn("# LAST7 Handoff", out)

    def test_existing_output_protected(self):
        (self.root / "LAST7.md").write_text("old", encoding="utf-8")
        code, _, err = run("--path", str(self.root))
        self.assertEqual(code, 1)
        self.assertIn("--force", err)
        self.assertEqual((self.root / "LAST7.md").read_text(encoding="utf-8"), "old")
        code, _, _ = run("--path", str(self.root), "--force")
        self.assertEqual(code, 0)
        self.assertIn("LAST7 Handoff", (self.root / "LAST7.md").read_text(encoding="utf-8"))

    def test_custom_output(self):
        out_file = self.root / "handoff.md"
        code, _, _ = run("--path", str(self.root), "--output", str(out_file))
        self.assertEqual(code, 0)
        self.assertTrue(out_file.exists())

    def test_bad_path(self):
        code, _, err = run("--path", str(self.root / "nope"))
        self.assertEqual(code, 2)
        self.assertIn("not a directory", err)

    def test_version_and_help(self):
        code, out, _ = run("--version")
        self.assertEqual((code, out.strip()), (0, "LAST7 v0.10.0"))
        code, out, _ = run("--help")
        self.assertEqual(code, 0)
        self.assertIn("--dry-run", out)

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks")
    def test_refuses_symlink_output(self):
        target = self.write("target.txt", "keep")
        try:
            os.symlink(target, self.root / "LAST7.md")
        except OSError:
            self.skipTest("cannot create symlinks")
        code, _, _ = run("--path", str(self.root), "--force")
        self.assertEqual(code, 1)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
