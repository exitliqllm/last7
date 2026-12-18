"""APEX precision rules: exceptional records, task terms, density gate, line-numbered omissions, advisory profile, evidence export."""
import json
import os
import re
import unittest
from pathlib import Path

from last7 import apex, intel, quota, reduce, store
from benchmarks import apex_eval

NOISE = ["compiling module_%d ok in %dms" % (i, i % 7) for i in range(900)]




class Precision(unittest.TestCase):
    def test_rare_record_kept_and_not_when_output_is_not_repetitive(self):
        n = list(NOISE); n[450] = "stage two complete, checkpoint saved"
        v = reduce.reduce("\n".join(n), "R", 0)
        self.assertIn("checkpoint saved", v)
        d = apex_eval._dense(400)
        self.assertEqual(apex.rare_records(d, set()), set())

    def test_too_many_exceptions_are_not_exceptions(self):
        n = list(NOISE)
        for i in range(0, 300, 5):
            n[i] = "unique line %s" % ("x" * (i // 5) + "y")
        self.assertEqual(apex.rare_records(n, set()), set())

    def test_task_terms_selective_only(self):
        n = [("row %d value %d" % (i, i % 3)) + " test_billing_edge" * (i % 2) for i in range(300)]
        n[10] = "case test_billing_edge_special passed"
        self.assertEqual(apex.terms("pytest -q -k test_billing_edge_special tests/test_b.py"), ["test_billing_edge_special", "tests/test_b.py", "test_b.py"])
        self.assertEqual(apex.task_lines(n, set(), ["test_billing_edge_special"]), {10})
        self.assertEqual(apex.task_lines(n, set(), ["test_billing_edge"]), set())   # present in half the lines: selects nothing
        self.assertEqual(apex.terms("echo 'unbalanced"), [])
        self.assertEqual(apex.terms(None), [])

    def test_dense_output_delivered_unchanged_below_host_limit(self):
        text = "\n".join(apex_eval._dense(400))
        self.assertIsNone(reduce.reduce(text, "R", 0))
        self.assertTrue(len(text) < reduce.HOST_LIMIT)

    def test_omission_markers_give_exact_original_ranges(self):
        n = list(NOISE); n[450] = "stage two complete, checkpoint saved"
        text = "\n".join(n)
        v = reduce.reduce(text, "R", 0)
        ls = text.split("\n")
        shown = [l for l in v.split("\n") if not l.startswith("[LAST7") and not l.startswith("[...")]
        hidden = 0
        for m in re.finditer(r"\[\.\.\. (\d+) lines omitted \(original lines (\d+)-(\d+)\) \.\.\.\]", v):
            self.assertEqual(int(m.group(3)) - int(m.group(2)) + 1, int(m.group(1)))
            hidden += int(m.group(1))
        self.assertEqual(hidden + len(shown), len(ls))
        for l in shown:
            self.assertIn(l, ls)

    def test_eval_improves_and_loses_nothing_on_failure_lines(self):
        before = json.loads(Path("benchmarks/evidence/mission-14-3-5/before.json").read_text())
        after = apex_eval.evaluate()
        self.assertGreater(after["needles_visible"], before["needles_visible"])
        self.assertEqual(after["needles_visible"], after["needles"])
        self.assertLess(after["recovery_chars_needed"], before["recovery_chars_needed"])


def _rep(left, verdict="UNCERTAIN", state="fresh"):
    return {"windows": {"five_hour": {"view": {"state": state, "remaining_pct": left, "used_pct": 50, "seconds_to_reset": 3600},
                                       "rate": {"verdict": "MEASURED", "pts_per_hour": [1, 3]},
                                       "forecast": {"verdict": verdict, "hours_to_reset": 1.0, "assumption": "x"}}}}


class EndToEnd(unittest.TestCase):
    def test_hook_range_recovery_permissions_and_isolation(self):
        import os, stat, tempfile
        from last7 import store
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve(); (root / ".git").mkdir()
            n = list(NOISE); n[450] = "stage two complete, checkpoint saved"; text = "\n".join(n)
            os.environ["HOME"] = d
            out = reduce.post({"tool_name": "Bash", "tool_input": {"command": "pytest SECRETARG"}, "tool_response": {"stdout": text, "stderr": "", "interrupted": False}}, root)
            view = out["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
            path = Path(view.rsplit("Full output: ", 1)[1].rstrip("]"))
            self.assertEqual(path.read_text(), text)
            self.assertTrue(store.owner_only(path)) if os.name == "nt" else self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(path.parent, store.runtime_dir(root, "spill"))
            self.assertNotIn("SECRETARG", view)
            ls = text.split("\n")
            for m in re.finditer(r"\((?:original lines) (\d+)-(\d+)\)", view):   # every hidden range is recoverable exactly
                a, b = int(m.group(1)), int(m.group(2))
                self.assertEqual(path.read_text().split("\n")[a - 1:b], ls[a - 1:b])
            self.assertIsNone(reduce.post({"tool_name": "Bash", "tool_input": {}, "tool_response": {"stdout": text, "stderr": "", "interrupted": True}}, root))


class SpillIntegrity(unittest.TestCase):
    def test_tampered_same_size_or_lax_file_is_never_reused(self):
        import os, stat, tempfile
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve(); (root / ".git").mkdir()
            text = "\n".join(NOISE)
            path = reduce._spill(root, text, 1e9)
            path.chmod(0o600); path.write_text("x" * len(text.encode()))      # same size, different content
            self.assertEqual(reduce._spill(root, text, 1e9).read_text(), text)
            if os.name == "nt":                                                  # right content, lax access list
                __import__("subprocess").run(["icacls", str(path), "/grant", "*S-1-1-0:R"], check=True, capture_output=True)
            else:
                path.chmod(0o644)                                               # right content, lax mode
            again = reduce._spill(root, text, 1e9)
            self.assertTrue(store.owner_only(again)) if os.name == "nt" else self.assertEqual(stat.S_IMODE(again.stat().st_mode), 0o600)
            self.assertEqual(again.read_text(), text)


class Profile(unittest.TestCase):
    th = intel.thresholds()

    def test_levels(self):
        self.assertEqual(apex.profile(_rep([60, 62]), {"context_pct": 10}, self.th)["profile"], "STANDARD")
        self.assertEqual(apex.profile(_rep([25, 27]), {"context_pct": 10}, self.th)["profile"], "ADAPTIVE")
        self.assertEqual(apex.profile(_rep([5, 7]), {}, self.th)["profile"], "SURVIVAL")
        self.assertEqual(apex.profile(_rep([60, 62]), {"context_pct": 90}, self.th)["profile"], "SURVIVAL")
        self.assertEqual(apex.profile(_rep([60, 62], "AT_RISK"), None, self.th)["profile"], "ADAPTIVE")

    def test_unknown_never_raises_pressure_and_never_acts(self):
        r = apex.profile(_rep(None, state="absent"), None, self.th)
        self.assertEqual(r["profile"], "STANDARD")
        self.assertIn("never changes model", r["automatic_changes"])
        self.assertIsNone(r["task_boundary"])

    def test_capacity_layers_separate(self):
        c = apex.capacity(_rep([60, 62]))["five_hour"]
        self.assertEqual(set(c), {"measured", "estimated", "projected"})
        self.assertIn("not quota", apex.capacity(_rep([60, 62]))["never"])


class Evidence(unittest.TestCase):
    def test_record_flags_and_privacy(self):
        t0 = 1_000_000.0
        rows = [{"t": t0 + 10 * i, "sid": "s1", "model": "M", "five_hour": {"used_pct": 10 + i, "resets_at": t0 + 9000}, "cost_usd": 0.1 * i} for i in range(3)]
        rec = quota.session_evidence(rows, [], {"s1": "success"})[0]
        self.assertEqual(rec["models"], ["M"])
        self.assertTrue(rec["eligible_for_controlled_comparison"])
        self.assertFalse(rec["quota_delta_attributable_to_session_or_last7"])
        rows.append({"t": t0 + 40, "sid": "s2", "model": "M2", "five_hour": {"used_pct": 14, "resets_at": t0 + 9000}})
        rows.append({"t": t0 + 50, "sid": "s2", "model": "M2", "five_hour": {"used_pct": 15, "resets_at": t0 + 9000}})
        self.assertFalse(quota.session_evidence(rows, [], {})[0]["eligible_for_controlled_comparison"])   # no recorded outcome


if __name__ == "__main__":
    unittest.main()
