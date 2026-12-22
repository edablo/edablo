#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/check_req_drift.py — T1218
# ----------------------------------------------------------------------------
# Reports when requirements.txt and the machine have drifted apart.
#
# T1217 put an upper bound on every line, which closed ONE direction: CI can no
# longer resolve something NEWER than the server. Nothing keeps the ceiling in step
# with the machine, though, and most of these packages were installed there by
# hand ("Predates this file on the server (manual pip)"). So the moment someone
# upgrades a package on the host, the ceiling stays put and CI starts validating
# a stack OLDER than production -- silently, because every run stays green.
#
# That silence is the whole point of this script. The T1217 failure mode was
# loud (a red run on someone else's commit); this one has no symptom at all
# until a fresh machine gets rebuilt from infra/README.md in the operations repository and installs a stack
# nobody has ever run.
#
# REPORTS, NEVER BLOCKS. Exit is 0 even when drift is found (a non-empty report
# goes to stdout; --strict flips that for anyone who wants a hard check). Drift
# is not an error -- it is a fact about two systems -- and a gate that stops an
# unrelated commit teaches people to route around it. Same shape as
# `edablo-infra-diff`, which does exactly this for host config.
#
# Deliberately SILENT when the file merely allows MORE than the machine has
# (e.g. `>=2.9.12,<3` with 2.9.12 installed leaves room for 2.9.13). That is the
# normal state right after a floor is raised, and warning about it would train
# everyone to ignore the line -- an ignored line is worse than no line, because
# it occupies the space where a real warning would go.
#
# T1313 -- the SECOND direction. Everything above compares declared -> machine
# ("does what we pinned match what runs here"). It cannot see a package that is
# imported but declared nowhere, because such a package never enters the loop:
# Pillow ran the whole raster-thumbnail path for months as reportlab's
# transitive, invisible to a green gate, one clean rebuild away from breaking.
# So scan_imports() walks backend/ with the AST (not grep -- KL-641), keeps the
# third-party top-level names (stdlib, backend modules and the repo-root
# auth/config excluded), maps each to its distribution(s) and asks whether ANY
# of them -- or the import name itself, for metadata that maps to nothing, as
# cryptography does here -- has a line in requirements.txt. What it cannot
# be pip-declared lives in req_unpinned_baseline.txt with its reason (PyICU).
#
# T1343 -- --imports-only, and why the two halves had to be separable. The
# T1313 half above is a property of the REPOSITORY (does every third-party
# import have a requirements.txt line?) and is reproducible on any machine with
# the packages installed. Everything before it is a property of THIS HOST (does
# what the file allows match what is installed here?), and asking a GitHub
# runner that question yields an answer about the runner: its "installed" is
# requirements.lock, so the report would describe a machine nobody serves from.
# So CI runs --imports-only and edablo-info keeps running the whole thing on the
# box that serves. Splitting the flag rather than the script keeps ONE
# definition of "declared" for both callers.
#
# Run:  python3 backend/scripts/check_req_drift.py [--root DIR] [-q] [--strict]
#                                                  [--imports-only]
import argparse
import ast
import os
import re
import sys

try:
    import importlib.metadata as md
except ImportError:                                        # pragma: no cover
    md = None

# name[extras]>=X,<Y  -- extras are dropped for the lookup, kept for the report.
LINE_RE = re.compile(
    r'^(?P<name>[A-Za-z0-9._-]+)\s*(?P<extras>\[[^\]]*\])?\s*(?P<specs>.+)$')
SPEC_RE = re.compile(r'(?P<op><=|>=|==|!=|~=|<|>)\s*(?P<ver>[0-9][0-9A-Za-z.*+!-]*)')


def _key(v):
    """Comparable tuple for a PEP 440-ish version. Trailing text sorts low, so
    1.4.4rc1 < 1.4.4 -- good enough for bounds; we are not resolving, only
    comparing what pip already picked against what the file allows."""
    parts = []
    for chunk in str(v).split('.'):
        m = re.match(r'^(\d+)(.*)$', chunk)
        if not m:
            parts.append((-1, chunk))
        else:
            parts.append((int(m.group(1)), m.group(2) or '~'))   # '~' > '' so 1.4 > 1.4rc1
    return parts


