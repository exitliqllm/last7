"""Free-forever integrity, optional Early Believer receipt, personal value receipt, landing page and purchase transparency."""
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from last7 import believer, pay, reduce, value

ROOT = Path(__file__).resolve().parent.parent
NO_REDUCTION = "output reduction is unsupported on Windows: the owner-only spill file cannot be verified"


class Tty(io.StringIO):
    def isatty(self):
        return True


class Env(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"LAST7_CONFIG_DIR": self.tmp.name, "HOME": self.tmp.name}, clear=False)
        p.start(); self.addCleanup(p.stop)
        os.environ.pop("CI", None)


class FailClosedAndIsolated(Env):
    def test_payment_or_badge_failure_cannot_affect_the_engine(self):
        for mod in ("reduce", "gateway", "guard", "optimizer", "apex", "quota", "store", "intel", "usage"):
            self.assertNotRegex((ROOT / "last7" / f"{mod}.py").read_text(encoding="utf-8"), r"\bpay\b.*import|import pay|from \. import .*\bpay\b", mod)
            src = (ROOT / "last7" / f"{mod}.py").read_text(encoding="utf-8")
            self.assertNotRegex(src, r"believer|value\b.*import|import value|funding", mod)
        with mock.patch.dict(os.environ, {"LAST7_CONFIG_DIR": "/nonexistent/readonly"}):
            self.assertIsNone(believer.badge_line())
            self.assertEqual(value.invitation({"measured": {"optimized_operations_with_retained_original": 99, "recovery_integrity": {"failed": 0}}}, Tty()) != [], True)   # unwritable state: still no exception

    @unittest.skipIf(os.name == "nt", NO_REDUCTION)
    def test_no_commercial_text_in_model_facing_output(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve(); (root / ".git").mkdir()
            text = "\n".join("compiling module_%d ok in %dms" % (i, i % 7) for i in range(900))
            os.environ["HOME"] = d
            out = reduce.post({"tool_name": "Bash", "tool_input": {"command": "pytest"}, "tool_response": {"stdout": text, "stderr": "", "interrupted": False}}, root)
            view = out["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
        self.assertIsNone(re.search(r"believer|\$5|purchase|checkout|\bbuy\b|donat|usdt", view, re.I))
        self.assertIn("sha256", view)   # recovered text is verifiable
        self.assertTrue(view.rstrip().rsplit("\n", 1)[1].startswith("[LAST7 reduced"))


class ValueReceipt(Env):
    def project(self, n, tamper=False):
        d = Path(tempfile.mkdtemp()); self.addCleanup(__import__("shutil").rmtree, d, True)
        sp = d / ".last7" / "runtime" / "spill"; sp.mkdir(parents=True, mode=0o700)
        import hashlib
        for i in range(n):
            data = ("x%d\n" % i * 50).encode()
            (sp / (hashlib.sha256(data).hexdigest()[:24] + ".txt")).write_bytes(data if not (tamper and i == 0) else data + b"!")
        return d

    def test_measured_only_no_savings_inferred(self):
        rep = value.collect(self.project(3))
        self.assertEqual(rep["measured"]["optimized_operations_with_retained_original"], 3)
        self.assertEqual(rep["ai_requests_made_by_the_optimizer"], 0)
        self.assertEqual((rep["estimates"], rep["projections"]), ("none", "none"))
        flat = json.dumps(rep).lower()
        self.assertNotIn("saved", flat)
        self.assertIn("not_computed", rep)

    def test_tamper_is_reported(self):
        self.assertEqual(value.collect(self.project(3, tamper=True))["measured"]["recovery_integrity"]["failed"], 1)

    def test_single_invitation_after_value_with_permanent_dismissal(self):
        rep = value.collect(self.project(value.INVITE_MIN_OPS))
        self.assertEqual(len(value.invitation(rep, Tty())), 1)
        self.assertEqual(value.invitation(rep, Tty()), [])                         # once only
        os.remove(value._state_file())
        self.assertEqual(value.run(["--dismiss-invite"]), 0)
        self.assertEqual(value.invitation(rep, Tty()), [])                         # dismissed for good
        os.remove(value._state_file())
        self.assertEqual(value.invitation(rep, io.StringIO()), [])                 # never on redirected output
        few = value.collect(self.project(2)); self.assertEqual(value.invitation(few, Tty()), [])
        bad = value.collect(self.project(value.INVITE_MIN_OPS, tamper=True)); self.assertEqual(value.invitation(bad, Tty()), [])

    def test_json_output_has_no_invitation(self):
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            value.run(["--json", "--path", str(self.project(20))])
        self.assertNotIn("Early Believer", buf.getvalue())


class FreeProduct(Env):
    def test_demo_and_core_commands_need_no_account_key_or_network(self):
        import subprocess, sys
        env = {**os.environ, "PYTHONPATH": str(ROOT)}
        r = subprocess.run([sys.executable, "-m", "last7", "status", "--demo"], capture_output=True, text=True, env=env, cwd=self.tmp.name)
        self.assertEqual(r.returncode, 0)
        r = subprocess.run([sys.executable, "-m", "last7", "believer"], capture_output=True, text=True, env=env, cwd=self.tmp.name)
        self.assertIn("fully functional without one", r.stdout)
        r = subprocess.run([sys.executable, "-m", "last7", "buy", "--print"], capture_output=True, text=True, env=env, cwd=self.tmp.name)
        self.assertEqual(r.returncode, 0); self.assertIn("Every feature is free. Pay $5 only if LAST7 earns it.", r.stdout)
        for n in pay.NETWORKS.values():
            pass
        for w in (c["warning"] for c in pay.page_config()["networks"].values()):
            self.assertIn("recovery is not guaranteed", w)
        self.assertNotRegex((ROOT / "last7" / "pay_page.html").read_text(encoding="utf-8"), r"cannot be recovered|unlock(s)? nothing")
        self.assertIn("TKQSYggt9xt3aR7qZogEbavr9vsQ9hCVsb", r.stdout)   # the owner-confirmed TRC20 address (default network)
        self.assertIn("0xDCb31ba2AE43CFc365E05619067b684482cf00Fd", r.stdout)   # BEP20 alternative, owner-confirmed

    def test_license_dependencies_and_no_gating_code(self):
        self.assertIn("MIT License", (ROOT / "LICENSE").read_text(encoding="utf-8"))
        py = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("dependencies = []", py)
        for f in (ROOT / "last7").glob("*.py"):
            self.assertNotRegex(f.read_text(encoding="utf-8"), r"is_believer|require_license|activation[_ ]key|trial_expired|premium_only", f.name)


class InstallScript(unittest.TestCase):
    sh = (ROOT / "scripts" / "install.sh").read_text(encoding="utf-8")

    def test_script_is_valid_and_never_weakens_tls_or_uses_sudo(self):
        import subprocess
        self.assertEqual(subprocess.run(["sh", "-n", str(ROOT / "scripts" / "install.sh")]).returncode, 0)
        code = "\n".join(l for l in self.sh.splitlines() if not l.lstrip().startswith("#"))   # the header comment may say "no sudo"
        self.assertNotRegex(code, r"sudo|--trusted-host|--insecure|curl[^\n]*\s-k\b|PIP_CERT|PYTHONHTTPSVERIFY|verify\s*=\s*False|CERT_NONE")
        self.assertIn("mac_ver", self.sh)                      # skips Pythons whose pip cannot verify certificates on macOS
        self.assertIn("--uninstall", self.sh); self.assertIn("LAST7_REF", self.sh)

    @unittest.skipIf(os.name == "nt", "install.sh is POSIX-only: it expects a venv bin/ folder and /-rooted paths")
    def test_upgrade_is_transactional_and_data_is_separate(self):
        import os, subprocess, tempfile
        t = Path(tempfile.mkdtemp()); home = t / "h"; (home / ".last7").mkdir(parents=True); (home / ".last7" / "key").write_text("k")
        dest = t / "share" / "last7"; dest.mkdir(parents=True); (dest / ".last7-venv").touch(); (dest / "OLD").write_text("old")
        env = {**os.environ, "HOME": str(home), "LAST7_HOME": str(dest), "LAST7_BIN": str(t / "bin"), "LAST7_SRC": str(t / "nonexistent-src")}
        r = subprocess.run(["sh", str(ROOT / "scripts" / "install.sh")], env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)                                  # failed upgrade...
        self.assertEqual((dest / "OLD").read_text(encoding="utf-8"), "old")                   # ...restores the previous install
        self.assertFalse(Path(str(dest) + ".prev").exists())
        self.assertEqual((home / ".last7" / "key").read_text(encoding="utf-8"), "k")          # data untouched
        for bad in (str(home), str(home / ".last7"), "/"):
            r = subprocess.run(["sh", str(ROOT / "scripts" / "install.sh")], env={**env, "LAST7_HOME": bad}, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0); self.assertIn("refusing", r.stderr)
        r = subprocess.run(["sh", str(ROOT / "scripts" / "install.sh"), "--uninstall"], env={**env, "LAST7_HOME": str(dest)}, capture_output=True, text=True)
        self.assertEqual((home / ".last7" / "key").read_text(encoding="utf-8"), "k"); self.assertFalse(dest.exists())

    @unittest.skipIf(os.name == "nt", "install.sh is POSIX-only")
    def test_venv_preflight(self):
        import subprocess, sys
        # Limit discovery to our candidates, including on hosts with framework Pythons.
        script = re.sub(r"^for c in .*; do$", "for c in first second; do", self.sh, flags=re.M)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            dest = home / "install"
            dest.mkdir()
            (dest / ".last7-venv").touch()
            (dest / "old").touch()
            data = home / ".last7"
            data.mkdir()
            (data / "config").write_text("keep")
            env = {"HOME": tmp, "PATH": tmp + os.pathsep + os.defpath, "LAST7_HOME": str(dest),
                   "REAL_PYTHON": sys.executable, "LAST7_SRC": str(home / "missing")}
            # Run the real probe with a module missing. Stop at venv creation, before pip.
            def make_candidate(name, missing):
                candidate = home / name
                candidate.write_text(f'''#!/bin/sh
if [ "$1" = -m ]; then echo {name} > "$HOME/attempt"; exit 1; fi
exec "$REAL_PYTHON" -I -c 'import sys
for module in ("venv", "ensurepip"):
    sys.modules[module] = None if module == "{missing}" else type(sys)(module)
exec(sys.stdin.read())'
''')
                candidate.chmod(0o700)

            make_candidate("first", "ensurepip")
            make_candidate("second", "venv")
            result = subprocess.run(["sh"], input=script, env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((home / "attempt").exists(), result.stderr)
            self.assertIn(f"python{sys.version_info.major}.{sys.version_info.minor}-venv", result.stderr)
            self.assertTrue((dest / "old").exists())
            self.assertEqual((data / "config").read_text(), "keep")

            # Only the second interpreter now has both modules.
            make_candidate("second", "")
            result = subprocess.run(["sh"], input=script, env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)  # deliberate stop
            self.assertEqual((home / "attempt").read_text().strip(), "second")
            self.assertTrue((dest / "old").exists())

    def test_script_default_ref_matches_the_release_version(self):
        from last7 import __version__
        self.assertIn(f'LAST7_REF:-v{__version__}', self.sh)
        self.assertIn(f"/v{__version__}/scripts/install.sh", (ROOT / "README.md").read_text(encoding="utf-8"))


class Landing(unittest.TestCase):
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")

    def test_structure_pricing_and_transparency(self):
        for n in range(1, 9):
            self.assertIn(f'<div class="n"', self.html)
            self.assertIn(f">{n:02d}</div>", self.html)
        for s in ("Your AI is powerful. Make it", "Install LAST7", "$5.", "#FD5603", "Pay $5 only if LAST7 earns it",
                  "UNMEASURED", "not established", "PROJECTION", "last7 buy", "MIT", "5 USDT", "TRC20", "BEP20"):
            self.assertIn(s, self.html)
        self.assertLess(self.html.index('id="install"'), self.html.index('id="early-believer"'))   # free install precedes pricing
        self.assertNotIn("checkout.json", self.html)                                             # no checkout service: nothing is sold on this site
        self.assertNotRegex(self.html, r"(?i)<form|<input|card number")
        self.assertNotRegex(self.html, r"(?i)countdown|only \d+ left|limited time|hurry|guilt|donat")

    def test_lightweight_private_responsive_accessible(self):
        self.assertLess(len(self.html.encode()), 40_000)
        self.assertNotRegex(self.html, r'<script[^>]+src=|<link[^>]+href=|@import|url\(http')
        self.assertIn('name="viewport"', self.html)
        self.assertIn("prefers-reduced-motion", self.html)
        self.assertIn(":focus-visible", self.html)
        self.assertIn('lang="en"', self.html)
        urls = set(re.findall(r"https?://[^\s\"'<)]+", self.html))
        self.assertTrue(all(u.startswith(("https://github.com/vasabiiagent/last7", "http://localhost")) for u in urls), urls)

    def test_numbers_match_the_evidence(self):
        from benchmarks import economics144 as e
        t = e.tier1()
        n, l = t["Native Claude"], t["LAST7 Pre-APEX (reduce+gateway)"]
        self.assertEqual((round(e.rel(n, l, "cost_per_accepted_usd"), 1), round(e.rel(n, l, "mean_total_tokens"), 1), round(e.rel(n, l, "mean_wall_s"), 1)), (-25.6, -34.6, -32.9))
        for s in ("25.6%", "34.6%", "32.9%", "$0.0726", "$0.0540", "105,689", "69,087", "14 &rarr; 10", "28.6%", "~1.40"):
            self.assertIn(s, self.html)
        page = (ROOT / "last7" / "pay_page.html").read_text(encoding="utf-8")   # the payment page repeats the same verified figures with their limits
        for s in ("−25.6%", "−34.6%", "−32.9%", "$0.0726 → $0.0540", "105,689 → 69,087", "23.4 s → 15.7 s", "14 → 10", "one workload family", "Not a universal claim", "unmeasured", "not established"):
            self.assertIn(s, page)


class Readme(unittest.TestCase):
    def test_product_first_free_install_and_honest_matrix(self):
        r = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertLess(r.index("## Install (free"), r.index("Optional: pay $5 only if LAST7 earns it"))
        for s in ("last7 buy", "BEP20", "not proof of who sent it", "Planned", "Unverified", "Verified", "pipx uninstall last7", "guard uninstall", "nothing in installation or execution asks for payment"):
            self.assertIn(s, r)
        self.assertNotRegex(r, r"(?i)requires? (a )?(purchase|payment|license key)")


if __name__ == "__main__":
    unittest.main()
