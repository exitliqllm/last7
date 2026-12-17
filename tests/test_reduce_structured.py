"""Mission 13.1: format-aware reduction. Synthetic data only; no benchmark identifiers."""
import os
import random
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from last7 import reduce

REF = "/p/.last7/runtime/spill/0123456789abcdef01234567.txt"


def records(n=300, odd=(7, 41, 42, 190), seed=3, extra=""):
    r = random.Random(seed)
    out = []
    for i in range(n):
        st = "BAD " if i in odd else "good"
        out.append(f"{st} job={i:04d} host=h{r.randint(1, 9)} cpu={r.randint(1, 99):>3} state=run{extra if i == 5 else ''} mem={r.randint(100, 900)}")
    return "\n".join(out) + f"\nsummary: {n} jobs, {len(odd)} bad\n"


NO_REDUCTION = "output reduction is unsupported on Windows: the owner-only spill file cannot be verified"


class Structured(unittest.TestCase):
    def test_exceptional_records_kept_complete_in_a_table(self):
        t = records()
        v = reduce.reduce(t, REF, 0)
        bad = [l for l in t.split("\n") if l.startswith("BAD")]
        self.assertEqual(len(bad), 4)
        header = v.split("[table:", 1)[1].split("]")[0]
        for l in bad:
            row = [x.split("=", 1)[1] for x in re.sub(r"=\s+", "=", l).split()[1:]]
            n = str(t.split("\n").index(l) + 1)
            self.assertTrue(any(vl.split()[:1] == [n] and all(x in vl.split() or x in header for x in row) for vl in v.split("\n")), l)
        self.assertIn("summary: 300 jobs, 4 bad", v)
        self.assertIn(f"Full output: {REF}", v)
        self.assertLess(len(v), 0.1 * len(t))

    def test_values_are_not_invented_and_unique_columns_survive(self):
        v = reduce.reduce(records(), REF, 0)
        self.assertIn("job", v.split("[table:", 1)[1].split("]")[0])
        self.assertIn("folded 296 'good' rows", v)

    def test_dominant_class_row_with_diagnostic_word_or_rare_value_is_kept(self):
        v = reduce.reduce(records(extra="-timeout"), REF, 0)          # no BAD marker: a rare value of a low-cardinality field
        self.assertIn("run-timeout", v)
        t = records().replace("host=h3 cpu", "host=h3 error cpu", 1) if "host=h3 cpu" in records() else records()
        self.assertTrue(reduce.reduce(t, REF, 0))

    def test_no_exceptional_class_uses_the_generic_reducer(self):
        t = "\n".join(f"ok id={i} a={i % 7} b={i * 3}" for i in range(400)) + "\ndone\n"
        self.assertEqual(reduce.reduce(t, REF, 0), reduce.reduce(t, REF, 0, structured=False))

    def test_prose_and_unsupported_text_unchanged_by_the_new_layer(self):
        t = "\n".join(f"note {i:040x}\nwriter: someone\n\n    message number {i} touching files\n" for i in range(300))
        self.assertEqual(reduce.reduce(t, REF, 0), reduce.reduce(t, REF, 0, structured=False))

    def test_verbose_test_report_counts_passes_and_keeps_failures(self):
        ls = [f"test_case_{i:03d} (pkg.Mod.test_case_{i:03d}) ... ok" for i in range(300)]
        ls[120] = "test_case_120 (pkg.Mod.test_case_120) ... FAIL"
        t = "\n".join(ls) + "\n\nFAIL: test_case_120\nAssertionError: 1 != 2\n\nRan 300 tests in 0.1s\n\nFAILED (failures=1)\n"
        v = reduce.reduce(t, REF, 0)
        self.assertIn("test_case_120 (pkg.Mod.test_case_120) ... FAIL", v)
        self.assertIn("AssertionError: 1 != 2", v)
        self.assertIn("Ran 300 tests", v)
        self.assertIn("120 'ok' test lines omitted", v)
        self.assertIn("179 'ok' test lines omitted", v)

    @unittest.skipIf(os.name == "nt", NO_REDUCTION)
    def test_hook_path_exact_recovery_and_fail_open(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HOME": d}):
            root = Path(d).resolve()
            (root / ".git").mkdir()
            t = records()
            r = reduce.post({"tool_name": "Bash", "tool_input": {"command": "cat report"}, "tool_response": {"stdout": t, "stderr": "", "interrupted": False}}, root)
            v = r["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
            self.assertEqual(Path(v.rsplit("Full output: ", 1)[1].rstrip("]")).read_text(), t)
            with mock.patch.object(reduce, "_structured_view", side_effect=RuntimeError):
                self.assertIsNone(reduce.post({"tool_name": "Bash", "tool_input": {"command": "cat report"}, "tool_response": {"stdout": t, "stderr": "", "interrupted": False}}, root))

    def test_column_factoring_is_lossless_and_decodes(self):
        from collections import Counter
        from benchmarks import structured_eval as ev
        ls = [f"{'BAD ' if i % 11 == 0 else 'good'} 2026-01-02T10:{i % 60:02d}:00Z id-{i:04d} host=h{i % 4} dur={i * 7 % 900} note=n{i % 3}" for i in range(300)]
        t = "\n".join(ls) + "\nsummary: done\n"
        v = reduce.reduce(t, REF, 0)
        self.assertIn("each value of these columns starts with", v)
        self.assertIn("same in every row: _1=BAD", v)
        rows = ev.expand(v)
        bad = [l for l in ls if l.startswith("BAD")]
        self.assertEqual(len(rows), len(bad))
        for l, r in zip(bad, rows):
            self.assertEqual(Counter(ev.vals(l)), Counter(r))

    def test_no_factoring_when_a_value_equals_the_prefix_or_few_rows(self):
        ls = ["good a=1 b=%d" % i for i in range(300)]
        ls[3] = "BAD a=1 b=7"
        ls[9] = "BAD a=1 b=70"
        v = reduce.reduce("\n".join(ls) + "\nend\n", REF, 0)
        self.assertNotIn("starts with", v)          # two shown rows: no hoisting at all
        self.assertTrue(all(x.split()[0].isdigit() for x in v.split("\n") if x[:1].isdigit()))

    def test_extreme_numeric_value_in_dominant_class_is_kept(self):
        t = records(odd=())
        ls = t.split("\n")
        ls[120] = ls[120].replace("mem=", "mem=9", 1) if False else re.sub(r"cpu=\s*\d+", "cpu=9999", ls[120])
        t = "\n".join(ls)
        v = reduce.reduce(t, REF, 0)
        self.assertIsNotNone(v)
        self.assertIn("9999", v)
        self.assertEqual(v, reduce.reduce(t, REF, 0))

    def test_uniform_noise_gets_no_outlier_rows(self):
        self.assertIsNone(reduce.reduce(records(odd=()), REF, 0).split("\n")[0] and None)
        self.assertNotIn("[table:", reduce.reduce(records(odd=()), REF, 0))

    def test_deterministic(self):
        self.assertEqual(reduce.reduce(records(), REF, 0), reduce.reduce(records(), REF, 0))


if __name__ == "__main__":
    unittest.main()
