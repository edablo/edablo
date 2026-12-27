#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2657: the digest and the signature of the image, in site/install.sh and selfhosted/verify.sh.

Against a fake `docker` and a fake `cosign` that write down every call. The rule under test: a
wrong digest or signature stops the installation BEFORE anything out of the image runs, and no
installation folder is left. The real registry, Docker and cosign: e2e_install_verify.sh.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
INSTALL = os.path.join(ROOT, "site", "install.sh")
SH = os.path.join(ROOT, "selfhosted")
OURS = "ghcr.io/edablo/edablo"
D1, D2 = "sha256:" + "a1" * 32, "sha256:" + "b2" * 32
fails = []


def check(name, cond, detail=""):
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else f"\n      {detail}"))
    if not cond:
        fails.append(name)


box = tempfile.mkdtemp(prefix="t2657-")
files_tar = os.path.join(box, "selfhosted.tar")
subprocess.run(["tar", "-cf", files_tar, "-C", SH, "."], check=True)

# DIGESTS: what the registry gave this image; empty = built here. COSIGN_RC: cosign's answer.
DOCKER = r'''#!/bin/sh
echo "docker $*" >> "$LOG"
case "$*" in
  "compose version --short") echo 2.30.1 ;;
  "info --format"*) echo / ;;
  pull*) [ -z "${PULL_FAILS:-}" ] || { echo "manifest unknown" >&2; exit 1; } ;;
  "image inspect --format {{range"*) for d in $DIGESTS; do echo "$d"; done ;;
  "image inspect --format {{index"*) echo "${LABEL:-}" ;;
  "image inspect"*) [ -z "${PULL_FAILS:-}" ] && { case "$*" in *-cad*) [ -n "${CAD:-}" ] ;; esac; } ;;
  *"--entrypoint tar"*) cat "$FILES_TAR" ;;
  "run --rm ghcr.io/sigstore/cosign/cosign:"*) [ "${COSIGN_RC:-0}" = 0 ] || echo "Error: no matching attestations" >&2; exit "${COSIGN_RC:-0}" ;;
esac
'''
COSIGN = r'''#!/bin/sh
echo "cosign $*" >> "$LOG"
[ "$1" != version ] || { echo "GitVersion:    v${COSIGN_VER:-3.1.7}"; exit 0; }
[ "${COSIGN_RC:-0}" = 0 ] || echo "Error: no matching attestations" >&2
exit "${COSIGN_RC:-0}"
'''


def bin_dir(name, **programs):
    d = os.path.join(box, name)
    os.makedirs(d)
    for n, body in programs.items():
        with open(os.path.join(d, n), "w") as f:
            f.write(body)
        os.chmod(os.path.join(d, n), 0o755)
    return d


# This machine's own cosign, if it has one, must not answer here.
SYSTEM = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep)
                         if not os.path.exists(os.path.join(p, "cosign")))
PLAIN = bin_dir("plain", docker=DOCKER) + os.pathsep + SYSTEM
WITH = bin_dir("with", docker=DOCKER, cosign=COSIGN) + os.pathsep + SYSTEM
count = 0


def call(argv, path, cwd=None, **extra):
    log = os.path.join(box, "calls.log")
    open(log, "w").close()
    env = {"PATH": path, "HOME": box, "LOG": log, "FILES_TAR": files_tar, "DIGESTS": f"{OURS}@{D1}", **extra}
    p = subprocess.run(["setsid", *argv], env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=60)
    with open(log) as f:
        return p, p.stdout + p.stderr, f.read().splitlines()


def install(path, **extra):
    global count
    count += 1
    d = os.path.join(box, f"i{count}")
    p, out, calls = call(["sh", INSTALL], path, EDABLO_DIR=d, EDABLO_ADMIN_EMAIL="o@example.com",
                         EDABLO_INSTALL_PACKAGES="0", EDABLO_SKIP_CHECKS="1", EDABLO_NO_START="1",
                         EDABLO_PORT="48123", EDABLO_SWAP="0", **extra)
    version = None
    if os.path.exists(os.path.join(d, ".env")):
        with open(os.path.join(d, ".env")) as f:
            version = re.search(r"^EDABLO_VERSION=(.*)$", f.read(), re.M).group(1)
    return p.returncode, out, calls, version, d


