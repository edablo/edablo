#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every Python lock carries checksums and matches what it was made from (T2496).

pip checks a downloaded file only against a checksum it was given; without one, a
package replaced on the index installs unnoticed. This refuses:
  * a pin without a version or without a valid sha256, in any of the three locks;
  * a lock that lacks a package its requirements.txt names, or holds a version outside
    the range that file allows (somebody edited one and forgot the other);
  * an MCP lock that disagrees with requirements.lock on a shared package (both go
    into one image);
  * a `pip install` from these files, in the Dockerfile (with --workflows also in
    .github/workflows), that does not say --require-hashes, or that installs the ranges instead of the lock.

No network. Whether the checksums are the RIGHT ones, pip proves at every install.

Exit: 0 = fine, 1 = problems (listed).
"""
import argparse
import glob
import os
import re
import sys

try:
    from packaging.requirements import Requirement
except ImportError:                       # not installed on a CI runner; pip brings its own copy
    from pip._vendor.packaging.requirements import Requirement

LOCK_NAME = 'requirements.lock'
MCP_LOCK = 'mcp/requirements.lock'
PYICU_LOCK = 'selfhosted/requirements-pyicu.lock'
# PyICU has no wheels on PyPI, so the image builds it. pip fetches build tools WITHOUT
# checking hashes, hence its build tool is pinned here too and the image builds with
# --no-build-isolation. gen_requirements_lock.py writes PYICU_LOCK from these versions.
PYICU_PINS = {'pyicu': '2.14', 'setuptools': '84.2.1'}
SOURCES = {LOCK_NAME: 'requirements.txt', MCP_LOCK: 'mcp/requirements.txt'}
SHA256 = re.compile(r'[0-9a-f]{64}')
REGENERATE = 'python3 backend/scripts/gen_requirements_lock.py --rehash'


def norm(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def logical_lines(text):
    """Lines as pip reads them: a trailing backslash joins the next one."""
    return re.sub(r'\\\n', ' ', text).splitlines()


def read_pins(text):
    """{normalised name: (version, [sha256, ...])} of a lock, with or without hashes."""
    out = {}
    for line in logical_lines(text):
        line = line.split('#')[0].strip()
        if '==' not in line:
            continue
        spec, *opts = line.split()
        n, v = spec.split('==', 1)
        out[norm(n)] = (v, [o.split(':', 1)[1] for o in opts if o.startswith('--hash=sha256:')])
    return out


def lock_problems(name, text):
    out, seen = [], set()
    for line in logical_lines(text):
        line = line.split('#')[0].strip()
        if not line:
            continue
        spec, *opts = line.split()
        if not re.fullmatch(r'[A-Za-z0-9._-]+==[0-9][^\s,;]*', spec):
            out.append('%s: not a pinned version: %s' % (name, spec))
            continue
        pkg = norm(spec.split('==')[0])
        if pkg in seen:
            out.append('%s: %s is listed twice' % (name, pkg))
        seen.add(pkg)
        bad = [o for o in opts if not (o.startswith('--hash=sha256:') and SHA256.fullmatch(o[14:]))]
        if bad:
            out.append('%s: %s: not a sha256 checksum: %s' % (name, spec, bad[0]))
        elif not opts:
            out.append('%s: %s has no checksum' % (name, spec))
    if not seen:
        out.append('%s: no packages in it' % name)
    return out


def source_problems(lock, source, text, pins):
    out = []
    for line in text.splitlines():
        line = line.split('#')[0].strip()
        if not line:
            continue
        req = Requirement(line)
        have = pins.get(norm(req.name))
        if have is None:
            out.append('%s names %s, %s does not have it' % (source, req.name, lock))
        elif not req.specifier.contains(have[0], prereleases=True):
            out.append('%s allows %s%s, %s has %s' % (source, req.name, req.specifier, lock, have[0]))
    return out


def install_problems(name, text):
    out = []
    for line in logical_lines(text):
        if line.lstrip().startswith('#'):
            continue
        for cmd in re.split(r'&&|\|\||;', line):
            if not re.search(r'\bpip3?\s+install\b', cmd):
                continue
            if re.search(r'(?:mcp[/-])?requirements\.txt', cmd):
                out.append('%s installs version ranges, not the lock: %s' % (name, cmd.strip()[:120]))
            elif '.lock' in cmd and '--require-hashes' not in cmd:
                out.append('%s installs without --require-hashes: %s' % (name, cmd.strip()[:120]))
    return out


def problems(root, workflows=False):
    def read(p):
        with open(os.path.join(root, p), encoding='utf-8') as fh:
            return fh.read()

    out, pins = [], {}
    for lock in (LOCK_NAME, MCP_LOCK, PYICU_LOCK):
        try:
            text = read(lock)
        except OSError as exc:
            out.append('cannot read %s (%s)' % (lock, exc.strerror))
            continue
        out += lock_problems(lock, text)
        pins[lock] = read_pins(text)
    for lock, source in SOURCES.items():
        if lock in pins:
            out += source_problems(lock, source, read(source), pins[lock])
    main, mcp = pins.get(LOCK_NAME, {}), pins.get(MCP_LOCK, {})
    out += ['%s and %s disagree on %s' % (LOCK_NAME, MCP_LOCK, n)
            for n in sorted(set(main) & set(mcp)) if main[n] != mcp[n]]
    if PYICU_LOCK in pins and {n: v for n, (v, _) in pins[PYICU_LOCK].items()} != PYICU_PINS:
        out.append('%s does not hold PYICU_PINS of check_lock_hashes.py' % PYICU_LOCK)
    installs = ['Dockerfile']
    if workflows:
        installs += sorted(os.path.relpath(p, root)
                           for p in glob.glob(os.path.join(root, '.github/workflows/*.yml')))
    for name in installs:
        if os.path.exists(os.path.join(root, name)):
            out += install_problems(name, read(name))
    return out, sum(len(p) for p in pins.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
    ap.add_argument('--workflows', action='store_true', help='also read .github/workflows')
    args = ap.parse_args()
    found, count = problems(os.path.abspath(args.root), args.workflows)
    if found:
        print('check_lock_hashes: %d problem(s)' % len(found))
        for p in found:
            print('  ' + p)
        print('  Write the locks again: ' + REGENERATE)
        return 1
    print('check_lock_hashes: OK (%d pins, each with sha256)' % count)
    return 0


if __name__ == '__main__':
    sys.exit(main())
