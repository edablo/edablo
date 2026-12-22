#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Query OSV.dev for the versions this project actually installs (T1225).

Points at requirements.lock (PyPI closure, T1225), mcp/requirements.lock (the MCP
server of the self-hosted image, T2501) and frontend/package-lock.json (npm), because those name REAL versions. Pointing a scanner at requirements.txt
instead is what produced the first external audit's five wrong findings: ranges
resolve to whatever the scanner feels like, and it reported h11==0.9.0 as
critical against a machine that had run the fixed 0.16.0 for months.

Deliberately NOT a third-party action: this talks to the public OSV batch API
over plain HTTPS, so there is no marketplace action with write access to the
repo, nothing to pin by SHA, and nothing new to trust. The tradeoff is that it
knows only what OSV knows -- it is not a replacement for osv-scanner's richer
lockfile parsing.

Exit: 0 clean or advisories only in the ignore list, 1 when something is
reported. Network failure exits 2 (UNKNOWN, not "clean") so a flaky run can
never be mistaken for a green one.

Run:  python3 backend/scripts/check_osv.py [--root DIR] [--quiet]
"""
import argparse
import datetime
import importlib.metadata as md
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = 'https://api.osv.dev/v1/querybatch'
VULN = 'https://api.osv.dev/v1/vulns/'
BASELINE_NAME = 'osv_baseline.txt'
# The second one is installed into the image only, so nothing else shows its holes (T2501).
PYPI_LOCKS = ('requirements.lock', 'mcp/requirements.lock')
# The baseline is DEBT, NOT PERMISSION -- the same contract as
# color_tokens_baseline.txt and the rest. It exists because this gate arrives
# on a tree that already has advisories, and a gate that is red on day one is
# one people learn to scroll past. A NEW advisory is red immediately; the
# listed ones are somebody's ticket. The list may SHRINK (--regen locks the
# progress in) and must never be widened by hand to push a commit through.


def norm(name):
    """PyPI names compare case-insensitively with -/_/. treated alike."""
    return re.sub(r'[-_.]+', '-', name).lower()


def distro_managed():
    """Names installed from the DISTRO rather than pip, normalised.

    This matters more than it looks. Ubuntu backports security fixes WITHOUT
    changing the upstream version number -- `python3-urllib3 2.3.0-2ubuntu0.5`
    carries the CVE-2025-66471 patches while still calling itself 2.3.0, and
    `python3-requests 2.32.3+dfsg-4ubuntu1.1` carries CVE-2024-47081. OSV
    matches on the upstream version, so it reports those as vulnerable and it
    is not wrong to do so -- it simply cannot see the patch.

    Acting on such a hit by `pip install --user` would SHADOW the distro
    package and quietly REMOVE Ubuntu's patches: an upgrade that is a
    regression. So these are flagged, not silently dropped -- the reader has
    to check the distro changelog and decide.
    """
    out = {}
    for dist in md.distributions():
        try:
            name = dist.metadata['Name']
            loc = str(dist.locate_file(''))
        # silent-ok: an unreadable dist-info cannot be classified either way, and
        except Exception:   # this map only ANNOTATES a report -- skipping one entry
            continue        # loses a hint, never a finding.
        if name and '/dist-packages' in loc:
            out[norm(name)] = True
    return out


# T1797 -- A BASELINE ENTRY WITHOUT A DATE IS PERMANENT BY CONSTRUCTION. The
# audit's point, and it is about mechanics rather than diligence: the scan is
# green for exactly as long as an id sits on the list, so the measure of risk
# stops growing while the risk does not. A verdict like "Ubuntu backported this"
# is true of a package VERSION, and versions move.
#
# So every entry carries `reviewed:YYYY-MM-DD` -- when a person last established
# that verdict, not when the line was written. The dates seeded with this feature
# were derived from git (the last commit that touched each line), never invented:
# a date that claims a check nobody made is the same lie as no date at all, one
# step better disguised.
#
# ⚠ AGE NEVER FAILS THE RUN, and that is deliberate. A gate that turns red on a
# calendar blocks every session's closure for something no commit caused --
# T1665 measured what that costs (four consecutive red runs, one of them a single
# line in .gitignore, and rule 24 ties closing a ticket to a green run). What age
# does instead is ride on the line everybody already reads: the OK line carries
# the OLDEST review date and its age in days, so a green result cannot be read
# without seeing how stale its assumptions are.
REVIEW_RE = re.compile(r'reviewed:(\d{4}-\d{2}-\d{2})\b')
# A quarter. Long enough that a stable verdict is not re-litigated every month,
# short enough that "checked against Ubuntu's changelog" has not silently become
# a statement about a package three versions ago.
STALE_DAYS = 90


def review_date(note):
    """The date in an entry's note, or None when it carries none."""
    m = REVIEW_RE.search(note or '')
    if not m:
        return None
    try:
        return datetime.date.fromisoformat(m.group(1))
    except ValueError:
        return None


