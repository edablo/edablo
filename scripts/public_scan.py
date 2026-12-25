#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Refuse real-world data in the tree: addresses, people, servers.

    python3 scripts/public_scan.py                 scan every tracked file
    python3 scripts/public_scan.py DIR             scan a folder that is not a git tree
    python3 scripts/public_scan.py --extra FILE    also refuse the regexes in FILE (one per
                                                   line, `#` = comment); for names that must
                                                   not be written down here

Finds: public IPv4 addresses, e-mail addresses outside the reserved domains, Polish phone
numbers and tax ids, home folders of a server, the company name outside the licence.
Use example.com, 192.0.2.x and +48 000 000 000 in examples. An exception needs a line in
ALLOW with its reason. Exit 0 = clean, 1 = findings, 2 = nothing was scanned.
Secrets are gitleaks' job, not this one's. Standard library only.
"""
from __future__ import annotations

import ipaddress
import os
import re
import subprocess
import sys

BINARY = re.compile(r"\.(png|ico|jpe?g|gif|webp|ttf|otf|woff2?|pdf|glb|gz|zip|mp4|webm)$", re.I)
SKIP_DIRS = {".git", "node_modules", "dist", "__pycache__"}

IPV4 = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.]*\d)")
EMAIL = re.compile(r"(?<![\w.%+-])[\w.%+-]+@((?:[a-z0-9-]+\.)+[a-z]{2,})(?![\w-])", re.I)
RESERVED = re.compile(r"(^|\.)(example\.(com|org|net)|example|invalid|test|localhost|local|demo)$", re.I)
RULES = [
    ("phone", re.compile(r"\+48[ -]?(?!000|123)\d{3}[ -]?\d{3}[ -]?\d{3}(?!\d)")),
    ("tax id", re.compile(r"\bNIP:? ?\d{3}-?\d{3}-?\d{2}-?\d{2}\b")),
    # A path starts at a boundary: "/panel/home/r/1" is a route, not a folder (T2484).
    ("server path", re.compile(r"(?<![\w/.-])/home/(?!YOU\b|user\b|me\b|edablo\b|node\b|runner\b)[a-z][\w-]*/")),
    ("company name", re.compile(r"(?<![a-z])edab(?!l[oe])", re.I)),
]

# Who grants the licence. The exact phrase is public on purpose; the same names anywhere
# else are still a finding.
LICENSOR = "Edgar Dąbrowski, trading as EDAB Automation"
ATTRIBUTION = "Built on edablo by EDAB Automation"     # required by NOTICE
BYLINE = "by EDAB Automation"                          # the cover of the manual (T2382)
PUBLISHER = '"name": "EDAB Automation"'                # the publisher in the site's structured data (T2564)

# (path regex, matched text regex, reason)
ALLOW = [
    (r".*", r"^(security|contact)@edablo\.com$", "the project's public addresses for security reports and everything else (T2382)"),
    (r"^(NOTICE|TRADEMARKS\.md|frontend/src/config/attribution\.js)$", r"^EDAB$", "the name the licence terms are about"),
    (r"^THIRD_PARTY_NOTICES\.md$", r"^mail@patrickwagesreiter\.at$", "the font's own copyright notice, kept verbatim"),
    (r"^scripts/(public_scan|test_public_scan)\.py$", r".*", "the rules and their own samples"),
    (r"(^|/)test_\w+\.py$", r"^93\.184\.21[56]\.\d+$", "example.com's address, a public address of nobody's in tests (T2454)"),
    (r"^backend/scripts/e2e_easy_install\.py$", r"^93\.184\.216\.\d+$", "the same address in the test of the one-file install (T2594)"),
    (r"^backend/scripts/test_proxy_address\.py$", r"^151\.101\.1\.\d$", "a public CDN's address, somebody else's server in this test (T2594)"),
    (r"(^|/)package-lock\.json$", r".*", "published metadata of npm packages"),
]


def files(root):
    if os.path.exists(os.path.join(root, ".git")):
        out = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True).stdout
        return [p for p in out.decode().split("\0") if p]
    found = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        found += [os.path.relpath(os.path.join(base, n), root) for n in names]
    return sorted(found)


def public_ip(text):
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if all(int(part) < 10 for part in text.split(".")):
        return False            # 1.2.3.4, 9.9.9.9 and outline numbers such as 1.4.2.1
    return ip.is_global and not ip.is_multicast


def scan_text(text, extra=()):
    """Yield (line number, rule, matched text)."""
    for n, line in enumerate(text.replace(LICENSOR, "the licensor").replace(ATTRIBUTION, "the attribution").replace(BYLINE, "the byline").replace(PUBLISHER, "the publisher").splitlines(), 1):
        for m in IPV4.finditer(line):
            if public_ip(m.group(0)):
                yield n, "public IP", m.group(0)
        for m in EMAIL.finditer(line):
            if not RESERVED.search(m.group(1)):
                yield n, "e-mail", m.group(0)
        for rule, rx in RULES:
            for m in rx.finditer(line):
                yield n, rule, m.group(0)
        for rx in extra:
            for m in rx.finditer(line):
                yield n, "private name", m.group(0)


def allowed(path, text):
    return any(re.search(p, path) and re.search(t, text) for p, t, _why in ALLOW)


def scan(root, extra=()):
    hits, scanned = [], 0
    for rel in files(root):
        full = os.path.join(root, rel)
        hits += [(rel, 0, rule, text) for _n, rule, text in scan_text(rel, extra)]
        if BINARY.search(rel) or os.path.islink(full) or not os.path.isfile(full):
            continue
        with open(full, "rb") as fh:
            text = fh.read().decode("utf-8", "replace")
        scanned += 1
        hits += [(rel, n, rule, found) for n, rule, found in scan_text(text, extra) if not allowed(rel, found)]
    return hits, scanned


def main(argv):
    extra = []
    if "--extra" in argv:
        i = argv.index("--extra")
        with open(argv[i + 1], encoding="utf-8") as fh:
            extra = [re.compile(x.strip(), re.I) for x in fh if x.strip() and not x.startswith("#")]
        argv = argv[:i] + argv[i + 2:]
        if not extra:
            print("public_scan: the --extra file holds no pattern")
            return 2
    root = argv[0] if argv else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    hits, scanned = scan(root, extra)
    for rel, n, rule, text in hits:
        print(f"{rel}:{n}: {rule}: {text}")
    if not scanned:
        print("public_scan: nothing scanned")
        return 2
    print(f"public_scan: {'FAIL' if hits else 'OK'} ({scanned} files, {len(hits)} finding(s), "
          f"{len(extra)} extra pattern(s))")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
