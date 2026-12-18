#!/usr/bin/env python3
"""Leak-scan tests, including the NEGATIVE CONTROL.

The negative control plants a file containing a fake hostname, a private LAN
address and a username, and asserts the scanner FIRES on it. A gate that
cannot fail is not a gate. The planted file lives in a temp dir and is
removed afterwards — it is never part of the repo.

Run:  python3 -m unittest discover -s tests -v
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import leak_scan  # noqa: E402

# Built by concatenation so this test file does not match its own scanner.
# Values are deliberately fake (TEST-NET-style), not the real infrastructure.
PLANTED_HOST = "Dragon" + "Cave"
PLANTED_USER = "xra" + "an"
PLANTED_IP = "192.168.99" + ".99"
PLANTED_KEY = "-----BEGIN RSA " + "PRIVATE KEY-----"


class NegativeControlTest(unittest.TestCase):
    def test_scanner_fires_on_planted_identifiers(self):
        d = tempfile.mkdtemp(prefix="leakscan-probe-")
        try:
            probe = os.path.join(d, "probe.txt")
            with open(probe, "w") as f:
                f.write(f"ssh {PLANTED_USER}@{PLANTED_HOST}\n")
                f.write(f"judge at http://{PLANTED_IP}:7071/v1\n")
                f.write(f"/home/{PLANTED_USER}/benchers/runs\n")
                f.write(PLANTED_KEY + "\n")
                f.write("ghp_" + "A" * 36 + "\n")
            findings = leak_scan.scan_tree(d)
            cats = {name for _, _, name, _ in findings}
            self.assertTrue(any("hostname" in c for c in cats), f"hostname not caught: {cats}")
            self.assertTrue(any("username" in c for c in cats), f"username not caught: {cats}")
            self.assertTrue(any("192.168" in c for c in cats), f"LAN address not caught: {cats}")
            self.assertTrue(any("home path" in c for c in cats), f"home path not caught: {cats}")
            self.assertTrue(any("PRIVATE KEY" in c or "private key" in c for c in cats),
                            f"private key not caught: {cats}")
            self.assertTrue(any("token" in c for c in cats), f"token not caught: {cats}")
        finally:
            shutil.rmtree(d)

    def test_cli_exit_code_1_on_planted_leak(self):
        d = tempfile.mkdtemp(prefix="leakscan-probe-")
        try:
            with open(os.path.join(d, "probe.txt"), "w") as f:
                f.write(f"host {PLANTED_HOST}\n")
            p = subprocess.run([sys.executable,
                                os.path.join(ROOT, "scripts", "leak_scan.py"), d],
                               capture_output=True, text=True)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            self.assertIn("LEAK SCAN FAILED", p.stdout)
        finally:
            shutil.rmtree(d)


class RepoCleanTest(unittest.TestCase):
    def test_repo_tree_is_clean(self):
        findings = leak_scan.scan_tree(ROOT)
        detail = "\n".join(f"{p}:{l}: {n}" for p, l, n, _ in findings)
        self.assertEqual(findings, [], f"private identifiers found in repo:\n{detail}")

    def test_cli_exit_code_0_on_repo(self):
        p = subprocess.run([sys.executable,
                            os.path.join(ROOT, "scripts", "leak_scan.py")],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("clean", p.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