def read_baseline(path):
    out = set()
    if not os.path.exists(path):
        return out
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            line = line.split('#')[0].strip()
            if line:
                out.add(line)
    return out


def read_notes(path):
    """{advisory id -> its trailing comment}, so --regen does not throw away the
    reasoning (T1428). The verdict on an entry -- "Ubuntu backported this",
    "this is the wheel's OpenSSL, not ours" -- costs an afternoon of changelog
    reading and cannot be recovered from the id. Losing it on the next regen
    would leave a bare list that says "32 problems" when 16 of them are not."""
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding='utf-8') as fh:
        for line in fh:
            if line.lstrip().startswith('#') or '#' not in line:
                continue
            vid, _, note = line.partition('#')
            if vid.strip():
                out[vid.strip()] = note.strip()
    return out


def write_baseline(path, ids, notes=None, today=None):
    """T1797: an id that arrives WITHOUT a note is new to this list, so it is
    stamped with today's date -- it was just looked at. An id that already has
    one keeps it, note and date together: a regen is not a review, and restamping
    on every regen would turn the date into a timestamp of the last time anybody
    ran a script."""
    notes = notes or {}
    today = today or datetime.date.today()
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('# check_osv.py baseline (T1225) -- DEBT, NOT PERMISSION.\n')
        fh.write('# Advisories present when this gate was introduced. A NEW one\n')
        fh.write('# fails the run; these are carried by their own ticket. This list\n')
        fh.write('# may SHRINK (--regen after an upgrade); never widen it by hand to\n')
        fh.write('# get a commit through -- that is the one move that turns a gate\n')
        fh.write('# into decoration.\n')
        # T1428: the per-entry notes below are the point of this file. Twelve of
        # the ids here are already fixed on this machine by an Ubuntu backport
        # (the version number does not move, so OSV cannot see it) and four
        # cannot apply to it at all. A bare list would say "32 problems" when
        # half of them are not, which is how a gate stops being believed.
        fh.write('#\n')
        fh.write('# Each id carries WHY it is here (T1428). Read the note before\n')
        fh.write('# treating a line as debt: a backported fix and an open hole look\n')
        fh.write('# identical from the version number alone. The commands behind each\n')
        fh.write('# verdict are in T1428; what stays open is a decision, in T1235.\n')
        fh.write('#\n')
        fh.write('# Each id also carries `reviewed:YYYY-MM-DD` (T1797): when its\n')
        fh.write('# verdict was last ESTABLISHED, not when the line was written. A\n')
        fh.write('# regen keeps it -- a regen is not a review. Re-stamp one after\n')
        fh.write('# actually re-checking it: check_osv.py --reviewed <id> [<id>...]\n')
        for i in ids:
            note = notes.get(i)
            if not note:
                note = 'reviewed:%s  NEW -- no verdict recorded yet.' % today.isoformat()
            fh.write('%s   # %s\n' % (i, note))


