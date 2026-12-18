"""Mission 14.1: format-aware git diff / git log and pytest -v folding. Synthetic data only."""
import re
import os
import unittest
from pathlib import Path

from last7 import reduce

REF = "/p/.last7/runtime/spill/0123456789abcdef01234567.txt"


def diff(nfiles=8, lines=60):
    out = []
    for f in range(nfiles):
        out += [f"diff --git a/src/m{f}.py b/src/m{f}.py", "index 1111111..2222222 100644", f"--- a/src/m{f}.py", f"+++ b/src/m{f}.py", "@@ -1,5 +1,%d @@ def f()" % lines]
        out += [" context line %d" % i for i in range(3)] + ["-removed_%d_marker" % f] + ["+added line %d of file %d" % (i, f) for i in range(lines)]
    return "\n".join(out) + "\n"


def log(n=12):
    out = []
    for i in range(n):
        out += [f"commit {i:040x}", "Author: A <a@x>", "Date:   Mon Jan 1 00:00:00 2026", "", f"    subject number {i}", ""]
        out += ["    body line %d %s" % (j, "x" * 80) for j in range(6)] + [""]
        out += [f" f{k}.py | {k + 1} ++" for k in range(9)] + [" 9 files changed, 45 insertions(+)", ""]
    return "\n".join(out)


NO_REDUCTION = "output reduction is unsupported on Windows: the owner-only spill file cannot be verified"


