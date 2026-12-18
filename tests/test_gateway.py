"""Mission 14.1.2b: pre-execution gateway acceptance (synthetic shims; no network, no model)."""
import io
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from last7 import gateway, reduce

ROOT = Path(__file__).resolve().parent.parent
DIFF = "".join("diff --git a/f%d.py b/f%d.py\nindex 1..2 100644\n--- a/f%d.py\n+++ b/f%d.py\n@@ -1,3 +1,5 @@ def fn%d():\n ctx\n-old%d\n+new%d\n+extra%d\n+extra2 %d\n" % ((i,) * 9)
               for i in range(15)) + "".join("diff --git a/n%d.py b/n%d.py\nnew file mode 100644\n--- /dev/null\n+++ b/n%d.py\n@@ -0,0 +1,60 @@\n" % (i, i, i)
                                          + "".join("+line %d %d %s\n" % (i, k, "z" * 60) for k in range(60)) for i in range(12))


POSIX_GATEWAY = "Gateway reduction is unsupported on Windows; this test also relies on #!/bin/sh shims and POSIX signals"


class Env(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp()).resolve()
        self.proj, self.bin, self.home = self.d / "proj", self.d / "bin", self.d / "home"
        for p in (self.proj, self.bin, self.home, self.proj / ".claude"):
            p.mkdir(parents=True)
        self.payload = self.d / "payload.txt"
        self.count = self.d / "count"
        self.shim("git")
        self.shim("pytest")
        self.env = mock.patch.dict(os.environ, {"PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.home), "COUNT": str(self.count), "PAYLOAD": str(self.payload),
                                                "CLAUDE_PROJECT_DIR": str(self.proj)})
        self.env.start()
        for k in (gateway.KILL_ENV, gateway.ACTIVE_ENV, "RC"):
            os.environ.pop(k, None)
        self.addCleanup(self.env.stop)
        self.cmdlines = []
        patch = mock.patch.object(gateway, "_ancestor_cmdlines", lambda: self.cmdlines)
        patch.start()
        self.addCleanup(patch.stop)

    def shim(self, name):
        f = self.bin / name
        f.write_text('#!/bin/sh\necho "$0 $@" >> "$COUNT"\ncat "$PAYLOAD"\necho oops >&2\nexit ${RC:-0}\n')
        f.chmod(0o755)

    def settings(self, **perms):
        (self.proj / ".claude" / "settings.local.json").write_text(json.dumps({"permissions": perms}))

    def both(self, **extra):
        """Allow rules for the original AND the rewritten form (the host authorizes each separately)."""
        self.settings(allow=["Bash(git diff:*)", f"Bash({gateway.launcher()} git diff:*)"], **extra)

    def go(self, cmd, payload="", rc=0):
        self.payload.write_text(payload)
        os.environ["RC"] = str(rc)
        o, e = io.BytesIO(), io.BytesIO()
        code = gateway.run(cmd.split(" "), o, e, cwd=str(self.proj))
        return code, o.getvalue(), e.getvalue()

    def calls(self):
        return self.count.read_text().count("\n") if self.count.exists() else 0


class Recognition(unittest.TestCase):
    def test_accepts_only_the_strict_grammar(self):
        ok = ["git diff", "git diff a b", "git diff review-base review-head", "git diff HEAD~3 -- src/a.py", "git log -5 --stat", "git log --oneline -20", "git diff -U5 --stat a..b",
              "pytest", "pytest -v tests/test_x.py::test_a", "python3 -m pytest -q --tb=short tests"]
        bad = ["git status", "git diff; rm x", "git diff | cat", "git diff > f", "git diff $(id)", "git diff `id`", "git diff a\nb", "git  diff", "git diff --output=x", "git diff --ext-diff",
               "git diff -c core.pager=x", "git diff ../x", "git diff -- ../../etc/passwd", "git diff /etc/passwd", "git -c core.pager=x diff", "FOO=1 git diff", "git diff 'a b'", 'git diff "a"',
               "git diff *", "git diff a && b", "pytest -p evil", "pytest --rootdir=/", "pytest -c x.ini", "python3 -c x", "python3 -m pytest -p x", "git diff a ", "", "git", "git diff -- --output=x",
               "pytest $(x)", "git log --format=%H", "git log --exec x"]
        for c in ok:
            self.assertEqual(gateway.parse(c), c.split(" "), c)
        for c in bad:
            self.assertIsNone(gateway.parse(c), repr(c))
        self.assertIsNone(gateway.parse(None))
        self.assertIsNone(gateway.parse("git diff " + "a" * 500))


@unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
class Rewrite(Env):
    def pl(self, cmd="git diff a b", **extra):
        return {"tool_name": "Bash", "tool_input": {"command": cmd, "timeout": 5000, "description": "d", **extra}, "cwd": str(self.proj)}

    def test_rewrites_only_with_a_visible_allow_rule_and_keeps_input_fields(self):
        self.both()
        r = gateway.rewrite(self.pl(), self.proj)
        ti = r["hookSpecificOutput"]["updatedInput"]
        self.assertTrue(ti["command"].endswith(" guard exec -- git diff a b"))
        self.assertEqual((ti["timeout"], ti["description"]), (5000, "d"))
        self.assertNotIn("permissionDecision", r["hookSpecificOutput"])   # grants nothing

    def test_console_script_hook_honors_gateway_and_reduce_flags(self):
        """The installed `last7` launcher enters through cli.main, not __main__: --gateway must still reach the rewrite (0.8.3 dropped it)."""
        from last7 import cli
        self.both()
        raw = json.dumps({"session_id": "s", "hook_event_name": "PreToolUse", **self.pl()})
        for flags, expect in ((["--reduce", "--gateway"], True), (["--reduce"], False), (["--gateway", "--observe-only"], False)):
            out = io.StringIO()
            with mock.patch("sys.stdin", io.StringIO(raw)), mock.patch("sys.stdout", out):
                self.assertEqual(cli.main(["guard", "hook", *flags]), 0)
            self.assertEqual("updatedInput" in out.getvalue(), expect, flags)

    def test_stand_down_cases(self):
        W = f"Bash({gateway.launcher()} git diff:*)"
        for name, perms in (("no allow", {}), ("deny", {"allow": ["Bash(git diff:*)", W], "deny": ["Bash(git diff:*)"]}), ("deny all", {"allow": ["Bash(git diff:*)", W], "deny": ["Bash"]}),
                            ("ask", {"allow": ["Bash(git diff:*)", W], "ask": ["Bash(git diff a b)"]}), ("wildcard deny", {"allow": ["Bash(git diff:*)", W], "deny": ["Bash(git * b)"]}),
                            ("other allow", {"allow": ["Bash(ls:*)"]}), ("original only", {"allow": ["Bash(git diff:*)"]}), ("wrapper only", {"allow": [W]}),
                            ("wrapper denied", {"allow": ["Bash(git diff:*)", W], "deny": [W]})):
            self.settings(**perms)
            self.assertIsNone(gateway.rewrite(self.pl(), self.proj), name)
        self.both()
        for name, p in (("background", self.pl(run_in_background=True)), ("unsandboxed", self.pl(dangerouslyDisableSandbox=True)), ("unsupported", self.pl("git status")),
                        ("pipeline", self.pl("git diff a | cat")), ("not bash", {**self.pl(), "tool_name": "Read"}), ("bypass", {**self.pl(), "permission_mode": "bypassPermissions"})):
            self.assertIsNone(gateway.rewrite(p, self.proj), name)
        with mock.patch.dict(os.environ, {gateway.KILL_ENV: "1"}):
            self.assertIsNone(gateway.rewrite(self.pl(), self.proj))
        with mock.patch.dict(os.environ, {gateway.ACTIVE_ENV: "1"}):
            self.assertIsNone(gateway.rewrite(self.pl(), self.proj))
        (self.proj / ".last7" / "runtime").mkdir(parents=True)
        (self.proj / ".last7" / "runtime" / gateway.KILL_FILE).write_text("")
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))

    def test_conflicting_hooks_and_unreadable_settings_stand_down(self):
        f = self.proj / ".claude" / "settings.local.json"
        for hooks in ({"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "rtk-rewrite.sh"}]}]},
                      {"PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": "other.sh"}]}]}):
            f.write_text(json.dumps({"permissions": {"allow": ["Bash(git diff:*)", f"Bash({gateway.launcher()} git diff:*)"]}, "hooks": hooks}))
            self.assertIsNone(gateway.rewrite(self.pl(), self.proj))
        f.write_text("{not json")
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))
        f.write_text(json.dumps({"permissions": {"allow": ["Bash(git diff:*)", f"Bash({gateway.launcher()} git diff:*)"]}, "hooks": {"PreToolUse": [{"matcher": "Read", "hooks": [{"type": "command", "command": "x"}]}]}}))
        self.assertIsNotNone(gateway.rewrite(self.pl(), self.proj))

    def test_host_command_line_rules_are_part_of_the_decision(self):
        W = f"Bash({gateway.launcher()} git diff a b)"
        ok = f"claude --print --allowedTools Read,Bash(git diff a b),{W},Edit --model x"
        self.cmdlines = ["sh -c hook", ok]
        self.assertIsNotNone(gateway.rewrite(self.pl(), self.proj))                                    # allow rules supplied only on the command line
        for name, c in (("deny flag", ok + " --disallowedTools Bash(git diff:*)"), ("deny flag all", ok + " --disallowed-tools Bash"),
                        ("empty deny flag", ok + " --disallowedTools"), ("bypass", ok + " --dangerously-skip-permissions"),
                        ("bypass mode", ok + " --permission-mode bypassPermissions"), ("inline settings", ok + " --settings {\"permissions\":{}}")):
            self.cmdlines = [c]
            self.assertIsNone(gateway.rewrite(self.pl(), self.proj), name)
        self.cmdlines = None                                                                          # ancestors unreadable: uncertain
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))
        f = self.d / "cli-settings.json"
        f.write_text(json.dumps({"permissions": {"deny": ["Bash(git diff a b)"]}}))
        self.cmdlines = [ok + f" --settings {f}"]
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))                                       # deny in a --settings file
        f.write_text("{bad")
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))
        f.write_text(json.dumps({"permissions": {"deny": ["Read(.last7)"]}}))
        self.assertIsNotNone(gateway.rewrite(self.pl(), self.proj))                                    # unrelated rules do not block

    def test_stand_down_reasons_are_recorded_as_codes_only(self):
        diag = self.proj / ".last7" / "runtime" / "gateway.diag"
        (self.proj / ".last7" / "runtime").mkdir(parents=True)
        gateway.rewrite(self.pl("git status"), self.proj)
        gateway.rewrite(self.pl(), self.proj)                                      # no allow rules
        self.both()
        gateway.rewrite(self.pl(), self.proj)
        codes = [l.split(" ", 1)[1] for l in diag.read_text().splitlines()]
        self.assertEqual(codes, ["not_recognized", "not_authorized", "rewritten"])
        if os.name != "nt":   # Windows has no POSIX mode bits
            self.assertEqual(oct(diag.stat().st_mode & 0o777), "0o600")
        self.assertNotIn(str(self.proj), diag.read_text())

    def test_configured_runtime_is_verified_before_every_rewrite(self):
        import shutil
        rt = self.d / "rt"
        shutil.copytree(ROOT / "last7", rt / "last7", ignore=shutil.ignore_patterns("__pycache__"))
        import hashlib
        (rt / "MANIFEST.json").write_text(json.dumps({"files": {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in (rt / "last7").iterdir()}}))
        (self.proj / ".last7" / "runtime").mkdir(parents=True)
        (self.proj / ".last7" / "runtime" / "gateway.json").write_text(json.dumps({"runtime": str(rt)}))
        self.settings(allow=["Bash(git diff:*)", f"Bash({gateway.launcher(self.proj)} git diff:*)"])
        r = gateway.rewrite(self.pl(), self.proj)
        self.assertIn(f"PYTHONPATH={shlex.quote(str(rt))}", r["hookSpecificOutput"]["updatedInput"]["command"])
        with open(rt / "last7" / "gateway.py", "a") as fh:
            fh.write("\n# tampered\n")
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))                                       # configured but not matching: stand down
        (rt / "last7" / "extra.py").write_text("")
        self.assertIsNone(gateway.rewrite(self.pl(), self.proj))

    def test_guard_hook_flag_routes_to_the_gateway(self):
        from last7 import guard
        self.both()
        raw = json.dumps({"hook_event_name": "PreToolUse", "session_id": "s", **self.pl()})
        self.assertIn("updatedInput", guard.handle_hook(raw, gateway=True))
        self.assertEqual(guard.handle_hook(raw, gateway=False), guard.handle_hook(raw))   # without the flag: unchanged behaviour

    def test_install_registers_only_a_bash_pre_hook_and_stays_owned(self):
        from last7 import guard
        plan = guard.plan_install(self.proj, gateway=True, reduce=True)
        pre = plan["settings"]["hooks"]["PreToolUse"] if "settings" in plan else None
        text = json.dumps(plan, default=str)
        self.assertIn("--reduce --gateway", text)
        self.assertTrue(guard.OWNED_RE.fullmatch(f"python3 -m last7 guard hook --reduce --gateway"))


