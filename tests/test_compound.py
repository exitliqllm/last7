import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from last7 import reduce


def _git_bash():
    return str(Path(shutil.which("git")).resolve().parent.parent / "bin" / "bash.exe")   # not System32's WSL launcher


def _sh(command, cwd):
    """Run a POSIX shell command: the system shell on POSIX, Git Bash on Windows (what Claude Code uses there)."""
    if os.name == "nt":
        return subprocess.run([_git_bash(), "-c", command], cwd=cwd, capture_output=True, encoding="utf-8").stdout
    return subprocess.run(command, shell=True, cwd=cwd, capture_output=True, text=True).stdout


class Compound(unittest.TestCase):
    """Real commands on real output: a `git log -p` view must never swallow what other commands printed."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name).resolve()
        self.git("init", "-q")
        for n in range(3):   # three commits: the structured log view, which dropped appended output
            for i in range(8):
                (self.d / f"f{i}.py").write_text("".join(f"def fn{k}():\n    return {k + n}\n" for k in range(30)))
            self.git("add", "-A")
            self.git("commit", "-qm", f"change {n}")
        (self.d / "calc.py").write_text("MARKER_APPENDED\n")

    def git(self, *a):
        subprocess.run(["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)

    def run_hook(self, command):
        out = _sh(command, self.d)
        return out, reduce.post({"tool_name": "Bash", "tool_input": {"command": command}, "tool_response": {"stdout": out}}, self.d)

    def test_compound_output_stays_native_and_nothing_is_retained(self):
        both = "git log -p; cat calc.py"
        for command in [both, "git log -p && cat calc.py", "false || git log -p && cat calc.py", "git log -p\ncat calc.py", "git log -p | cat - calc.py",
                        "(%s)" % both, "{ %s; }" % both, "sh -c '%s'" % both, "bash -c '%s'" % both, "eval '%s'" % both, 'echo "$(%s)"' % both,
                        r"find calc.py -exec git log -p \; -exec cat {} \;"]:
            out, got = self.run_hook(command)
            self.assertIn("MARKER_APPENDED", out)
            self.assertIsNone(got, command)
        self.assertFalse((self.d / ".last7").exists())

    def test_single_command_is_still_reduced_and_recoverable(self):
        for command in ["git log -p", "git log -p 2>&1", "cd %s && git log -p" % ("." if os.name == "nt" else self.d)]:   # drive-letter paths contain ":" and stay native by design
            out, got = self.run_hook(command)
            view = got["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
            self.assertLess(len(view), len(out) // 2)
            self.assertIn(out, [p.read_text() for p in self.d.glob(".last7/runtime/spill/*.txt")])

    def test_wrappers_scripts_and_dynamic_commands_stay_native(self):
        both = "git log -p; cat calc.py"
        (self.d / "wrap.sh").write_text("#!/bin/sh\n%s\n" % both)
        (self.d / "wrap.sh").chmod(0o755)
        script = "import subprocess\nsubprocess.run([%r, '-c', %r])\n" % (_git_bash(), both) if os.name == "nt" else "import os\nos.system(%r)\n" % both   # os.system is cmd.exe on Windows
        (self.d / "both.py").write_text(script)
        (self.d / "Makefile").write_text("both:\n\t@%s\n" % both)
        py = "python3" if os.name != "nt" else '"%s"' % __import__("sys").executable.replace("\\", "/")   # Git Bash has no reliable python3
        with mock.patch.dict(os.environ, {"SHELL": "/bin/sh"}):
            for command in ['env "$SHELL" -c "%s"' % both, 'env $SHELL -c "%s"' % both, 'nice "$SHELL" -c "%s"' % both, 'nohup "$SHELL" -c "%s"' % both,
                            './wrap.sh -c "%s"' % both, "./wrap.sh", "%s both.py" % py] + (["make both"] if shutil.which("make") else []):
                out, got = self.run_hook(command)
                self.assertIn("MARKER_APPENDED", out, command)
                self.assertIsNone(got, command)
        self.assertFalse((self.d / ".last7").exists())

    def test_allowlist(self):
        for c in ["git log -p", "git diff", "git diff review-base review-head", "git log --stat -5", "cd /a && git log -p", "git log -p 2>&1", "cat report",
                  "cd a/b && cat ./x.log 2>&1", "pytest", "pytest -q tests/test_a.py", "python3 -m pytest -x", "python3 -m unittest -v", "python -m unittest discover -q"]:
            self.assertTrue(reduce.single_command(c), c)
        for c in ['env "$SHELL" -c "a; b"', "su -c 'a; b'", "ssh host 'a; b'", "busybox ash -c 'a'", "timeout 5 git log -p", "nice git log -p", "sudo git diff",
                  "command git log", "X=1 git log", "/usr/bin/git log", "git -c alias.x=!ls x", "git x", "git log --exec=ls", "git log -p | head -50", "git log > f",
                  "cat a b", "cat *", "cat -n a", "cat $F", "cat <(a)", "python3 run.py", "python3 -c 'print()'", "make", "npm test", "./wrap.sh",
                  "unknown-wrapper git log -p", "g log", "sh -c 'a'", "eval git log", "xargs git log", "echo $(a)", "echo `a`", "a; b", "a && b", "a\nb",
                  "git log\nls", "cd $D && git log", "cd -P /a && git log", "cd /a && ls && git log", "git log && ls", "", None]:
            self.assertFalse(reduce.single_command(c), repr(c))

if __name__ == "__main__":
    unittest.main()