def _cmp(a, b):
    ka, kb = _key(a), _key(b)
    n = max(len(ka), len(kb))
    ka += [(0, '~')] * (n - len(ka))
    kb += [(0, '~')] * (n - len(kb))
    return (ka > kb) - (ka < kb)


def parse_requirements(path):
    """[(name, extras, [(op, version), ...], lineno)] for uncommented lines."""
    out = []
    with open(path, encoding='utf-8') as fh:
        for i, raw in enumerate(fh, 1):
            line = raw.split('#', 1)[0].strip()
            if not line:
                continue                       # blank, or comment-only (PyICU)
            m = LINE_RE.match(line)
            if not m:
                continue
            specs = SPEC_RE.findall(m.group('specs'))
            out.append((m.group('name'), m.group('extras') or '',
                        [(o, v) for o, v in specs], i))
    return out


def installed(name):
    if md is None:
        return None
    # "Not installed" is a RESULT here, not a failure: the caller turns None
    # into a 'missing' finding and prints it. Logging would duplicate the report,
    # once per absent package.
    try:
        return md.version(name)
    # silent-ok: absence IS the answer -- reported by the caller, not swallowed
    except Exception:
        return None


def scan(root):
    """[(kind, name, installed, spec_text, lineno)] -- kind in
    {'above-ceiling', 'below-floor', 'missing'}."""
    path = os.path.join(root, 'requirements.txt')
    findings = []
    for name, extras, specs, lineno in parse_requirements(path):
        have = installed(name)
        spec_text = ','.join(f'{o}{v}' for o, v in specs)
        if have is None:
            findings.append(('missing', name + extras, '-', spec_text, lineno))
            continue
        for op, ver in specs:
            if op == '<' and _cmp(have, ver) >= 0:
                findings.append(('above-ceiling', name + extras, have, spec_text, lineno))
            elif op == '<=' and _cmp(have, ver) > 0:
                findings.append(('above-ceiling', name + extras, have, spec_text, lineno))
            elif op == '>=' and _cmp(have, ver) < 0:
                findings.append(('below-floor', name + extras, have, spec_text, lineno))
            elif op == '>' and _cmp(have, ver) <= 0:
                findings.append(('below-floor', name + extras, have, spec_text, lineno))
    return findings


WHY = {
    'above-ceiling': 'machine is NEWER than the file allows -- CI installs an older stack than production',
    'below-floor':   'machine is OLDER than the file demands -- a fresh install would not match this host',
    'missing':       'declared but NOT installed here',
    'unpinned':      'IMPORTED but declared nowhere -- present here only as a transitive; a fresh install may not have it',
}


def _norm(name):
    return re.sub(r'[-_.]+', '-', str(name).strip().lower())


def _baseline(root):
    """{import name} accepted without a requirements line (with a reason)."""
    path = os.path.join(root, 'backend', 'scripts', 'req_unpinned_baseline.txt')
    out = set()
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            for raw in fh:
                line = raw.split('#', 1)[0].strip()
                if line:
                    out.add(line)
    return out


