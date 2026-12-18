"""Experimental reversible Bash-output reducer: critical evidence kept, exact recovery, fail-open."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from last7 import guard, reduce, store

NOISE = "\n".join(f"compiling module_{i} ok" for i in range(900))




def _payload(root, stdout, name="PostToolUse", tool="Bash", **resp):
    return json.dumps({"session_id": "s1", "hook_event_name": name, "cwd": str(root), "tool_name": tool,
                       "tool_input": {"command": "pytest"}, "tool_use_id": "t1",
                       "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False, **resp}})


class Reducer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / ".git").mkdir()
        self.env = mock.patch.dict(os.environ, {"HOME": self.tmp.name}, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)

    def run_hook(self, raw, **kw):
        out = guard.handle_hook(raw, reduce=True, **kw)
        return json.loads(out).get("hookSpecificOutput", {}).get("updatedToolOutput") if out else None

    @unittest.skipUnless(os.name == "nt", "Windows-only behaviour")
    def test_windows_reduces_and_keeps_the_original(self):
        got = self.run_hook(_payload(self.root, NOISE))
        self.assertIsNotNone(got)
        self.assertIn("Full output: ", got["stdout"])
        self.assertIn(NOISE, [p.read_text(encoding="utf-8", newline="") for p in self.root.glob(".last7/runtime/spill/*.txt")])

    def test_buried_critical_lines_kept_and_exact_recovery(self):
        lines = NOISE.split("\n")
        lines[400] = "FAILED tests/test_x.py::test_a - AssertionError: 3 != 4"
        lines[450] = "stage two complete, checkpoint saved"  # no diagnostic keyword: kept as the only line of its shape
        text = "\n".join(lines) + "\n12 passed, 1 failed in 3.2s"
        res = self.run_hook(_payload(self.root, text))
        self.assertIsNotNone(res)
        view = res["stdout"]
        self.assertIn("AssertionError: 3 != 4", view)
        self.assertIn("12 passed, 1 failed", view)
        self.assertIn("checkpoint saved", view)  # APEX: a one-off record in a repetitive log is kept without a keyword
        self.assertLess(len(view), len(text) // 2)
        self.assertEqual(res["stderr"], "")
        path = Path(view.rsplit("Full output: ", 1)[1].rstrip("]"))
        self.assertEqual(path.read_text(), text)  # byte-exact recovery incl. the hidden line
        if os.name == "nt":   # no mode bits: the access list must be private
            self.assertTrue(store.owner_only(path) and store.owner_only(path.parent))
        else:
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
        self.assertEqual(path.parent, store.runtime_dir(self.root, "spill"))  # project-isolated

    def test_untouched_cases(self):
        big = NOISE
        for raw in (
            _payload(self.root, "small output"),
            _payload(self.root, big, name="PostToolUseFailure"),
            _payload(self.root, big, interrupted=True),
            _payload(self.root, big, isImage=True),
            _payload(self.root, big, tool="Read"),
            _payload(self.root, big, unknownField=1),
            _payload(self.root, json.dumps({"rows": list(range(3000))})),
            _payload(self.root, "\x00\x01\x02" * 4000),
            "not json",
        ):
            self.assertIsNone(self.run_hook(raw), raw[:60])

    def test_kill_switch_and_conflicting_hook(self):
        raw = _payload(self.root, NOISE)
        with mock.patch.dict(os.environ, {reduce.KILL_ENV: "1"}):
            self.assertIsNone(self.run_hook(raw))
        k = store._make(self.root) / reduce.KILL_FILE
        k.write_text("")
        self.assertIsNone(self.run_hook(raw))
        k.unlink()
        self.assertIsNotNone(self.run_hook(raw))
        cfg = self.root / ".claude"
        cfg.mkdir()
        (cfg / "settings.json").write_text(json.dumps({"hooks": {"PostToolUse": [
            {"matcher": "Bash", "hooks": [{"type": "command", "command": "other-tool filter"}]}]}}))
        self.assertIsNone(self.run_hook(raw))
        (cfg / "settings.json").write_text("{bad")
        self.assertIsNone(self.run_hook(raw))

    def test_install_flag_roundtrip_and_default_off(self):
        plan = guard.plan_install(self.root, reduce=True)
        cmds = [h["command"] for g in json.loads(plan["new_text"])["hooks"]["PostToolUse"] for h in g["hooks"]]
        self.assertTrue(cmds and all(c.endswith("--reduce") and guard.is_owned(c) for c in cmds))
        plain = guard.plan_install(self.root)
        self.assertFalse(any("--reduce" in h["command"] for g in json.loads(plain["new_text"])["hooks"]["PostToolUse"] for h in g["hooks"]))
        self.assertEqual(guard.handle_hook(_payload(self.root, NOISE)), "")  # off unless opted in

    def test_spill_bounds_and_expiry(self):
        d = store._make(self.root, "spill")
        old = d / "old.txt"
        old.write_text("x")
        os.utime(old, (1, 1))
        self.assertIsNotNone(reduce._spill(self.root, NOISE, 1_800_000_000.0))
        self.assertFalse(old.exists())
        with mock.patch.object(reduce, "MAX_SPILL_DIR", 10):
            self.assertIsNone(reduce._spill(self.root, NOISE + "y", 1_800_000_000.0))


class LiveProofPrep(unittest.TestCase):
    def test_reduction_evidence_counts_only(self):
        from benchmarks import measure
        ev = [{"message": {"content": [
            {"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "/p/.last7/runtime/spill/x.txt"}},
            {"type": "tool_result", "tool_use_id": "1", "content": "[LAST7 reduced successful output: 1 of 9]"},
            {"type": "tool_result", "tool_use_id": "2", "content": "Output too large (20KB). Full output saved to: /t/tool-results/a"}]}}]
        self.assertEqual(measure.reduction_evidence(ev), {"tool_result_bytes": sum(len(c["content"]) for c in ev[0]["message"]["content"][1:]), "reduced_results": 1,
                                                          "native_spills": 1, "recovery_reads": 1, "hook_starts": {}})

    def test_arm_settings(self):
        from benchmarks import run
        a, n, r = (run.settings(x, Path("/l")) for x in "ANR")
        self.assertNotIn("hooks", a)
        self.assertNotIn("bashOutputMaxChars", a)
        self.assertEqual(n["bashOutputMaxChars"], 8000)
        self.assertNotIn("hooks", n)
        self.assertIn("Edit(.last7)", r["permissions"]["deny"])
        self.assertFalse({"Read(.last7)", "Read(.last7/**)", "Read(.last7/runtime/**)"} & set(r["permissions"]["deny"]))  # only the spill is readable
        self.assertIn("--reduce", json.dumps(r["hooks"]["PostToolUse"]))


class FailOpen(Reducer):
    def test_unwritable_spill_and_internal_error_fail_open(self):
        raw = _payload(self.root, NOISE)
        with mock.patch.object(store, "_make", side_effect=OSError("denied")):
            self.assertIsNone(self.run_hook(raw))
        with mock.patch.object(reduce, "reduce", side_effect=RuntimeError("boom")):
            self.assertEqual(guard.handle_hook(raw, reduce=True), "")
        self.assertIsNotNone(self.run_hook(raw))  # and works again once the fault is gone

    def test_integrity_verifier_detects_tampering(self):
        from benchmarks import measure
        res = self.run_hook(_payload(self.root, NOISE))
        view = res["stdout"]
        spill = Path(view.rsplit("Full output: ", 1)[1].rstrip("]"))
        import hashlib
        data = spill.read_bytes()
        log = self.root / "h.jsonl"
        log.write_text(json.dumps({"orig": {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                                            "lines": data.count(b"\n"), "reduced_bytes": len(view)}}) + "\n")
        ev = [{"message": {"content": [{"type": "tool_result", "content": view}]}}]
        good = measure.reduction_integrity(ev, log, self.root)["results"][0]
        self.assertTrue(good["recovered_identical"] and good["model_facing_contains_expected_view"])
        spill.write_bytes(data + b"x")
        self.assertFalse(measure.reduction_integrity(ev, log, self.root)["results"][0]["recovered_identical"])
