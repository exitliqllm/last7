"""Installing or removing LAST7 hooks must never widen the permissions of an existing settings file."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from last7 import guard


@unittest.skipIf(os.name == "nt", "settings files keep POSIX mode bits; Windows has none")
class SettingsPermissions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        (self.root / ".git").mkdir()
        (self.root / ".claude").mkdir()
        env = mock.patch.dict(os.environ, {"HOME": self.tmp.name})
        env.start()
        self.addCleanup(env.stop)
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        self.path = self.root / ".claude" / "settings.local.json"

    def mode(self):
        return stat.S_IMODE(self.path.stat().st_mode)

    def install(self, **kw):
        guard.apply_install(self.root, guard.plan_install(self.root, **kw))

    def test_existing_modes_are_preserved_by_install_policy_switch_and_uninstall(self):
        for seed in (0o640, 0o600, 0o644):
            with self.subTest(oct(seed)):
                self.path.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}))
                os.chmod(self.path, seed)
                self.install()
                self.assertEqual(self.mode(), seed)
                self.install(reduce=True, reduce_tools="adaptive")
                self.assertEqual(self.mode(), seed)
                guard.uninstall(self.root, False)
                self.assertEqual(self.mode(), seed)
                self.assertIn("permissions", json.loads(self.path.read_text()))

    def test_new_settings_file_keeps_the_previous_default(self):
        self.install()
        self.assertEqual(self.mode(), 0o644)
