#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""gitleaks over a repository, always the SAME gitleaks (T2454).

  python3 backend/scripts/check_gitleaks.py <repository>     history (`git`) and files (`dir`)

The version lives HERE and nowhere else: tag + image digest. Docker checks the digest, and
the tool is asked for its version before it scans, so a pull that fails, another image or a
tag that does not match the digest ends with exit 2 and nothing counts as scanned.

To bump it: `docker pull zricethezav/gitleaks:vX.Y.Z`, copy the line "Digest:" here together
with the tag, run this file on a clean export AND `edablo-public-sync run --plant secret`
(it must stop). The public workflow ci.yml installs the same release as a binary: change
GITLEAKS and GITLEAKS_SHA256 there too.

EDABLO_GITLEAKS_DIGEST replaces the digest, for the test that a wrong one refuses.
Exit: 0 = scanned and clean, 1 = a secret was found, 2 = NOT scanned.
"""
import os
import subprocess
import sys

IMAGE = "zricethezav/gitleaks"
VERSION = "v8.30.1"
DIGEST = "sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"


def image():
    return "%s:%s@%s" % (IMAGE, VERSION, os.environ.get("EDABLO_GITLEAKS_DIGEST") or DIGEST)


def docker(*args, timeout=300):
    try:
        return subprocess.run(["docker", "run", "--rm", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 125, "", "docker: %s" % type(e).__name__)


def refuse(why, r):
    tail = " / ".join((r.stdout + r.stderr).strip().splitlines()[-3:])
    print("gitleaks NOT RUN: %s: %s" % (why, tail[:300]))
    return 2


def main(argv):
    if len(argv) != 1 or not os.path.isdir(os.path.join(argv[0], ".git")):
        print("usage: check_gitleaks.py <git repository>")
        return 2
    root = os.path.abspath(argv[0])
    r = docker(image(), "version")          # pulls when missing
    if r.returncode != 0:
        return refuse("image %s" % image(), r)
    if r.stdout.strip().lstrip("v") != VERSION.lstrip("v"):
        return refuse("the image is not %s" % VERSION, r)
    print("gitleaks pinned: %s" % image(), flush=True)
    rc = 0
    for mode in ("git", "dir"):
        r = docker("--network", "none", "-v", root + ":/repo:ro", image(), mode, "/repo", "--redact", "--no-banner")
        print((r.stdout + r.stderr).strip(), flush=True)
        if r.returncode == 1:
            rc = 1
        elif r.returncode != 0:
            return refuse("%s scan exit %s" % (mode, r.returncode), r)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
