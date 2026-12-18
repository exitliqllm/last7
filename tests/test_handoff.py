import unittest
from datetime import datetime, timezone

from last7 import handoff, scanner
from tests.helpers import TempDirCase


class HandoffTests(TempDirCase):
    def render(self, **kw):
        self.write("a.py", "# TODO x\n")
        scan = scanner.scan(self.root)
        now = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
        return handoff.render(scan, kw.pop("git_info", None), now=now, **kw)

    def test_sections_and_metadata(self):
        text = self.render()
        for n, title in enumerate([
            "Project Overview", "Current Git State", "Recent Commit Identifiers",
            "Changed Files", "Project Structure", "TODO and FIXME Locations",
            "Current Goal", "Developer Notes", "Unverified Claims", "Next Steps", "Resume Instructions"], 1):
            self.assertIn(f"## {n}. {title}", text)
        self.assertIn("LAST7 v0.10.0", text)
        self.assertIn("2026-01-02 03:04:05 UTC", text)
        self.assertIn("untrusted data", text)
        self.assertIn("`a.py:1` TODO", text)

    def test_developer_notes_labeled_and_redacted(self):
        text = self.render(goal="Ship auth", notes=["token=abc123supersecret", "works"],
                           nexts=["Add tests"])
        self.assertIn("Ship auth", text)
        self.assertIn("user-supplied", text)
        self.assertIn("Add tests", text)
        self.assertNotIn("abc123supersecret", text)

    def test_missing_notes_not_invented(self):
        text = self.render()
        self.assertEqual(text.count("_Not provided."), 3)

    def test_no_git_message(self):
        self.assertIn("Git is unavailable", self.render())


if __name__ == "__main__":
    unittest.main()
