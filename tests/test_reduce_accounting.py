import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from last7 import reduce

NOTICE = re.compile(r"\n\[LAST7 reduced successful output: \d+ of \d+ chars shown, (\d+) of (\d+) lines\.")


class Accounting(unittest.TestCase):
    """Real `git log` output: the counts must describe original lines only, and nothing may be claimed that is not shown."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name).resolve()
        self.git("init", "-q")
        for n in range(3):
            for i in range(8):
                (self.d / f"f{i}.py").write_text("".join(f"def fn{k}():\n    return {k + n}\n" for k in range(30)))
            self.git("add", "-A")
            self.git("commit", "-qm", f"change {n}\n\n" + "body line\n" * 3)

    def git(self, *a):
        return subprocess.run(["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True, text=True).stdout

    def check(self, text):
        view = reduce.reduce(text, "REF", command="git log")
        m = NOTICE.search(view)
        shown = [l for l in view[:m.start()].split("\n") if not l.startswith("[... ")]
        total = len(text.splitlines())
        self.assertEqual((int(m[1]), int(m[2])), (len(shown), total))
        self.assertTrue(set(shown) <= set(text.split("\n")))
        return view, total - len(shown)

    def test_patch_log_counts_every_omitted_line_and_claims_no_summary(self):
        for text in (self.git("log", "-p"), self.git("log", "-p").rstrip("\n")):
            view, omitted = self.check(text)
            self.assertIn("[... %d original lines omitted" % omitted, view)
            self.assertNotIn("files-changed", view)

    def test_stat_log_keeps_and_claims_the_summaries(self):
        for n in range(3, 40):   # enough message body that the compact view is chosen
            (self.d / "f0.py").write_text(f"x = {n}\n")
            self.git("commit", "-qam", f"change {n}\n\n" + "a long body line explaining the change\n" * 12)
        text = self.git("log", "--stat")
        view, omitted = self.check(text)
        self.assertIn("files-changed summary are kept", view)
        self.assertEqual(len(re.findall(r"^ \d+ files? changed", view, re.M)), len(re.findall(r"^ \d+ files? changed", text, re.M)))

    def test_the_hook_retains_exactly_what_it_receives(self):
        for text in (self.git("log", "-p"), self.git("log", "-p").rstrip("\n")):
            got = reduce.post({"tool_name": "Bash", "tool_input": {"command": "git log -p"}, "tool_response": {"stdout": text}}, self.d)
            path = got["hookSpecificOutput"]["updatedToolOutput"]["stdout"].rsplit("Full output: ", 1)[1].rstrip("]")
            self.assertEqual(Path(path).read_bytes(), text.encode())


if __name__ == "__main__":
    unittest.main()
