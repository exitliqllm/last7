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


if __name__ == "__main__":
    unittest.main()