def pypi_pins(root):
    out = {}    # keyed, because the two locks share packages: one question, one hit each
    for lock in PYPI_LOCKS:
        path = os.path.join(root, lock)
        if not os.path.exists(path):
            continue
        with open(path, encoding='utf-8') as fh:
            for line in fh:
                # A backslash and --hash lines follow "name==1.2" (T2496)
                line = line.split('#')[0].strip().rstrip('\\').strip()
                if '==' in line and not line.startswith('--'):
                    name, _, ver = line.partition('==')
                    out[(norm(name.strip()), ver.strip())] = ('PyPI', name.strip(), ver.strip())
    return list(out.values())


def npm_pins(root):
    out = []
    path = os.path.join(root, 'frontend', 'package-lock.json')
    if not os.path.exists(path):
        return out
    with open(path, encoding='utf-8') as fh:
        data = json.load(fh)
    for key, meta in (data.get('packages') or {}).items():
        if not key.startswith('node_modules/'):
            continue
        name = key.split('node_modules/')[-1]
        ver = meta.get('version')
        if name and ver:
            out.append(('npm', name, ver))
    return out


def query(pins):
    body = {'queries': [{'package': {'name': n, 'ecosystem': e}, 'version': v}
                        for e, n, v in pins]}
    req = urllib.request.Request(
        API, data=json.dumps(body).encode(), headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def severity_of(vid):
    """Best-effort severity, so the report can be ordered. Never fatal."""
    try:
        with urllib.request.urlopen(VULN + vid, timeout=20) as resp:
            d = json.load(resp)
    # silent-ok: severity is decoration for ORDERING the report; '' means "unknown"
    except Exception:   # and the advisory is still reported. The FINDING never
        return ''       # depends on this call -- see the docstring above.
    for s in (d.get('severity') or []):
        if s.get('type', '').startswith('CVSS'):
            return s.get('score', '')
    return ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), '..', '..'))
    ap.add_argument('--quiet', action='store_true')
    ap.add_argument('--regen', action='store_true',
                    help='rewrite the baseline from what is found now')
    ap.add_argument('--no-severity', action='store_true',
                    help='skip the per-advisory detail fetch')
    ap.add_argument('--reviewed', nargs='+', metavar='ID',
                    help='re-stamp these baseline entries as reviewed TODAY '
                         '(after actually re-checking them)')
    args = ap.parse_args()
    root = os.path.abspath(args.root)

    # T1797: re-stamping is a local edit, not a scan -- it must not need the
    # network, and it must refuse an id that is not on the list rather than
    # quietly stamping nothing. The whole value of the date is that somebody
    # went and looked; a command that succeeds without changing a line would
    # let "I re-checked it" be recorded by a typo.
    if args.reviewed:
        bpath = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)
        notes = read_notes(bpath)
        unknown = [i for i in args.reviewed if i not in notes]
        if unknown:
            print('check_osv: not in the baseline: %s' % ', '.join(unknown))
            print('  Nothing was stamped. Check the id against %s.' % BASELINE_NAME)
            return 2
        today = datetime.date.today().isoformat()
        for i in args.reviewed:
            note = REVIEW_RE.sub('reviewed:' + today, notes[i], count=1) \
                if REVIEW_RE.search(notes[i]) else ('reviewed:%s  %s' % (today, notes[i]))
            notes[i] = note
        write_baseline(bpath, sorted(read_baseline(bpath)), notes=notes)
        print('check_osv: re-stamped %d entry(ies) as reviewed %s'
              % (len(args.reviewed), today))
        return 0

    pins = pypi_pins(root) + npm_pins(root)
    if not pins:
        print('check_osv: nothing to scan (no requirements.lock, no package-lock.json)')
        return 2
    if not args.quiet:
        print('check_osv: querying OSV for %d pinned package(s)' % len(pins))

    try:
        # The batch endpoint caps the number of queries per call in practice;
        # chunking keeps large lockfiles working and each chunk independently
        # retryable.
        results = []
        CHUNK = 400
        for i in range(0, len(pins), CHUNK):
            results.extend(query(pins[i:i + CHUNK]).get('results', []))
    except (urllib.error.URLError, OSError, ValueError) as e:
        # UNKNOWN, not clean. A scanner that cannot reach its database has told
        # you nothing, and reporting that as success is the failure mode this
        # whole ticket exists to remove.
        print('check_osv: UNABLE to reach OSV (%s) -- result is UNKNOWN, not clean' % e)
        return 2

    baseline = read_baseline(os.path.join(root, 'backend', 'scripts', BASELINE_NAME))

    hits, known = [], []
    for pin, res in zip(pins, results):
        for v in (res or {}).get('vulns', []) or []:
            vid = v.get('id', '')
            (known if vid in baseline else hits).append((pin, vid))

    if args.regen:
        bpath = os.path.join(root, 'backend', 'scripts', BASELINE_NAME)
        # T1428: carry the reasoning across a regen. An id that survives keeps
        # its verdict; one that has gone takes its note with it.
        write_baseline(bpath, sorted({vid for _, vid in hits + known}),
                       notes=read_notes(bpath))
        print('check_osv: baseline written (%d advisory id(s))'
              % len({vid for _, vid in hits + known}))
        return 0

    gone = baseline - {vid for _, vid in known}
    # T1797: the age of the OLDEST verdict rides on the line everybody already
    # reads. A green that says nothing about its own assumptions is how a
    # baseline becomes permanent without anybody deciding that it should.
    notes = read_notes(os.path.join(root, 'backend', 'scripts', BASELINE_NAME))
    today = datetime.date.today()
    dated = {vid: review_date(notes.get(vid)) for vid in {v for _, v in known}}
    undated = sorted(v for v, d in dated.items() if d is None)
    ages = {v: (today - d).days for v, d in dated.items() if d is not None}
    stale = sorted((a, v) for v, a in ages.items() if a >= STALE_DAYS)

    if not hits:
        msg = ('check_osv: OK -- %d pinned package(s), %d baselined advisory(ies)'
               % (len(pins), len(known)))
        if ages:
            oldest = max(ages.values())
            when = min(d for d in dated.values() if d is not None)
            msg += ('; oldest verdict reviewed %s (%d day(s) ago)'
                    % (when.isoformat(), oldest))
        if undated:
            msg += ('\n  %d entry(ies) carry NO review date: %s'
                    % (len(undated), ', '.join(undated[:6])))
        if stale:
            msg += ('\n  %d verdict(s) older than %d days -- a verdict is about a '
                    'package VERSION, and versions move:' % (len(stale), STALE_DAYS))
            for a, v in stale[:8]:
                msg += '\n    %-22s %d days' % (v, a)
            msg += ('\n  Re-check, then: python3 backend/scripts/check_osv.py '
                    '--reviewed <id>')
            msg += ('\n  (this does NOT fail the run: a calendar must not turn the '
                    'branch red for every session)')
        if gone:
            msg += ('\n  %d baselined advisory(ies) no longer apply -- lock it in:'
                    '\n    python3 backend/scripts/check_osv.py --regen' % len(gone))
        print(msg)
        return 0

    by_pkg = {}
    for (eco, name, ver), vid in hits:
        by_pkg.setdefault((eco, name, ver), []).append(vid)

    print('\ncheck_osv: %d NEW advisory hit(s) across %d package(s) '
          '(%d already baselined)\n' % (len(hits), len(by_pkg), len(known)))
    distro = distro_managed()
    for (eco, name, ver) in sorted(by_pkg):
        ids = sorted(set(by_pkg[(eco, name, ver)]))
        tag = '  [distro-managed: check the Ubuntu changelog before "upgrading"]' \
            if (eco == 'PyPI' and norm(name) in distro) else ''
        sev = ''
        if not args.no_severity and ids:
            sev = severity_of(ids[0])
        print('  %-5s %-24s %-14s %s%s%s'
              % (eco, name, ver, ', '.join(ids[:4]),
                 ('  [%s]' % sev) if sev else '', tag))
        if len(ids) > 4:
            print('  %-5s %-24s %-14s ... and %d more' % ('', '', '', len(ids) - 4))
    print('\n  Fix by upgrading the package ON THE MACHINE, then regenerating the')
    print('  lock (gen_requirements_lock.py). Accepting one deliberately means an')
    print('  IGNORE entry here with a reason and a ticket -- never a silent pass.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
