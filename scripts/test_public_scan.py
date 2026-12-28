#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The public scan finds what it exists for, and stays quiet about the rest.

    python3 scripts/test_public_scan.py
"""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import public_scan as ps  # noqa: E402

BAD = {
    "public IP": "upstream 51.195.10.20:8083",
    "e-mail": "ask anna@some-company.pl",
    "phone": "+48 601 234 567",
    "tax id": "NIP: 525-234-56-78",
    "server path": "cd /home/ubuntu/app",
    "company name": "the EDAB server",
    "private name": "order for Acme Secret Ltd",
}
GOOD = [
    "anna@example.com, 192.0.2.10, 127.0.0.1, 172.18.0.5, 10.0.0.1", "step 1.4.2.1, peer 9.9.9.9",
    "version 2.4.1", "EDABLO and edablo-data, editable", "+48 000 100 201", "/home/YOU/edablo/",
    "https://x.pl/panel/home/r/1", "5 4 * * * /home/me/other.sh",
]
EXTRA = [re.compile("acme secret", re.I)]
fails = []
# The licensor's phrase is allowed as a whole; the same names outside it are not.
if list(ps.scan_text("Copyright (c) " + ps.LICENSOR, [re.compile("edgar|automation", re.I)])):
    fails.append("false alarm: the licensor")
if list(ps.scan_text(ps.ATTRIBUTION, [re.compile("automation", re.I)])):
    fails.append("false alarm: the attribution")
if list(ps.scan_text('"publisher": {"@type": "Organization", ' + ps.PUBLISHER + "}", [re.compile("automation", re.I)])):
    fails.append("false alarm: the publisher in the structured data")
for line in ('"name": "EDAB"', '"name": "EDAB Automation Ltd"', '"tenant": "EDAB Automation"', ps.PUBLISHER + ", ask EDAB"):
    if "company name" not in {r for _n, r, _t in ps.scan_text(line, EXTRA)}:
        fails.append("not found: the company's name in %r" % line)
if not list(ps.scan_text(ps.LICENSOR + "; ask EDAB", EXTRA)):
    fails.append("not found: the company's name next to the licensor's phrase")
for line in ("x=/home/ubuntu/app", "(/home/alice/x)", "'/home/bob/'"):   # a path after = ( ' is still a path
    if "server path" not in {r for _n, r, _t in ps.scan_text(line, EXTRA)}:
        fails.append("not found: server path in %r" % line)
for rule, line in BAD.items():
    if rule not in {r for _n, r, _t in ps.scan_text(line, EXTRA)}:
        fails.append(f"not found: {rule} in {line!r}")
for line in GOOD:
    for _n, rule, text in ps.scan_text(line, EXTRA):
        fails.append(f"false alarm: {rule} {text!r} in {line!r}")

# The project's own addresses (T2382): two mailboxes and the bare site name pass; any other use of the domain is a finding.
for text in ("security@edablo.com", "contact@edablo.com"):
    if not ps.allowed("README.md", text):
        fails.append(f"false alarm: {text}")
for text in ("sales@edablo.com", "dev@edablo.com"):
    if ps.allowed("README.md", text):
        fails.append(f"not found: {text}")
# Made-up servers in two tests (T2594): only those addresses, only in those files.
EASY, PROXY = "backend/scripts/e2e_easy_install.py", "backend/scripts/test_proxy_address.py"
for path, text, want in ((EASY, "93.184.216.66", True), (PROXY, "151.101.1.9", True), (EASY, "51.195.10.20", False),
                         (PROXY, "51.195.10.20", False), ("backend/main.py", "93.184.216.66", False), ("backend/main.py", "151.101.1.9", False)):
    if ps.allowed(path, text) != want:
        fails.append(f"{path}: {text} allowed is not {want}")
PRIVATE = os.path.join(HERE, "..", "private", "patterns.txt")
if os.path.exists(PRIVATE):   # private/ is not part of the export
    names = [re.compile(l.strip()) for l in open(PRIVATE, encoding="utf-8") if l.strip() and not l.startswith("#")]
    hit = lambda text: any(rx.search(text) for rx in names)  # noqa: E731
    for text in ("write to security@edablo.com.", "see [edablo.com](https://edablo.com)", "contact@edablo.com",
                 "https://docs.edablo.com/views/table.html", "[demo](https://demo.edablo.com)",
                 "curl -fsSL https://edablo.com/install.sh | sh", "https://edablo.com/img/demo.mp4",
                 "https://edablo.com/demo", "https://edablo.com/demo/", "https://edablo.com/demo/clinic",
                 "https://edablo.com/demo/production", "https://edablo.com/demo/service",
                 "https://edablo.com/demo/warehouse", "https://edablo.com/demo/construction", "https://edablo.com/demo/agency"):
        if hit(text):
            fails.append(f"false alarm in patterns.txt: {text!r}")
    for text in ("https://dev.edablo.com/docs", "edablo.com/api", "edablo.dev", "northwind.edablo.com",
                 "edablo.com/install.sh.bak", "https://xdocs.edablo.com",
                 "edablo.com/demo/other", "edablo.com/demo/rental/x", "edablo.com/demo-preview/", "dev.edablo.com/demo/"):
        if not hit(text):
            fails.append(f"not found by patterns.txt: {text!r}")

# The whole command, on a folder with one planted line, then without it, then empty.
run = lambda *a: subprocess.run([sys.executable, os.path.join(HERE, "public_scan.py"), *a],  # noqa: E731
                                capture_output=True, text=True).returncode
with tempfile.TemporaryDirectory() as d:
    if run(d) != 2:
        fails.append("an empty folder must not count as clean")
    path = os.path.join(d, "a.py")
    for text, want in ((BAD["public IP"], 1), (GOOD[0], 0)):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        if run(d) != want:
            fails.append(f"exit code for {text!r} is not {want}")

print("\n".join(fails) or f"PASS: public scan, {len(BAD)} rules fire, {len(GOOD)} clean lines pass")
sys.exit(1 if fails else 0)