def scan_imports(root):
    """[(kind='unpinned', import_name, dists, 'file:line', 0)] for third-party
    modules backend/ imports that no requirements.txt line declares. Also returns
    the number of distinct third-party names seen, so the summary can say how
    many were checked."""
    be = os.path.join(root, 'backend')
    stdlib = set(getattr(sys, 'stdlib_module_names', ()))
    local = set()
    for entry in os.listdir(be):
        if entry.endswith('.py'):
            local.add(entry[:-3])
        elif os.path.isdir(os.path.join(be, entry)):
            local.add(entry)
    for entry in os.listdir(root):                    # auth.py / config.py live at the repo root
        if entry.endswith('.py'):
            local.add(entry[:-3])
    seen = {}                                          # top-level name -> first "file:line"
    for dp, _dirs, files in os.walk(be):
        if os.path.basename(dp) == 'scripts' or '__pycache__' in dp:
            continue
        for f in sorted(files):
            if not f.endswith('.py'):
                continue
            path = os.path.join(dp, f)
            try:
                with open(path, encoding='utf-8') as fh:
                    tree = ast.parse(fh.read())
            except (SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names = [node.module]
                else:
                    continue
                for nm in names:
                    top = nm.split('.')[0]
                    if top in stdlib or top in local or top == 'backend':
                        continue
                    seen.setdefault(top, '%s:%d' % (os.path.relpath(path, root), node.lineno))
    declared = {_norm(n) for n, _e, _s, _l in parse_requirements(os.path.join(root, 'requirements.txt'))}
    accepted = _baseline(root)
    try:
        dist_map = md.packages_distributions() if md else {}
    # silent-ok: an old importlib has no packages_distributions; the name-only match below still runs
    except Exception:
        dist_map = {}
    findings = []
    for top, where in sorted(seen.items()):
        dists = [d for d in dist_map.get(top, [])]
        candidates = {_norm(top)} | {_norm(d) for d in dists}
        if candidates & declared or top in accepted:
            continue
        findings.append(('unpinned', top, ', '.join(dists) or '?', where, 0))
    return findings, len(seen)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.join(os.path.dirname(__file__), '..', '..'))
    ap.add_argument('-q', '--quiet', action='store_true',
                    help='one line only, for edablo-info')
    ap.add_argument('--strict', action='store_true',
                    help='exit 1 on drift (default is 0 -- this reports, it does not block)')
    ap.add_argument('--imports-only', action='store_true',
                    help='only the machine-INDEPENDENT half: imported packages with no '
                         'requirements.txt line (T1313). Skips the installed-vs-declared '
                         'comparison, which describes whichever host runs it.')
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    if md is None:
        print('DEPS: (importlib.metadata unavailable)')
        return 0
    if not os.path.exists(os.path.join(root, 'requirements.txt')):
        print('DEPS: (requirements.txt not found)')
        return 0

    f = [] if args.imports_only else scan(root)
    total = len(parse_requirements(os.path.join(root, 'requirements.txt')))
    unp, imported = scan_imports(root)                 # T1313: the other direction
    if args.imports_only and not unp:
        print('DEPS: OK (%d imported package(s) all declared in requirements.txt)' % imported)
        return 0
    if not f and not unp:
        print('DEPS: OK (%d pinned package(s) match this machine; %d imported package(s) all declared)'
              % (total, imported))
        return 0

    if f:
        print('DEPS DRIFT: %d of %d package(s) do not match this machine' % (len(f), total))
    if unp:
        print('DEPS UNDECLARED: %d of %d imported package(s) have no requirements.txt line' % (len(unp), imported))
    if not args.quiet:
        for kind, name, have, spec, lineno in f:
            print('  requirements.txt:%-3d %-22s installed %-10s file says %-18s  <- %s'
                  % (lineno, name, have, spec, WHY[kind]))
        for kind, name, dists, where, _l in unp:
            print('  %-24s import %-14s dist %-16s  <- %s' % (where, name, dists, WHY[kind]))
        print()
        if f:
            print('  Drift is not an error and not blocking: this reports, it does not stop a commit.')
            print('  Fix by editing requirements.txt to match what this host runs (that is')
            print('  the direction that matters -- the file should follow the machine, since')
            print('  the machine is what serves), then re-run this script.')
        if unp:
            print('  An undeclared import IS an error (exit 1): give it a requirements.txt line')
            print('  (floor = the version installed here, cap per the header rule), regenerate')
            print('  requirements.lock, or -- only if it truly cannot be pip-installed -- add the')
            print('  import name with its reason to backend/scripts/req_unpinned_baseline.txt.')
    # An undeclared import is not "drift between two systems" -- it is a defect
    # in the file, and it breaks the next clean install. It fails even without
    # --strict; version drift keeps the report-only contract above.
    return 1 if (args.strict or unp) else 0


if __name__ == '__main__':
    sys.exit(main())