def ran(calls):
    """Calls that run something out of the panel's image."""
    return [c for c in calls if c.startswith("docker run") and "sigstore/cosign" not in c]


def stopped(name, r, words):
    rc, out, calls, _, d = r
    check(name + ": stops and says why", rc == 1 and words in out, out[-700:])
    check(name + ": nothing out of the image ran, no folder is left", not ran(calls) and not os.path.exists(d), calls)


def asked(calls):
    return next((c for c in calls if "verify-attestation" in c), "")


# ── the installer ────────────────────────────────────────────────────────────
rc, out, calls, version, _ = install(PLAIN)
check("no cosign: installs, and says in one line that the signature was not checked",
      rc == 0 and out.count("ignature not checked: no cosign") == 1, out[-900:])
check("the digest is printed", f"Digest    {D1}" in out, out[-900:])
check("the files are taken from the image by that digest", f"{OURS}@{D1}" in "".join(ran(calls)), ran(calls))
check("a channel stays a channel in .env", version == "stable", version)

rc, out, calls, _, _ = install(WITH)
check("a valid signature: installs and says so", rc == 0 and "Signature valid" in out, out[-900:])
check("cosign is asked about the digest, before anything out of the image runs",
      asked(calls).endswith(f"{OURS}@{D1}") and calls.index(asked(calls)) < calls.index(ran(calls)[0]), calls)
check("... and about our release workflow", "github\\.com/edablo/edablo/\\.github/workflows/release-image\\.yml@refs/tags/v " in asked(calls), asked(calls))
rc, out, calls, _, _ = install(WITH, EDABLO_VERSION="1.2.0")
check("a version number: signed from the tag of exactly that version", "refs/tags/v1\\.2\\.0$ " in asked(calls), asked(calls))

stopped("a wrong signature", install(WITH, COSIGN_RC="1"), "could not be confirmed")
stopped("a wrong signature, checked with cosign's image", install(PLAIN, EDABLO_VERIFY="1", COSIGN_RC="1"), "could not be confirmed")
stopped("our image, cosign here, but not from the registry", install(WITH, DIGESTS=""), "not downloaded from the registry")
stopped("a digest the registry does not have", install(PLAIN, EDABLO_VERSION=D2, PULL_FAILS="1"), "Could not download")
stopped("EDABLO_VERIFY=1 with another image", install(PLAIN, EDABLO_VERIFY="1", EDABLO_IMAGE="edablo"), "only " + OURS)
for bad in ("sha256:abc", "1.2.0@sha256:" + "g" * 64, "1.2.0@" + "a" * 64, "sha256:" + "A" * 64, D1 + "0", "1.2.0@"):
    r = install(PLAIN, EDABLO_VERSION=bad)
    stopped(f"not a digest: {bad[:24]}", r, "a digest is sha256:")
    check("... before anything is downloaded", not any(c.startswith("docker pull") for c in r[2]), r[2])
stopped("EDABLO_VERIFY=yes", install(PLAIN, EDABLO_VERIFY="yes"), "must be 1 or 0")

rc, out, calls, _, _ = install(PLAIN, EDABLO_VERIFY="1")
check("EDABLO_VERIFY=1 without cosign: cosign's own image, by its digest",
      rc == 0 and "Signature valid" in out and re.search(r"cosign:v[\d.]+@sha256:[0-9a-f]{64} verify-attestation", asked(calls)), calls)
