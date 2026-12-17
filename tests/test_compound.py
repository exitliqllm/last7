import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

from last7 import reduce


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
        out = subprocess.run(command, shell=True, cwd=self.d, capture_output=True, text=True).stdout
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
        for command in ["git log -p", "cd %s && git log -p" % shlex.quote(str(self.d))]:
            out, got = self.run_hook(command)
            view = got["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
            self.assertLess(len(view), len(out) // 2)
            self.assertIn(out, [p.read_text() for p in self.d.glob(".last7/runtime/spill/*.txt")])

    def test_classification(self):
        for c in ["git log -p", "cd /a && git log -p", "git log -p 2>&1", "grep 'a;b' f", "pytest > out.txt"]:
            self.assertTrue(reduce.single_command(c), c)
        for c in ["git log -p | head -50", "a | b", "a |& b", "sh -c 'a; b'", "bash -c 'a'", "/bin/zsh -lc 'a; b'", "env X=1 bash -c 'a'", "eval 'a; b'",
                  "source x.sh", ". x.sh", "$CMD", "xargs -I_ cat _", r"find . -exec cat {} +", "cat <(a)", "a; b", "a && b", "a || b", "a & b", "a\nb", "(a; b) | tail", "echo $(a; b)", "echo `a`", "{ a; b; }", "git log a#b; ls",
                  "cat <<EOF\nx\nEOF", "echo 'unterminated", "cd /a; b", "", None]:
            self.assertFalse(reduce.single_command(c), repr(c))


if __name__ == "__main__":
    unittest.main()
