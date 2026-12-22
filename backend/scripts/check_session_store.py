#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""check_session_store.py -- T1581

Four abandoned session stores turned up in one audit, holding 419 still-valid
tokens, world-readable. That is not four mistakes; it is the absence of a
convention about where the store lives -- and a fifth appears at the next path
change unless something refuses it.

WHAT THIS ASKS, and the distinction is the whole design (KL-722): not "is file Y
gone" -- that is a fact about the world, true until someone picks another name --
but "is there any session store OUTSIDE the one allowed path". The allowed path
is READ FROM auth.py rather than written here, so the gate follows the code
instead of having to be remembered alongside it.

Why the path is parsed rather than imported: `auth.py` is under rule 4 (do not
edit) and importing it loads the live session file and its lock. A gate must not
touch the thing it audits.

SECRECY: this prints paths, counts and permissions. It never prints file
CONTENT, and never a token -- the whole point is that these files are readable by
any process on the machine, so a gate that echoed them would be one more copy.

Also scans SHALLOW_ROOTS (/tmp) one level deep: the SESSION_FILE env route puts
a store there and in no tree at all.

Run: python3 backend/scripts/check_session_store.py [--root <repo>]
Exit 0 = only the sanctioned store exists, 1 = a stray store, 2 = cannot answer.
"""
import argparse
import json
import os
import re
import sys

# The trees a store has historically appeared in: the two code trees, the serving
# tree, and the shared data directory. A store outside ALL of these would not be
# reachable by the app, so it is not what this gate is for.
HOST_ROOTS = [
    '/srv/edablo',
    '/srv/edablo-src',
    '/srv/edablo-dev',
    '/srv/edablo-data',
]
# T1581: the third route to a stray store is SESSION_FILE from the environment,
# and it does NOT land in any tree above -- `tempfile.mkdtemp()` creates its
# directory in /tmp itself, so the store appears at /tmp/<dir>/<name>. That route
# was not theoretical: backend/scripts/test_session_file_mode.py left one store
# per run there, 52 of them between 2026-09-06 and 2026-09-10, and this gate was
# green throughout because /tmp was not on its list.
# SHALLOW on purpose -- the root's own files plus ONE level down, never a full
# walk. /tmp holds ~6500 directories here; a gate that walks them all gets
# deleted by somebody as "the slow one" long before it ever catches anything,
# and a cheap gate that survives beats a thorough gate that does not.
SHALLOW_ROOTS = ['/tmp']
# T1685: the trees that SERVE. An edit tree never serves anything, so a machine
# holding only an edit tree has no sessions to keep a store for. This
# is the SUBJECT test, deliberately separate from HOST_ROOTS above, which is the
# SCOPE test -- see the note beside the skip in main(): welding the two gives
# either permanent red or a silent pass.
SERVING_TREES = ['/srv/edablo', '/srv/edablo-dev']
# Shape, not name: a store is a JSON object whose values carry a token's fields.
# Keying on the NAME alone is what lets the fifth file arrive called something
# else; the name pattern only decides what is cheap to open.
NAME_HINT = re.compile(r'^\.?sessions[\w.-]*\.json$')
TOKEN_KEYS = {'login', 'created', 'ttl'}


def sanctioned_path(root):
    """The one allowed store, as auth.py computes it -- parsed, not imported."""
    auth = os.path.join(root, 'auth.py')
    if not os.path.isfile(auth):
        return None
    src = open(auth, encoding='utf-8').read()
    data_dir = re.search(r'^_DATA_DIR\s*=\s*(?:os\.environ\.get\("PANEL_DATA_DIR"\) or )?"([^"]+)"', src, re.M)
    shared = re.search(r'^_SHARED_NAME\s*=\s*"([^"]+)"', src, re.M)
    if not (data_dir and shared):
        return None
    # The fallback arm (_DIR/sessions.json) only applies when the data dir is
    # absent, which on this host it is not; naming it here would invent a second
    # sanctioned path the code does not currently use.
    return os.path.join(data_dir.group(1), shared.group(1))


def looks_like_store(path):
    try:
        if os.path.getsize(path) > 40 * 1024 * 1024:
            return False
        with open(path, encoding='utf-8') as fh:
            data = json.load(fh)
    # A file that will not open or parse as JSON is simply not a session store;
    # reporting it would list every unreadable JSON on the machine.
    # silent-ok: not-a-store is the answer, not a swallowed failure
    except Exception:
        return False
    if not isinstance(data, dict) or not data:
        return False
    for value in list(data.values())[:5]:
        if isinstance(value, dict) and TOKEN_KEYS & set(value):
            return True
    return False


def scan(roots, allowed):
    strays = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames
                           if d not in ('node_modules', '.git', 'dist', '__pycache__')]
            for fn in filenames:
                if not fn.endswith('.json') or not NAME_HINT.match(fn):
                    continue
                full = os.path.realpath(os.path.join(dirpath, fn))
                if allowed and full == os.path.realpath(allowed):
                    continue
                if looks_like_store(full):
                    strays.append(full)
    return sorted(set(strays))


def scan_shallow(roots, allowed):
    """Strays in a root's own files and one level below it -- no deeper.

    Returns (strays, unreadable) and COUNTS what it could not open rather than
    skipping it in silence: /tmp carries other users' private directories, and
    "found nothing" must not be indistinguishable from "could not look".
    """
    strays, unreadable = [], 0
    for root in roots:
        if not os.path.isdir(root):
            continue
        try:
            names = os.listdir(root)
        except OSError:
            unreadable += 1
            continue
        for name in names:
            here = os.path.join(root, name)
            candidates = []
            try:
                if os.path.isfile(here):
                    candidates.append((name, here))
                elif os.path.isdir(here) and not os.path.islink(here):
                    for sub in os.listdir(here):
                        full = os.path.join(here, sub)
                        if os.path.isfile(full):
                            candidates.append((sub, full))
            except OSError:
                unreadable += 1
                continue
            for fn, full in candidates:
                if not fn.endswith('.json') or not NAME_HINT.match(fn):
                    continue
                full = os.path.realpath(full)
                if allowed and full == os.path.realpath(allowed):
                    continue
                if looks_like_store(full):
                    strays.append(full)
    return sorted(set(strays)), unreadable


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=None)
    args = ap.parse_args()
    root = args.root or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    allowed = sanctioned_path(root)
    if not allowed:
        print('check_session_store: cannot read the store path from auth.py -- '
              'nothing checked', file=sys.stderr)
        return 2

    present = [r for r in HOST_ROOTS if os.path.isdir(r)]
    absent = [r for r in HOST_ROOTS if not os.path.isdir(r)]
    if not present:
        # A HOST check, on a machine that is not the host (a CI runner clones the
        # repo alone). Saying so is not the same as passing: this gate is wired
        # into edablo-lint, which runs where the trees are.
        print('check_session_store: none of the host trees are present -- '
              'this check has nothing to look at here (it belongs to the host)')
        return 0

    strays = scan(present, allowed)
    shallow_present = [r for r in SHALLOW_ROOTS if os.path.isdir(r)]
    shallow_absent = [r for r in SHALLOW_ROOTS if not os.path.isdir(r)]
    shallow_strays, unreadable = scan_shallow(shallow_present, allowed)
    strays = sorted(set(strays + shallow_strays))
    live = os.path.isfile(allowed)
    mode = oct(os.stat(allowed).st_mode & 0o777)[2:] if live else '----'
    print('check_session_store: sanctioned store %s (%s, mode %s), '
          '%d of %d tree(s) scanned, %d shallow root(s) one level deep'
          % (allowed, 'present' if live else 'ABSENT', mode, len(present),
             len(HOST_ROOTS), len(shallow_present)))
    # T1581: a root that is not there is SKIPPED, and until this line it was
    # skipped in silence -- "2 tree(s) scanned" and "4 tree(s) scanned" both end
    # in the same OK, and only a reader who happens to know HOST_ROOTS has four
    # entries could tell them apart. This gate exists to catch a PLANTED session
    # store, so "passed" over half the intended ground is precisely the answer
    # that must not be trusted quietly.
    # It is NOT a failure: after the edit/serve trees are split onto separate
    # machines (T1628) two of these four are legitimately absent on each, and a
    # gate that goes permanently red gets bypassed rather than fixed. Absence is
    # made VISIBLE instead of default -- same shape as the fix agreed for
    # edablo-infra-diff: report scanned vs absent, never imply full coverage.
    #
    # rc=0 on absence is the RIGHT answer today but not the final one. Planned
    # for T1628 Phase 0 (session t1628vps owns it): each machine will know which
    # roots it is SUPPOSED to have -- production: the LIVE tree,
    # the beta tree and the data root; development machine:
    # the edit tree ONLY (edablo-data is a single copy that travels
    # with the panel, not a shared directory -- edablo-data-mirror is an hourly
    # offsite rclone sync, i.e. a backup, not a second root) -- so a root missing
    # from the machine's OWN list becomes an error, while a root belonging to the
    # other machine stays normal. Strictly better than either extreme here:
    # absence stops being merely visible without the gate going permanently red,
    # which is the state that gets a gate bypassed.
    #
    # ⚠ THAT LIST DOES NOT SAVE THE DEVELOPMENT MACHINE, and this is a SECOND door into the
    # same failure. `allowed` is computed from auth.py, which ships with the
    # repo, so on the development machine it will still resolve to
    # /path/to/edablo-data/.sessions.json -- a directory that machine is not
    # supposed to have. The store is then absent, and the "a rule needs a
    # subject" branch below returns 1. Permanently red on the development machine, for the
    # correct reason, by a path the per-machine HOST_ROOTS list does not touch.
    # The branch above cannot rescue it either: it requires that NO root be
    # present, and the development machine will have its edit tree.
    # Agreed answer (t1628vps, and better than the per-machine list because it
    # adds no new constant that could itself drift): A MACHINE SERVES SESSIONS IF
    # AND ONLY IF IT HAS A SERVING TREE -- LIVE or
    # beta. An edit tree never serves anything.
    #     serving tree present -> the rule has a subject, branch below unchanged
    #     no serving tree      -> LOUD skip worded like the branch above, rc=0,
    #                             never a silent 0
    # Do NOT soften the branch below to get there: at a TOKEN store "no store
    # anywhere" means authentication is reading something this gate cannot see.
    # The two questions are ORTHOGONAL and must not be welded into one condition:
    #   1. WHAT to scan          -> the list of roots
    #   2. WHETHER the rule has a subject -> presence of a serving tree
    # Weld them and you get either permanent red or a silent pass -- the two
    # modes this whole file exists to avoid.
    if absent:
        print('  NOT scanned (absent on this host): ' + ', '.join(absent))
    if shallow_absent:
        print('  NOT scanned (shallow root absent): ' + ', '.join(shallow_absent))
    if unreadable:
        # Named, not swallowed: a directory this gate could not enter is a place
        # a store could sit unseen, and saying so is the difference between
        # "clean" and "clean as far as I could look".
        print('  %d shallow director(ies) could not be read -- a store there would '
              'be invisible to this gate' % unreadable)
    # A rule needs a subject. Without this, moving the store somewhere auth.py no
    # longer names leaves the gate GREEN -- it would find nothing outside path X
    # and nothing at path X either, and those two facts read identically. At a
    # token store the difference matters: green with no store at all means either
    # "clean" or "authentication is reading from somewhere this gate cannot see".
    # T1685: does the rule have a SUBJECT on this machine? `allowed` is computed
    # from auth.py, which TRAVELS WITH THE REPO, so a development machine resolves it to
    # /path/to/edablo-data/.sessions.json -- a directory that machine is not
    # supposed to have. The store is then absent and the branch below returns 1,
    # permanently, for a correct reason, on a machine that serves nothing. The
    # per-machine root list planned in T1628 does not touch this: it is a SECOND
    # door into the same failure. Neither does the "no host tree at all" branch
    # above -- the development machine will have its edit tree.
    #
    # The predicate was TRUE OF ONE MACHINE and became a CLAIM ABOUT ALL OF THEM
    # the moment there were two. The migration broke nothing; it revealed an
    # assumption that had no way of being visible while the exception did not exist.
    #
    # ⚠ The skip suspends ONLY the "sanctioned store is absent" failure. Strays are
    # still reported and still fail below: a planted token store on a development machine
    # is worth catching whether or not that box serves anything. Suspending the
    # whole tail here would make this a hole rather than a fix.
    serving = [r for r in SERVING_TREES if os.path.isdir(r)]
    if not live and not serving:
        print('  no serving tree on this machine (%s) -- it does not serve sessions, '
              'so "no store at the sanctioned path" is the expected state here, not a '
              'finding. Strays below are still reported.' % ', '.join(SERVING_TREES))
    elif not live:
        print('  there is no store at the sanctioned path -- either the app has never '
              'run here, or it is reading a store this gate does not know about')
        return 1
    if live and mode != '600':
        print('  the store is mode %s -- T1570 set 0600 because any process on this '
              'machine can otherwise read every live token' % mode)
        strays.append(allowed + '  (permissions)')

    if not strays:
        print('check_session_store: OK (no session store outside the sanctioned path)')
        if shallow_present:
            # T1581: the shallow scan is deliberately cheap, and a gate that
            # advertises what it covers has to say what it does not -- otherwise
            # "OK" is read as "nowhere", when it means "not in the places I look".
            print('  (shallow roots are read ONE level deep: a store buried deeper '
                  'than %s/<dir>/<file> is out of scope BY DESIGN -- see the note '
                  'on SHALLOW_ROOTS)' % shallow_present[0])
        return 0
    for s in strays:
        print('  stray session store: ' + s)
    print('check_session_store: %d store(s) outside the sanctioned path -- delete them, '
          'and make the deletion part of whatever moved the path' % len(strays))
    return 1


if __name__ == '__main__':
    sys.exit(main())
