#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# T138 S1 regression: SSRF blocklist for /api/upload-from-url.
# Headless & network-free: literal-IP URLs go through the real getaddrinfo
# (numeric addresses never hit DNS); hostname cases monkeypatch _resolve.
# Auto-discovered by edablo-build-ok (backend/scripts/test_*.py).
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from backend import ssrf_guard as sg  # noqa: E402

FAILS = []


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        FAILS.append(label)


# ── _ip_is_public: raw ranges ────────────────────────────────────
for ip in ["127.0.0.1", "10.0.0.5", "172.18.0.12", "192.168.1.1",
           "169.254.169.254", "0.0.0.0", "255.255.255.255", "100.64.1.1",
           "224.0.0.1", "::1", "fe80::1", "fe80::1%eth0", "fd00::1"]:
    check(f"{ip} is NOT public", not sg._ip_is_public(ip))

for ip in ["93.184.216.34", "8.8.8.8", "2606:4700::6810:84e5"]:
    check(f"{ip} IS public", sg._ip_is_public(ip))

check("garbage ip rejected", not sg._ip_is_public("not-an-ip"))

# ── URL layer: scheme / port / host, literal IPs (no DNS needed) ─
check("cloud metadata blocked",
      sg.check_public_url("http://169.254.169.254/latest/meta-data/") is not None)
check("docker PG blocked",
      sg.check_public_url("http://172.18.0.12:80/") is not None)
# T1501: these assertions used to call is_safe_public_url(), a one-line wrapper no
# production path ever used -- the test was the only thing keeping it alive, which is
# coverage of a contract nobody runs. They now call check_public_url() directly, the
# function production DOES use; `is None` / `is not None` is exactly what the wrapper
# returned, so not one case is lost.
check("loopback blocked", sg.check_public_url("http://127.0.0.1/x") is not None)
check("v6 loopback blocked", sg.check_public_url("http://[::1]/x") is not None)
check("public literal IP passes",
      sg.check_public_url("https://93.184.216.34/file.png") is None)

check("ftp scheme blocked", sg.check_public_url("ftp://example.com/a") is not None)
check("file scheme blocked", sg.check_public_url("file:///etc/passwd") is not None)
check("empty url blocked", sg.check_public_url("") is not None)
check("no-host url blocked", sg.check_public_url("http://") is not None)
check("exotic port blocked",
      sg.check_public_url("http://93.184.216.34:8080/") is not None)
check("port 443 allowed", sg.check_public_url("https://93.184.216.34:443/") is None)
check("port 80 allowed", sg.check_public_url("http://93.184.216.34:80/") is None)
check("invalid port blocked",
      sg.check_public_url("http://93.184.216.34:99999/") is not None)

# ── hostname cases via monkeypatched resolver ────────────────────
_orig = sg._resolve

sg._resolve = lambda h: ["93.184.216.34"]
check("public hostname passes", sg.check_public_url("https://example.com/f") is None)
check("reason is None for safe url",
      sg.check_public_url("https://example.com/f") is None)

sg._resolve = lambda h: ["10.0.0.7"]
check("hostname->private blocked",
      sg.check_public_url("https://evil.example/f") is not None)

# mixed A records: ONE private resolution poisons the whole set
sg._resolve = lambda h: ["93.184.216.34", "172.18.0.12"]
check("mixed public+private blocked",
      sg.check_public_url("https://rebind.example/f") is not None)


def _raise(_h):
    import socket
    raise socket.gaierror("NXDOMAIN")


sg._resolve = _raise
check("unresolvable host blocked",
      sg.check_public_url("https://no-such-host.invalid/f") is not None)

sg._resolve = _orig

# ── summary ──────────────────────────────────────────────────────
print(f"\n{len(FAILS)} failures")
if FAILS:
    sys.exit(1)
print("ALL PASS")