class Execution(Env):
    def test_run_works_where_posix_process_apis_are_missing(self):
        handlers = {}
        fake_signal = mock.Mock(spec=["signal", "SIGINT", "SIGTERM"], SIGINT=2, SIGTERM=15)
        fake_signal.signal.side_effect = handlers.__setitem__
        proc = mock.Mock(stdout=mock.Mock(), stderr=mock.Mock())
        proc.wait.side_effect = lambda: handlers[15](15, None) or 1
        fake_os = mock.Mock(spec=["environ", "read"], environ=os.environ, read=mock.Mock(return_value=b""))
        with mock.patch.object(gateway, "signal", fake_signal), mock.patch.object(gateway, "os", fake_os), \
                mock.patch.object(gateway.subprocess, "Popen", return_value=proc), mock.patch.object(gateway.store, "project_root", lambda _c=None: self.proj):
            self.assertEqual(gateway.run(["git", "diff"], io.BytesIO(), io.BytesIO()), 1)
        self.assertEqual(sorted(handlers), [2, 15])
        proc.terminate.assert_called()

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_runs_once_keeps_exit_status_and_small_output_is_byte_exact(self):
        code, out, err = self.go("git diff a b", "tiny\n", rc=0)
        self.assertEqual((code, out, err, self.calls()), (0, b"tiny\n", b"oops\n", 1))
        code, out, _ = self.go("pytest -q", "1 failed\n", rc=1)
        self.assertEqual((code, out), (1, b"1 failed\n"))
        code, _, _ = self.go("git diff a b", "x", rc=129)
        self.assertEqual(code, 129)

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_large_diff_is_reduced_once_and_recoverable_byte_for_byte(self):
        code, out, err = self.go("git diff review-base review-head", DIFF)
        self.assertEqual((code, err, self.calls()), (0, b"oops\n", 1))
        view = out.decode()
        self.assertLess(len(out), len(DIFF) / 2)
        self.assertEqual(view.count("[LAST7 reduced"), 1)
        for i in range(15):
            self.assertIn(f"diff --git a/f{i}.py b/f{i}.py", view)
            self.assertRegex(view, rf"-\d+: old{i}\b")
        spill = Path(view.rsplit("Full output: ", 1)[1].strip().rstrip("]"))
        self.assertEqual(spill.read_bytes(), DIFF.encode())
        self.assertEqual(oct(spill.stat().st_mode & 0o777), "0o600")
        self.assertIn(str(self.proj), str(spill))
        self.assertIsNone(reduce.post({"tool_name": "Bash", "tool_response": {"stdout": view, "stderr": ""}}, self.proj))   # no double compression

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_failed_pytest_keeps_every_failure_and_the_exit_status(self):
        ls = ["t/test_m.py::test_%d PASSED [%3d%%]" % (i, i % 100) for i in range(400)]
        for i in (17, 233):
            ls[i] = "t/test_m.py::test_%d FAILED [ 50%%]" % i
        ls += ["=== FAILURES ===", "_ test_17 _", "E   assert 1 == 2", "t/test_m.py:9: AssertionError", "=== short test summary info ===", "FAILED t/test_m.py::test_17 - assert 1 == 2",
               "FAILED t/test_m.py::test_233 - boom", "=== 2 failed, 398 passed in 1.0s ==="]
        raw = "\n".join(ls) + "\n"
        code, out, _ = self.go("pytest -v", raw, rc=1)
        view = out.decode()
        self.assertEqual(code, 1)
        self.assertLess(len(out), len(raw) / 3)
        for needle in ("test_17 FAILED", "test_233 FAILED", "AssertionError", "FAILED t/test_m.py::test_233 - boom", "2 failed, 398 passed", "exited 1"):
            self.assertIn(needle, view)
        spill = Path(view.rsplit("Full output: ", 1)[1].strip().rstrip("]"))
        self.assertEqual(spill.read_bytes(), raw.encode())
        self.assertEqual(self.calls(), 1)

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_failed_unstructured_output_is_never_previewed(self):
        raw = "".join("fatal: line %d %s\n" % (i, "x" * 60) for i in range(400))
        code, out, _ = self.go("git log -5", raw, rc=128)
        self.assertEqual((code, out), (128, raw.encode()))

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_kill_switch_storage_failure_and_overflow_deliver_the_original(self):
        with mock.patch.dict(os.environ, {gateway.KILL_ENV: "1"}):
            self.assertEqual(self.go("git diff a b", DIFF)[1], DIFF.encode())
        (self.proj / ".last7").write_text("a file where the store directory should be")
        self.assertEqual(self.go("git diff a b", DIFF)[1], DIFF.encode())
        (self.proj / ".last7").unlink()
        with mock.patch.object(gateway, "MAX_CAPTURE", 1000):
            code, out, _ = self.go("git diff a b", DIFF)
        self.assertEqual((code, out), (0, DIFF.encode()))

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_view_carries_the_original_hash_and_keeps_the_notice_last(self):
        import hashlib
        _, out, _ = self.go("git diff a b", DIFF)
        view = out.decode()
        self.assertIn("[LAST7 gateway: original %d bytes, sha256 %s]" % (len(DIFF.encode()), hashlib.sha256(DIFF.encode()).hexdigest()), view)
        self.assertTrue(view.rstrip().rsplit("\n", 1)[1].startswith("[LAST7 reduced"))

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_fail_open_events_are_reported_with_a_code_and_never_change_stdout_or_status(self):
        import hashlib
        from last7 import store
        raw = DIFF.encode()
        spill = store._make(self.proj, "spill") / (hashlib.sha256(raw).hexdigest()[:24] + ".txt")
        spill.write_bytes(b"x" * len(raw))                                          # candidate pre-plants a same-size fake at the recovery path
        code, out, err = self.go("git diff a b", DIFF)
        self.assertEqual(code, 0)
        self.assertNotEqual(out, raw)                                               # Release hardening: the planted fake is replaced, so the reduction proceeds...
        self.assertEqual(spill.read_bytes(), raw)                                   # ...and the recovery path holds the exact original
        spill.unlink()
        victim = self.d / "victim"
        victim.write_bytes(raw)                                                     # symlink to a same-size file the candidate controls
        spill.symlink_to(victim)
        code, out, err = self.go("git diff a b", DIFF)
        self.assertEqual((code, out), (0, raw))
        self.assertIn(b"spill_unavailable", err)
        spill.unlink()
        spill.symlink_to(self.d / "nowhere")                                        # dangling symlink: the write is refused
        code, out, err = self.go("git diff a b", DIFF)
        self.assertEqual(out, raw)
        self.assertIn(b"delivered unmodified (", err)
        spill.unlink()
        (self.proj / ".last7" / "runtime" / "spill").rename(self.d / "moved")
        (self.proj / ".last7" / "runtime" / "spill").symlink_to(self.d / "moved")   # spill directory replaced by a symlink
        code, out, err = self.go("git diff a b", DIFF)
        self.assertEqual(out, raw)
        self.assertIn(b"delivered unmodified (", err)
        self.assertNotIn(str(self.d).encode(), err)                                 # codes only: no paths

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_ordinary_declines_are_silent(self):
        with mock.patch.dict(os.environ, {gateway.KILL_ENV: "1"}):
            self.assertEqual(self.go("git diff a b", DIFF)[2], b"oops\n")
        self.assertEqual(self.go("git diff a b", "small\n")[2], b"oops\n")

    def test_unrecognized_command_is_refused_and_nothing_runs(self):
        o, e = io.BytesIO(), io.BytesIO()
        self.assertEqual(gateway.run(["git", "diff", ";", "touch", "x"], o, e, cwd=str(self.proj)), 2)
        self.assertEqual((o.getvalue(), self.calls()), (b"", 0))

    def test_missing_executable_is_127(self):
        (self.bin / "git").unlink()
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            o, e = io.BytesIO(), io.BytesIO()
            self.assertEqual(gateway.run(["git", "diff", "a"], o, e, cwd=str(self.proj)), 127)

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_sigterm_reaches_the_original_and_the_status_follows(self):
        (self.bin / "git").write_text('#!/bin/sh\necho "$0" >> "$COUNT"\nsleep 30\n')
        env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONDONTWRITEBYTECODE": "1"}
        p = subprocess.Popen([sys.executable, "-m", "last7", "guard", "exec", "--", "git", "diff", "a"], cwd=self.proj, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for _ in range(50):
            if self.count.exists():
                break
            time.sleep(0.1)
        t0 = time.time()
        p.send_signal(signal.SIGTERM)
        p.communicate(timeout=10)
        self.assertLess(time.time() - t0, 5)
        self.assertEqual(p.returncode, 128 + signal.SIGTERM)
        self.assertEqual(self.calls(), 1)


if __name__ == "__main__":
    unittest.main()


class DoctorGateway(Env):
    def test_doctor_explains_stand_down_and_never_writes_rules(self):
        from last7 import doctor
        s = self.proj / ".claude" / "settings.local.json"
        s.write_text(json.dumps({"permissions": {"allow": ["Bash(git diff:*)"]},
                                 "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "last7 guard hook --gateway"}]}]}}))
        before = s.read_text()
        msgs = " ".join(m for _, m in doctor.gateway_checks(self.proj))
        self.assertIn("Bash(git diff HEAD~3 HEAD)", msgs)
        self.assertNotIn(":*)", msgs)
        self.assertEqual(s.read_text(), before)

    def test_malformed_inputs_are_counted_by_reason_code_only(self):
        from last7 import guard
        with mock.patch.object(guard.store, "project_root", lambda _c=None: self.proj):
            for raw in ("", "x{", "[]", '{"a":1}'):
                guard.handle_hook(raw)
        r = json.loads((self.proj / ".last7" / "runtime" / "stats.json").read_text())
        self.assertEqual(r["malformed_inputs"], 4)
        self.assertEqual(r["malformed_reasons"], {"empty": 1, "not_json": 1, "not_object": 1, "no_session_id": 1})


class EndToEnd(Env):
    """Mission 16.3: the installed console entrypoint answers a real PreToolUse payload; the host-accepted rewritten command, run through a shell,
    must deliver a view below the host's persist limit for a dense diff just above it (live: 31,540 chars was delivered untouched, then persisted by the host)."""

    @unittest.skipIf(os.name == "nt", POSIX_GATEWAY)
    def test_entrypoint_hook_response_executes_and_reduces_a_just_over_limit_dense_diff(self):
        out = "".join("diff --git a/src/m%d.py b/src/m%d.py\nindex 1..2 100644\n--- a/src/m%d.py\n+++ b/src/m%d.py\n@@ -1,5 +1,40 @@ def f()\n c\n-removed_%d_marker\n" % ((f,) * 5)
                      + "".join("+added line %d of file %d %s\n" % (i, f, "q" * 20) for i in range(40)) for f in range(16))
        self.assertTrue(reduce.HOST_LIMIT < len(out) < 33000, len(out))
        self.both()
        stub = f"import sys; sys.path.insert(0, {str(ROOT)!r}); sys.argv[0] = 'last7'; from last7.cli import main; sys.exit(main())"
        pl = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.proj), "permission_mode": "default",
              "tool_input": {"command": "git diff review-base review-head"}}
        r = subprocess.run([sys.executable, "-c", stub, "guard", "hook", "--reduce", "--gateway"], input=json.dumps(pl), capture_output=True, text=True, env=os.environ)
        self.assertEqual(r.returncode, 0, r.stderr)
        hso = json.loads(r.stdout)["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse")
        cmd = hso["updatedInput"]["command"]
        self.assertTrue(cmd.endswith("git diff review-base review-head"))
        self.payload.write_text(out)
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, cwd=self.proj, env=os.environ)   # as the host runs it
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[LAST7 gateway: original %d bytes" % len(out), p.stdout)
        self.assertLess(len(p.stdout), reduce.HOST_LIMIT)
        self.assertEqual(self.calls(), 1)


@unittest.skipUnless(os.name == "nt", "Windows only")
class WindowsStandDown(Env):
    def test_the_gateway_never_rewrites_on_windows(self):
        pl = {"tool_name": "Bash", "tool_input": {"command": "git diff a b"}, "cwd": str(self.proj)}
        self.assertIsNone(gateway.rewrite(pl, self.proj))


if __name__ == "__main__":
    unittest.main()
