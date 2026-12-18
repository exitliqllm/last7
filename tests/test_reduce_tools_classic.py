"""FROZEN CLASSIC REFERENCE (FC-03.3 tests run against reduce_tools_classic; two assertions pass the opt-in policy because attribution and Bash stats are no longer in the default schema). Opt-in Read/Grep/Glob reduction, subagent attribution and per-tool engagement accounting: exact recovery, fail-open, sensitive output untouched."""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from last7 import guard, reduce_tools_classic as rt, store

LOG = "\n".join(f"2026-01-01 worker-{i % 7} processed item {i} ok" for i in range(900)) + "\nERROR: disk full at item 901\ndone"
GREP = "\n".join(f"src/big.py:{i}:    value = compute({i})" for i in range(1, 401)) + "\nsrc/other.py:7:    value = 1"


def _read(root, content, path="run.log", name="PostToolUse", agent=None, **tin):
    n = len(content.split("\n"))
    p = {"session_id": "s1", "hook_event_name": name, "cwd": str(root), "tool_name": "Read", "tool_input": {"file_path": str(root / path), **tin},
         "tool_response": {"type": "text", "file": {"filePath": str(root / path), "content": content, "numLines": n, "startLine": 1, "totalLines": n}}}
    if agent:
        p.update(agent_id=agent, agent_type="Explore")
    return p


def _grep(root, content, **resp):
    return {"session_id": "s1", "hook_event_name": "PostToolUse", "cwd": str(root), "tool_name": "Grep", "tool_input": {"pattern": "value"},
            "tool_response": {"mode": "content", "numFiles": 2, "filenames": [], "content": content, "numLines": 401, **resp}}