rc, out, calls, _, _ = install(WITH, EDABLO_VERIFY="0", COSIGN_RC="1")
check("EDABLO_VERIFY=0: not asked, and said so", rc == 0 and not asked(calls) and "not checked (EDABLO_VERIFY=0)" in out, out[-600:])
rc, out, calls, _, _ = install(WITH, COSIGN_VER="2.6.1", COSIGN_RC="1")
check("a cosign too old for this signature is not asked, and it is said", rc == 0 and not asked(calls) and "no cosign 3" in out, out[-600:])
rc, out, calls, version, _ = install(WITH, EDABLO_IMAGE="edablo", EDABLO_VERSION="local", DIGESTS="")
check("an own build installs as before", rc == 0 and version == "local" and "Digest    none" in out and not asked(calls), out[-600:])

for given, label, want in ((D1, "1.2.0", f"1.2.0@{D1}"), (f"1.2.0@{D1}", "", f"1.2.0@{D1}"), (D1, "", f"pinned@{D1}"),
                           (D1, "$(touch x) y", f"pinned@{D1}")):
    rc, out, calls, version, _ = install(PLAIN, EDABLO_VERSION=given, LABEL=label)
    check(f"pinned ({given[:14]}..., label {label or '-'}): pulled by digest, tag@digest in .env",
          rc == 0 and f"docker pull {OURS}@{D1}" in calls and version == want, (version, out[-600:]))

# ── verify.sh, before an update is started ───────────────────────────────────
v = os.path.join(box, "folder")
shutil.copytree(SH, v)


def verify(path, version="stable", image=OURS, more="", **extra):
    with open(os.path.join(v, ".env"), "w") as f:
        f.write(f"EDABLO_IMAGE={image}\nEDABLO_VERSION={version}\n{more}")
    return call([os.path.join(v, "verify.sh")], path, cwd=box, **extra)


p, out, calls = verify(WITH)
check("verify.sh: a valid signature, exit 0", p.returncode == 0 and "Signature valid" in out and D1 in out, out)
p, out, calls = verify(PLAIN)
check("verify.sh without cosign uses cosign's image", p.returncode == 0 and "sigstore/cosign" in asked(calls), calls)
for what, path, kw in (("a wrong signature", WITH, {"COSIGN_RC": "1"}), ("... through cosign's image", PLAIN, {"COSIGN_RC": "1"}),
                       ("an image built here", WITH, {"DIGESTS": ""}), ("another image", WITH, {"image": "edablo"}),
                       ("an image that was not pulled", WITH, {"PULL_FAILS": "1"})):
    p, out, calls = verify(path, **kw)
    check(f"verify.sh: {what}: exit 1, nothing out of the image ran", p.returncode == 1 and "ERROR" in out and not ran(calls), out)
p, out, calls = verify(WITH, f"1.2.0@{D2}", DIGESTS=f"{OURS}@{D1} {OURS}@{D2}")
check("verify.sh asks about the pinned digest", asked(calls).endswith(D2) and "v1\\.2\\.0$" in asked(calls), calls)
p, out, calls = verify(WITH, CAD="1")
check("verify.sh checks the converter's image too when it is here", p.returncode == 0 and out.count("Signature valid") == 2, out)


def constants(path):
    with open(path) as f:
        return re.findall(r"^(?:SIGNED_IMAGE|SIGNED_BY|COSIGN_IMAGE)=.*$", f.read(), re.M)


check("install.sh and verify.sh look for the same signer with the same cosign",
      constants(INSTALL) == constants(os.path.join(SH, "verify.sh")) and len(constants(INSTALL)) == 3)
with open(os.path.join(SH, ".env.example")) as f:
    check("... and it is the image of .env.example", f"\nEDABLO_IMAGE={OURS}\n" in f.read() and f"SIGNED_IMAGE={OURS}" in constants(INSTALL))
with open(os.path.join(ROOT, ".github", "workflows", "release-image.yml")) as f:
    flow = f.read()
check("the workflow signs both images before the channel moves",
      flow.count("uses: actions/attest@") == 2 == flow.count("push-to-registry: true")
      and flow.index("name: Publish the version") < flow.index("uses: actions/attest@")
      < flow.rindex("uses: actions/attest@") < flow.index("name: Publish the channel"))

shutil.rmtree(box, ignore_errors=True)
print(f"\n{len(fails)} failed" if fails else "\nall passed")
sys.exit(1 if fails else 0)
