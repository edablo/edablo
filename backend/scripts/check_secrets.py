#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scan TRACKED files for credentials that must never be committed (T1225).

Scope is deliberately narrow. A broad entropy scanner in a repo this size
produces a wall of false positives, and a gate people learn to ignore is worse
than no gate -- it occupies the place where a real warning would go. So this
matches only shapes that are credentials or nothing: PEM private key blocks,
provider key formats, and assignments to obviously-secret names whose value is
not a placeholder.

Known-public values are allowlisted BY VALUE, not by pattern, so the allowlist
cannot quietly widen: the GlitchTip DSN is a send-only ingest key shipped in
the bundle on purpose (frontend/src/observability/sentry.js says so), and the
the operations repository infra/ mirror (edablo until T1876) carries «SECRET:name» placeholders precisely so the real values
stay out.

Only git-TRACKED files are scanned: .env is gitignored and must stay that way,
and scanning the working tree would flag it every run and train everyone to
ignore the output.

Run:  python3 backend/scripts/check_secrets.py [--root DIR]
Exit: 0 clean, 1 findings.
"""
import argparse
import os
import gate_root   # T1561: say WHICH tree was scanned
import re
import subprocess
import sys

PATTERNS = [
    ('private key block', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----')),
    ('AWS access key id', re.compile(r'\b(?:AKIA|ASIA)[0-9A-Z]{16}\b')),
    ('GitHub token', re.compile(r'\bgh[pousr]_[A-Za-z0-9]{36,}\b')),
    ('Slack token', re.compile(r'\bxox[abprs]-[A-Za-z0-9-]{10,}\b')),
    ('generic assignment', re.compile(
        r'(?i)\b(?:password|passwd|secret|api_?key|auth_?token|access_?token)\b'
        r'\s*[=:]\s*["\']([^"\'\s]{8,})["\']')),
]

# Values that are public ON PURPOSE. By value, never by pattern.
ALLOW_VALUES = {
    '47731b937d9c44a8ba9a554d96663d36',   # GlitchTip send-only ingest key (public by design)
    'NORTHFIELD2EXAMPLE3KEY4567',         # T2369: invented 2FA key on a manual picture, opens nothing
}
# Assignment right-hand sides that are obviously not credentials.
PLACEHOLDER = re.compile(
    r'(?i)^(?:\{\{.*|\$\{.*|«SECRET:.*|<.*>|x{3,}|\*{3,}|changeme|placeholder|'
    r'example|your[-_].*|none|null|true|false|test|dummy|redacted|\.\.\.)$')
# A CSS value or a bare identifier assigned to a secret-ish KEY is a field
# label, not a credential -- `Password: 'password'` and
# `Password: 'rgba(120,113,108,0.32)'` are both Baserow field-type maps, and
# both matched before this filter existed. Flagging them teaches people that
# this gate cries wolf, which is the only way it can actually fail.
NOT_A_CREDENTIAL = re.compile(
    r'(?i)^(?:'
    r'rgba?\(.*|#[0-9a-f]{3,8}|[0-9.]+(?:px|em|rem|%)|'   # CSS
    r'[a-z][a-z_-]*|'                                      # bare word identifier (NO digits:
    #                                                       a lowercase hex key like
    #                                                       "a3f8c19d4b7e2f60a1c5" must NOT
    #                                                       be swallowed here -- that is the
    #                                                       commonest shape a real API key has
    r'[A-Za-z ]+'                                          # words only
    r')$')


def credential_shaped(val):
    """True when a value looks like a real token rather than a label.

    Deliberately conservative: a committed credential is nearly always long
    and mixes letters with digits (keys, hashes, base64). Requiring that keeps
    the gate quiet enough to be read.
    """
    if NOT_A_CREDENTIAL.match(val):
        return False
    return (len(val) >= 12
            and any(c.isdigit() for c in val)
            and any(c.isalpha() for c in val))

SKIP_DIRS = {'.git', 'node_modules', 'dist', '.worktrees'}
SKIP_EXT = {'.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico', '.pdf', '.woff',
            '.woff2', '.ttf', '.zip', '.lock'}


def tracked_files(root):
    out = subprocess.run(['git', 'ls-files', '-z'], cwd=root,
                         capture_output=True, text=True)
    for rel in out.stdout.split('\0'):
        if not rel:
            continue
        if any(part in SKIP_DIRS for part in rel.split('/')):
            continue
        if os.path.splitext(rel)[1].lower() in SKIP_EXT:
            continue
        yield rel


def scan_line(line):
    for label, rx in PATTERNS:
        m = rx.search(line)
        if not m:
            continue
        val = m.group(1) if m.groups() else ''
        if val:
            if val in ALLOW_VALUES or PLACEHOLDER.match(val):
                continue
            if not credential_shaped(val):
                continue
            # A value that is itself a variable reference is not a secret.
            if val.startswith('$') or val.startswith('%'):
                continue
        elif any(a in line for a in ALLOW_VALUES):
            continue
        return label, val
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', '..'))
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    findings, scanned = [], 0
    for rel in tracked_files(root):
        path = os.path.join(root, rel)
        try:
            with open(path, encoding='utf-8', errors='replace') as fh:
                lines = fh.readlines()
        except OSError:
            continue
        scanned += 1
        for i, line in enumerate(lines, 1):
            if len(line) > 4000:          # minified bundle line: not hand-written
                continue
            hit = scan_line(line)
            if hit:
                findings.append((rel, i, hit[0], hit[1]))

    # T1669: zero tracked files read means the scan never happened -- an unreadable root,
    # a path that is not a checkout, a tree whose git call failed. "OK ... no credentials
    # found" would then be a green verdict about a tree nobody searched, and of the gates
    # in this family this is the one where a false green costs most: a secret in a tracked
    # file is compromised the moment it is pushed.
    if scanned == 0:
        return gate_root.nothing_to_check(
            'check_secrets', root, 'no tracked file read',
            'Not a checkout, or git could not list it. "No credentials found" about',
            'an unsearched tree is the one answer this gate must never give.')
    if not findings:
        print('check_secrets: OK (%d tracked file(s), no credentials found)' % scanned
              + gate_root.tag(root))
        return 0

    print('check_secrets: %d possible credential(s) in tracked files\n' % len(findings))
    for rel, ln, label, val in findings:
        shown = (val[:6] + '...') if val else ''
        print('  %s:%d  %s %s' % (rel, ln, label, shown))
    print('\n  A secret in a tracked file is compromised the moment it is pushed:')
    print('  rotate it FIRST, then remove it. If the value is public by design,')
    print('  add it to ALLOW_VALUES by value with a comment saying why.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