class Tools(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / ".git").mkdir()
        env = mock.patch.dict(os.environ, {"HOME": self.tmp.name}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LAST7_NO_REDUCE", None)

    def hook(self, payload, **kw):
        return guard.handle_hook(json.dumps(payload), reduce_tools="classic", now=1000.0, **kw)

    def test_read_log_reduced_with_exact_verified_recovery(self):
        out = json.loads(self.hook(_read(self.root, LOG)))["hookSpecificOutput"]["updatedToolOutput"]
        view = out["file"]["content"]
        self.assertLess(len(view), 0.7 * len(LOG))
        self.assertIn("ERROR: disk full at item 901", view)
        self.assertIn("L901| ERROR: disk full at item 901", view)   # the kept error line carries its original line number
        self.assertEqual((out["type"], out["file"]["filePath"]), ("text", str(self.root / "run.log")))
        ref = view.rsplit("Full output: ", 1)[1].rstrip("]")
        self.assertEqual(Path(ref).read_text(), LOG)
        st = rt.stats(LOG, view)
        self.assertTrue(st["rv"])
        self.assertIn(hashlib.sha256(LOG.encode()).hexdigest(), view)

    def test_event_records_tool_sizes_and_verification(self):
        self.hook(_read(self.root, LOG))
        ev = [e for e in store.session_events(self.root, "s1") if e.get("tool") == "Read"][0]
        self.assertEqual((ev["opt"], ev["rv"], ev["osz"]), ("reducer", True, len(LOG.encode())))
        self.assertLess(ev["rsz"], ev["osz"])
        self.assertFalse(ev["full"])   # a reduced read is never complete coverage

    def test_default_off_without_flag(self):
        self.assertEqual(guard.handle_hook(json.dumps(_read(self.root, LOG)), now=1000.0), "")

    def test_read_skips_unsafe_inputs_with_reason(self):
        cases = {
            "code": _read(self.root, LOG, path="mod.py"),
            "ranged": _read(self.root, LOG, offset=5),
            "small": _read(self.root, "a\nb"),
            "sensitive-path": _read(self.root, LOG, path=".env.log"),
            "sensitive-text": _read(self.root, LOG + "\naws AKIAABCDEFGHIJKLMNOP"),
            "schema": {**_read(self.root, LOG), "tool_response": {"type": "text", "file": {"content": LOG, "filePath": "x.log"}, "extra": 1}},
            "partial": {**_read(self.root, LOG), "tool_response": {"type": "text", "file": {"filePath": "x.log", "content": LOG, "numLines": 2000,
                                                                                               "startLine": 1, "totalLines": 9000}}},
        }
        for name, payload in cases.items():
            with self.subTest(name):
                out, st = rt.post(payload, self.root, 1000.0)
                self.assertIsNone(out)
                self.assertIn("skip", st)
        self.assertEqual(rt.post(cases["sensitive-path"], self.root, 1.0)[1], {"skip": "sensitive"})
        self.assertFalse((self.root / ".last7" / "runtime" / "spill").exists())   # nothing sensitive is ever copied to the spill

    def test_structured_and_binary_untouched(self):
        for text in (json.dumps([{"i": i, "v": "x" * 20} for i in range(600)]), "\x00" + LOG):
            self.assertIsNone(rt.post(_read(self.root, text, path="d.log"), self.root, 1.0)[0])

    def test_grep_folds_long_same_file_runs_and_keeps_every_path(self):
        out = json.loads(self.hook(_grep(self.root, GREP)))["hookSpecificOutput"]["updatedToolOutput"]
        view = out["content"]
        for kept in ("src/big.py:1:", "src/big.py:10:", "src/big.py:400:", "src/other.py:7:"):
            self.assertIn(kept, view)
        self.assertIn("387 more matches in src/big.py omitted (file lines 11-397", view)
        self.assertEqual({k: v for k, v in out.items() if k != "content"}, {k: v for k, v in _grep(self.root, GREP)["tool_response"].items() if k != "content"})
        self.assertTrue(rt.stats(GREP, view)["rv"])

    def test_grep_path_lists_and_unknown_shapes_untouched(self):
        self.assertEqual(rt.post(_grep(self.root, GREP, mode="files_with_matches"), self.root, 1.0)[1], {"skip": "schema"})
        self.assertEqual(rt.post(_grep(self.root, GREP, surprise=1), self.root, 1.0)[1], {"skip": "schema"})
        self.assertEqual(rt.post(_grep(self.root, "\n".join("free text line %d" % i for i in range(900))), self.root, 1.0)[1], {"skip": "shape"})
        self.assertEqual(rt.post(_grep(self.root, GREP + "\npassword = hunter2hunter2"), self.root, 1.0)[1], {"skip": "sensitive"})

    def test_glob_recognized_never_reduced(self):
        p = {"session_id": "s1", "hook_event_name": "PostToolUse", "cwd": str(self.root), "tool_name": "Glob", "tool_input": {"pattern": "*"},
             "tool_response": {"filenames": ["/a/%d.py" % i for i in range(900)], "durationMs": 3, "numFiles": 900, "truncated": False}}
        self.assertEqual(rt.post(p, self.root, 1.0), (None, {"skip": "paths"}))
        self.hook(p)
        ev = [e for e in store.session_events(self.root, "s1") if e.get("tool") == "Glob"][0]
        self.assertEqual(ev["skip"], "paths")

    def test_kill_switch_and_foreign_hook_fail_open(self):
        with mock.patch.dict(os.environ, {"LAST7_NO_REDUCE": "1"}):
            self.assertEqual(rt.post(_read(self.root, LOG), self.root, 1.0), (None, {"skip": "off"}))
        (self.root / ".claude").mkdir()
        cfg = {"hooks": {"PostToolUse": [{"matcher": "Read|Grep", "hooks": [{"type": "command", "command": "other-tool"}]}]}}
        (self.root / ".claude" / "settings.json").write_text(json.dumps(cfg))
        self.assertEqual(rt.post(_read(self.root, LOG), self.root, 1.0), (None, {"skip": "foreign"}))
        cfg["hooks"]["PostToolUse"][0]["matcher"] = "Bash"   # a Bash-only foreign hook cannot touch Read
        (self.root / ".claude" / "settings.json").write_text(json.dumps(cfg))
        self.assertIsNotNone(rt.post(_read(self.root, LOG), self.root, 1.0)[0])

    def test_tampered_spill_is_not_verified(self):
        out, _ = rt.post(_read(self.root, LOG), self.root, 1.0)
        view = out["hookSpecificOutput"]["updatedToolOutput"]["file"]["content"]
        Path(view.rsplit("Full output: ", 1)[1].rstrip("]")).write_text("tampered")
        self.assertFalse(rt.stats(LOG, view)["rv"])

    def test_bash_reduction_unchanged_and_now_records_stats(self):
        stdout = "\n".join(f"compiling module_{i} ok" for i in range(900))
        raw = json.dumps({"session_id": "s1", "hook_event_name": "PostToolUse", "cwd": str(self.root), "tool_name": "Bash",
                          "tool_input": {"command": "pytest"}, "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False}})
        out = json.loads(guard.handle_hook(raw, reduce=True, now=1000.0, reduce_tools="classic"))
        self.assertIn("[LAST7 reduced", out["hookSpecificOutput"]["updatedToolOutput"]["stdout"])
        ev = [e for e in store.session_events(self.root, "s1") if e.get("tool") == "Bash"][0]
        self.assertEqual((ev["opt"], ev["rv"]), ("reducer", True))

    def test_subagent_attribution_lifecycle_and_coverage(self):
        for name in ("SubagentStart", "SubagentStop"):
            guard.handle_hook(json.dumps({"session_id": "s1", "hook_event_name": name, "cwd": str(self.root), "agent_id": "ag-1",
                                          "agent_type": "Explore"}), now=1000.0, reduce_tools="classic")
        self.hook(_read(self.root, LOG, agent="ag-1"))
        self.hook(_read(self.root, LOG))
        self.hook(_read(self.root, "short", agent="ag-1"))
        evs = store.session_events(self.root, "s1")
        self.assertEqual([e["ev"] for e in evs if e["ev"].startswith("agent")], ["agent", "agent_end"])
        self.assertTrue(all(e["aid"] and "ag-1" not in json.dumps(e) for e in evs if e["ev"].startswith("agent")))
        cov = rt.coverage(evs)["Read"]
        self.assertEqual((cov["subagent"]["calls"], cov["subagent"]["engaged"], cov["parent"]["engaged"]), (2, 1, 1))
        self.assertEqual(cov["subagent"]["skipped"], {"small": 1})
        self.assertEqual([e["at"] for e in evs if e.get("scope")], ["Explore", "Explore"])

    def test_hook_launcher_never_resolves_to_a_foreign_install(self):
        import sys
        exe = Path(self.root / "bin" / "last7")
        exe.parent.mkdir()
        if os.name == "nt":   # no shebangs: a launcher is ours only beside this interpreter
            beside = Path(sys.executable).parent / "last7.exe"
            cases = ((beside, True), (exe.with_suffix(".exe"), False))
        else:
            cases = tuple((exe, o) for o in (True, False, False))
        for i, (where, ours) in enumerate(cases):
            shebang = ("#!" + sys.executable, "#!/old/global/python", "not a script")[i if os.name != "nt" else 0]
            if os.name != "nt":
                where.write_text(shebang + "\nimport sys\n")
            else:
                where.parent.mkdir(exist_ok=True); where.touch(exist_ok=True) if where != beside else None
            with mock.patch("shutil.which", return_value=str(where)):
                cmd = guard._command("hook", "--reduce-tools-classic")
            self.assertEqual(cmd.startswith("last7 "), ours, (str(where), shebang))
            self.assertTrue(guard.OWNED_RE.fullmatch(cmd), cmd)
        with mock.patch("shutil.which", return_value=None):
            self.assertTrue(guard._command("hook").startswith('"'))

    def test_install_flag_roundtrip_and_subagent_stop_hook(self):
        plan = guard.plan_install(self.root, reduce=True, reduce_tools="classic")
        cmds = [h["command"] for g in json.loads(plan["new_text"])["hooks"]["PostToolUse"] for h in g["hooks"]]
        self.assertTrue(all(guard.OWNED_RE.fullmatch(c) and c.endswith("--reduce --reduce-tools-classic") for c in cmds))
        self.assertIn("SubagentStop", json.loads(plan["new_text"])["hooks"])
        self.assertFalse(any("--reduce-tools-classic" in h["command"] for g in json.loads(guard.plan_install(self.root, reduce=True)["new_text"])["hooks"]["PostToolUse"] for h in g["hooks"]))


if __name__ == "__main__":
    unittest.main()
