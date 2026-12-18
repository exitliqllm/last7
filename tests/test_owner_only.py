import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from last7 import store


class OwnerOnly(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_atomic_write_keeps_every_byte(self):
        text = "a\nb\r\nc \u00e9\n"
        path = self.root / "x.txt"
        store.atomic_write(path, text)
        self.assertEqual(path.read_bytes(), text.encode("utf-8"))

    def test_spill_directory_is_owner_only_and_a_wider_file_is_noticed(self):
        spill = store._make(self.root, "spill")
        self.assertTrue(store.owner_only(spill))
        f = spill / "a.txt"
        store.atomic_write(f, "data")
        self.assertTrue(store.owner_only(f))
        if os.name == "nt":
            subprocess.run(["icacls", str(f), "/grant", "*S-1-1-0:R"], check=True, capture_output=True)   # Everyone
        else:
            f.chmod(0o644)
        self.assertFalse(store.owner_only(f))


class Decision(unittest.TestCase):
    """The Windows decision rule is pure, so its security cases run on every platform."""
    U, ADMIN, SYS, EVERYONE, OTHER = "S-1-5-21-1-1-1-1001", "S-1-5-32-544", "S-1-5-18", "S-1-1-0", "S-1-5-21-1-1-1-1002"

    def test_private_shapes_pass(self):
        for owner in (self.U, self.ADMIN):
            self.assertTrue(store._private(self.U, {self.U}, owner))
            self.assertTrue(store._private(self.U, {self.SYS, self.ADMIN, "S-1-3-4"}, owner))   # as the CI runner shows it

    def test_everything_else_fails_closed(self):
        for granted in ({self.EVERYONE}, {self.U, self.OTHER}, {"S-1-5-32-545"}, {self.U, "unrecognized-ace-1"}, {self.U, "S-1-5-11"}):
            self.assertFalse(store._private(self.U, granted, self.U), granted)
        for owner in (self.OTHER, None, ""):                     # owner aliases never rescue a foreign or unknown owner
            self.assertFalse(store._private(self.U, {"S-1-3-4"}, owner), owner)
            self.assertFalse(store._private(self.U, {self.U}, owner), owner)
        self.assertFalse(store._private(None, {self.U}, self.U))


@unittest.skipUnless(os.name == "nt", "Windows access lists")
class WindowsHardening(unittest.TestCase):
    def test_harden_repairs_a_widened_folder_and_denies_nothing_to_the_user(self):
        import subprocess, tempfile
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x"; p.mkdir()
            subprocess.run(["icacls", str(p), "/grant", "*S-1-1-0:(OI)(CI)R"], check=True, capture_output=True)
            self.assertFalse(store.owner_only(p))                # Everyone can read: noticed
            store.harden(p)
            self.assertTrue(store.owner_only(p), store.acl_report(p))
            f = p / "a.txt"; store.atomic_write(f, "data")      # the owner can still write, and new files stay private
            self.assertEqual(f.read_text(), "data")
            self.assertTrue(store.owner_only(f), store.acl_report(f))

    def test_a_folder_that_cannot_be_hardened_is_not_private(self):
        import tempfile
        from unittest import mock
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x"; p.mkdir()
            subprocess.run(["icacls", str(p), "/grant", "*S-1-1-0:(OI)(CI)R"], check=True, capture_output=True)
            with mock.patch("subprocess.run", side_effect=OSError("icacls unavailable")):
                store.harden(p)                                  # must not raise
            self.assertFalse(store.owner_only(p))                # and the folder is still refused


if __name__ == "__main__":
    unittest.main()
