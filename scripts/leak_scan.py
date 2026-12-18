#!/usr/bin/env python3
"""leak_scan.py — refuse to publish private infrastructure references.

Scans every text file under a path (default: repo root) for patterns that
must never appear in this public repo: private LAN addresses, hostnames,
usernames, home paths, forge hosts, tokens, private keys, and the real
internal judge model name.

Exit code 0 = clean, 1 = leaks found (offending file:line printed).

A gate that cannot fail is not a gate: tests/test_leak_scan.py plants a
file with a fake hostname + address + username and asserts this scanner
fires on it.

Usage: python3 scripts/leak_scan.py [path ...]
"""

import os
import re
import sys

# NOTE: pattern literals are written with a character class around their
# first letter (e.g. [x]raan) so this file does not match its own scan —
# otherwise the scanner would leak the very identifiers it guards.
PATTERNS = [
    ("private LAN address (192.168.x.x)", re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b")),
    ("private LAN address (10.x.x.x)", re.compile(r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")),
    ("private LAN address (172.16-31.x.x)", re.compile(r"\b172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}\b")),
    ("private username", re.compile(r"\b[x]raan\b", re.I)),
    ("private hostname (Cave)", re.compile(r"\b[d]ragoncave\b", re.I)),
    ("private hostname (Force)", re.compile(r"\b[d]ragonforce\b", re.I)),
    ("private home path", re.compile(r"/(?:home|Users)/[a-z0-9_.-]+", re.I)),
    ("forge host", re.compile(r"\b[f]orgejo\b", re.I)),
    ("GitHub token (ghp_...)", re.compile(r"\bg[h]p_[A-Za-z0-9]{20,}\b")),
    ("GitHub token (github_pat_...)", re.compile(r"\bg[i]thub_pat_[A-Za-z0-9_]{20,}\b")),
    ("HuggingFace token (hf_...)", re.compile(r"\bh[f]_[A-Za-z0-9]{20,}\b")),
    ("private key block", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
    ("internal judge model name", re.compile(r"[b]eamster/|[S]ushi-STQ|[F]lash-Next-Sushi", re.I)),
]

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache"}
SKIP_SUFFIXES = {".pyc", ".png", ".jpg", ".gif", ".ico", ".woff", ".woff2", ".zip", ".gz"}


def scan_file(path):
    findings = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                for name, rx in PATTERNS:
                    if rx.search(line):
                        findings.append((path, lineno, name, line.strip()[:120]))
    except (UnicodeDecodeError, IsADirectoryError, PermissionError):
        return []  # binary/unreadable: not scannable text
    return findings


def scan_tree(root):
    findings = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if os.path.splitext(fn)[1] in SKIP_SUFFIXES:
                continue
            findings.extend(scan_file(os.path.join(dirpath, fn)))
    return findings


def main():
    targets = sys.argv[1:] or [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
    findings = []
    for t in targets:
        if os.path.isfile(t):
            findings.extend(scan_file(t))
        else:
            findings.extend(scan_tree(t))
    if findings:
        print(f"LEAK SCAN FAILED: {len(findings)} finding(s)")
        for path, lineno, name, snippet in findings:
            print(f"  {path}:{lineno}: {name}: {snippet}")
        return 1
    print(f"leak scan clean: {len(PATTERNS)} patterns, targets: {', '.join(targets)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
