import contextlib
import io
import os
from unittest import mock

from last7 import cli, gateway

from tests.helpers import TempDirCase, needs_git
from tests.test_v3 import needs_posix


@needs_git
class TryTests(TempDirCase):
    def run_try(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = cli.main(["try", "--path", str(self.root), *args])
        return rc, out.getvalue()

    def commit(self, rel, content):
        self.write(rel, content)
        self.git("add", "-A")
        self.git("commit", "-qm", "c")

    def repo(self, lines):
        self.git("init", "-q")
        # `git commit` starts detached maintenance that keeps rewriting .git after it returns,
        # which would race the read-only snapshot below.
        self.git("config", "maintenance.auto", "false")
        self.git("config", "gc.auto", "0")
        self.commit("seed.txt", "seed\n")
        for name in ("private_a.py", "private_b.py"):
            self.write(name, "".join(f"SECRET_{i} = 'hunter2-{i}'\n" for i in range(lines)))
        self.commit("seed.txt", "seed2\n")

    def snapshot(self):
        return {str(p): p.stat().st_mtime_ns for p in self.root.rglob("*")}

    @needs_posix  # recovery needs owner-only file modes
    def test_eligible_diff_is_read_only_and_summary_is_private(self):
        self.repo(600)
        before = self.snapshot()
        rc, out = self.run_try("--share")
        self.assertEqual(rc, 0)
        self.assertIn("recovery: verified", out)
        self.assertIn("not measured token", out)
        after = self.snapshot()
        changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
        self.assertEqual(changed, [])
        shared = out.split("--- optional", 1)[1]
        for leak in ("SECRET", "hunter2", "private_", str(self.root), self.root.name):
            self.assertNotIn(leak, shared)

    def test_small_diff(self):
        self.repo(2)
        rc, out = self.run_try("--share")
        self.assertEqual(rc, 0)
        self.assertIn("no eligible diff", out)
        self.assertNotIn("fewer)", out)

    def test_not_a_repository(self):
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.root.parent)}):
            rc, out = self.run_try()
        self.assertEqual(rc, 2)
        self.assertIn("needs a Git repository", out)

    def test_unverified_recovery_claims_nothing(self):
        self.repo(600)
        with mock.patch.object(gateway.reduce, "_spill", return_value=None):
            rc, out = self.run_try("--share")
        self.assertEqual(rc, 1)
        self.assertNotIn("recovery: verified", out)
        self.assertNotIn("fewer", out)
