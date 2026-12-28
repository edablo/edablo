#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2674: ci_failure_alert.py --scan starts the Security scan on dev, --scan-status reads it."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from skip_policy import skip_import  # noqa: E402

try:
    import ci_failure_alert as c
except Exception as e:  # noqa: BLE001
    skip_import("test_ci_scan_start", e)

failed = 0


def ok(name, cond):
    global failed
    failed += not cond
    print(("PASS  " if cond else "FAIL  ") + name)


class Resp:
    def __init__(self, code=204, runs=None):
        self.status_code, self._runs = code, runs

    def json(self):
        return {"workflow_runs": self._runs}

    def raise_for_status(self):
        pass


posts = []
real = c.requests.post, c.requests.get
try:
    c.requests.post = lambda url, **kw: posts.append((url, kw["json"])) or Resp(204)
    ok("--dry-run starts nothing", c.start_scan("t", True) == 0 and not posts)
    ok("a start is reported", c.start_scan("t", False) == 0)
    ok("...the scan, on dev", len(posts) == 1 and posts[0][0].endswith("/workflows/security-scan.yml/dispatches")
       and posts[0][1] == {"ref": "dev"})
    c.requests.post = lambda url, **kw: Resp(403)
    ok("a refusal is not a start", c.start_scan("t", False) == 1)
    for run, want in (({"conclusion": "success"}, 0), ({"conclusion": "failure"}, 1),
                      ({"conclusion": None, "status": "in_progress"}, 1)):
        c.requests.get = lambda url, r=run, **kw: Resp(200, [r])
        ok("status %s -> exit %d" % (run, want), c.print_scan_status("t") == want)
    c.requests.get = lambda url, **kw: Resp(200, [])
    ok("no run is not green", c.print_scan_status("t") == 1)
finally:
    c.requests.post, c.requests.get = real

print("%s" % ("ALL PASS" if not failed else "%d FAILED" % failed))
sys.exit(1 if failed else 0)