class Git(unittest.TestCase):
    def test_dense_diff_of_modified_files_is_delivered_untouched(self):
        self.assertIsNone(reduce.reduce(diff(), REF, 0))

    def test_diff_keeps_every_file_hunk_deletion_and_signature(self):
        small = diff(8, 3)
        new = ["diff --git a/big.go b/big.go", "new file mode 100644", "--- /dev/null", "+++ b/big.go", "@@ -0,0 +1,400 @@"]
        new += ["+// filler %d %s" % (i, "y" * 60) for i in range(200)] + ["+func Handle(ctx Context) error {"] + ["+// filler %d %s" % (i, "y" * 60) for i in range(200)]
        t = small + "\n".join(new) + "\n"
        t += "diff --git a/old.png b/new.png\nsimilarity index 90%\nrename from old.png\nrename to new.png\nBinary files a/old.png and b/new.png differ\n" * 2
        v = reduce.reduce(t, REF, 0)
        self.assertIsNotNone(v)
        self.assertLess(len(v), len(t) / 2)
        self.assertRegex(v, r"\+\d+: func Handle\(ctx Context\) error \{")
        self.assertEqual(v.count("rename from old.png"), 2)
        self.assertEqual(v.count("Binary files"), 2)
        for f in range(8):
            self.assertRegex(v, rf"-\d+: removed_{f}_marker")
            self.assertRegex(v, rf"\+\d+: added line 2 of file {f}\b")
        self.assertIn("diff --git a/big.go b/big.go", v)
        self.assertIn(REF, v)

    def test_new_file_keeps_meaningful_lines_folds_repeats_and_names_the_range(self):
        code = ["+def handle(x):", "+    if x < 0:", "+        raise ValueError(x)", "+    total = x * 7 + offset", "+    return total"]
        body = code[:2] + ["+", "+# a comment"] * 20 + ["+    {\"id\": %d, \"name\": \"n%d\"}," % (i, i) for i in range(150)] + code[2:]
        new = ["diff --git a/new.py b/new.py", "new file mode 100644", "--- /dev/null", "+++ b/new.py", "@@ -0,0 +1,%d @@" % len(body)] + body
        mod = diff(2, 2)
        t = mod + "\n".join(new) + "\n" + "".join("diff --git a/pad%d b/pad%d\nnew file mode 100644\n@@ -0,0 +1,40 @@\n" % (i, i) + "".join("+pad %d %d %s\n" % (i, k, "p" * 90) for k in range(40)) for i in range(4))
        v = reduce.reduce(t, REF, 0)
        self.assertIsNotNone(v)
        for line in code:
            self.assertRegex(v, r"\+\d+: " + re.escape(line[1:]))
        self.assertLessEqual(v.count('{"id"'), reduce.SHAPE_REPEATS)
        self.assertRegex(v, r"the file is lines \d+-\d+ of the full output")

    def test_output_over_the_host_limit_gets_a_budgeted_view_instead_of_fail_open(self):
        t = diff(40, 60)
        self.assertGreater(len(t), reduce.HOST_LIMIT)
        v = reduce.reduce(t, REF, 0)
        self.assertIsNotNone(v)
        for f in range(40):
            self.assertIn(f"diff --git a/src/m{f}.py b/src/m{f}.py", v)
            self.assertRegex(v, rf"-\d+: removed_{f}_marker")

    def test_line_numbers_on_kept_lines_match_the_real_files(self):
        """Independent check against git: every numbered line of the view sits at that number in the head (+, context) or base (-) file."""
        import subprocess
        import tempfile
        from importlib import util
        fx_path = Path(__file__).resolve().parent.parent / "benchmarks" / "challenges"
        for name in ("diff-review", "diff-review-b"):
            spec = util.spec_from_file_location("fx_" + name.replace("-", "_"), fx_path / name / "fixture.py")
            fx = util.module_from_spec(spec)
            spec.loader.exec_module(fx)
            d = tempfile.mkdtemp()
            fx.build(d)
            diff = subprocess.run(["git", "diff", "review-base", "review-head"], cwd=d, capture_output=True, text=True).stdout
            view = reduce.reduce(diff, REF, 0)
            self.assertIsNotNone(view, name)
            cur, checked = None, 0
            for l in view.split("\n"):
                if l.startswith("diff --git"):
                    cur = l.split(" b/")[1]
                m = re.match(r"([+ -])(\d+): (.*)$", l)
                if cur and m:
                    rev = "review-base" if m[1] == "-" else "review-head"
                    lines = subprocess.run(["git", "show", f"{rev}:{cur}"], cwd=d, capture_output=True, text=True).stdout.split("\n")
                    self.assertEqual(lines[int(m[2]) - 1], m[3], (name, cur, l))
                    checked += 1
            self.assertGreater(checked, 20)

    @unittest.skipIf(os.name == "nt", NO_REDUCTION)
    def test_hook_spill_recovers_the_original_exactly(self):
        import tempfile
        from pathlib import Path
        t = "diff --git a/a b/a\n@@ -1 +1 @@\n-x\n+y\n" + diff(2, 1) + "".join("diff --git a/n%d b/n%d\nnew file mode 100644\n@@ -0,0 +1,50 @@\n" % (i, i) + "".join("+z%d %s\n" % (k, "q" * 90) for k in range(50)) for i in range(4))
        root = tempfile.mkdtemp()
        out = reduce.post({"tool_name": "Bash", "tool_input": {"command": "git diff"}, "tool_response": {"stdout": t, "stderr": ""}}, Path(root))
        view = out["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
        spill = view.rsplit("Full output: ", 1)[1].rstrip("]\n")
        self.assertEqual(Path(spill).read_text(), t)

    def test_diff_fails_open_on_malformed_input(self):
        self.assertIsNone(reduce._git_diff(["junk", "diff --git a/x b/x", "diff --git a/y b/y"]))

    def test_log_keeps_every_commit_and_subject(self):
        t = log()
        v = reduce.reduce(t, REF, 0)
        self.assertLess(len(v), len(t))
        for i in range(12):
            self.assertIn(f"commit {i:040x}", v)
            self.assertIn(f"subject number {i}", v)
            self.assertIn("9 files changed", v)

    def test_pytest_verbose_pass_folds_but_failures_survive(self):
        ls = ["tests/t.py::test_%d PASSED [%3d%%]" % (i, i) for i in range(200)]
        ls[50] = "tests/t.py::test_50 FAILED [ 25%]"
        ls[60] = "tests/t.py::test_60 SKIPPED [ 30%]"
        t = "\n".join(ls + ["== 1 failed, 197 passed in 1s =="])
        v = reduce.reduce(t, REF, 0)
        self.assertIn("test_50 FAILED", v)
        self.assertIn("test_60 SKIPPED", v)
        self.assertIn("197 passed", v)
        self.assertLess(len(v), len(t) / 3)


if __name__ == "__main__":
    unittest.main()
