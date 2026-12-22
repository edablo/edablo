#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_session_store_gate.py -- T1581

The gate refuses a session store outside the one sanctioned path. Three
properties are worth pinning, and each is a way the gate could be green while
being useless:

  1. it must find a store under ANOTHER NAME. All four abandoned stores were
     correctly named under a previous convention, so a gate keyed on today's four
     names would have been green the moment someone picked a fifth.
  2. it must fail when the sanctioned path holds NOTHING -- "no store outside X"
     and "no store anywhere" read identically otherwise, and at a token store the
     second means authentication is reading from somewhere this gate cannot see.
  3. it must not mistake an ordinary JSON file for a store. A gate that cries
     wolf on package.json teaches its reader to skip its output.

Run: python3 backend/scripts/test_session_store_gate.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GATE = os.path.join(ROOT, 'backend', 'scripts', 'check_session_store.py')

PASS, FAILS = 0, []


def ok(cond, what):
    global PASS
    if cond:
        PASS += 1
    else:
        FAILS.append(what)


def run(gate_src_dir, roots, shallow=(), serving=None):
    """Run the gate with HOST_ROOTS, SHALLOW_ROOTS and SERVING_TREES redirected.

    T1685 added the third list and it has to be redirected for the same reason as
    the second, and I got the default WRONG in the first version -- CI caught it.
    ⚠ Leaving SERVING_TREES at the real serving trees means the answer
    depends on WHERE THE SUITE RUNS: both exist on the host, so every scenario is
    "this machine serves"; on a GitHub runner NEITHER exists, so every scenario
    silently becomes "this machine is a development machine" and the pre-T1685 assertion
    "an empty sanctioned path fails rather than passing quietly" turns green by
    skipping. Green here, red there, same code -- the weather again (KL-722), one
    list further along than the note above.
    So the DEFAULT is a directory that certainly exists: the sandbox itself. Every
    scenario then runs as "this machine serves" no matter where the suite runs, and
    a scenario that wants the development machine says so explicitly.

    BOTH lists have to be redirected, and the second one is easy to forget: it
    defaults to the real /tmp, so a gate under test would report whatever the
    machine happens to be holding and this suite would pass or fail on the
    weather rather than on the gate. That is the same confusion between a
    PROPERTY and the STATE OF THE WORLD the gate itself is built to avoid
    (KL-722) -- it just moved into the test. Measured while adding the shallow
    scan: the suite went red on an unrelated assertion because 52 real stores in
    /tmp reached a sandboxed run.
    """
    src = open(GATE, encoding='utf-8').read()
    src = src.replace("HOST_ROOTS = [\n    '/srv/edablo',\n    '/srv/edablo-src',\n"
                      "    '/srv/edablo-dev',\n    '/srv/edablo-data',\n]",
                      'HOST_ROOTS = %r' % (roots,))
    before = src
    src = src.replace("SHALLOW_ROOTS = ['/tmp']", 'SHALLOW_ROOTS = %r' % (list(shallow),))
    assert src != before, 'SHALLOW_ROOTS literal moved -- the test can no longer isolate it'
    before = src
    src = src.replace("SERVING_TREES = ['/srv/edablo', '/srv/edablo-dev']",
                      'SERVING_TREES = %r' % (list(serving) if serving is not None else [gate_src_dir],))
    assert src != before, 'SERVING_TREES literal moved -- the test can no longer isolate it'
    tmp_gate = os.path.join(gate_src_dir, 'gate_under_test.py')
    open(tmp_gate, 'w', encoding='utf-8').write(src)
    p = subprocess.run([sys.executable, tmp_gate, '--root', gate_src_dir],
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


TOKEN = {'tok-abc': {'login': 'someone@example.com', 'created': 1, 'ttl': 99}}

with tempfile.TemporaryDirectory() as tmp:
    # a fake repo whose auth.py names a sanctioned path inside the sandbox
    data = os.path.join(tmp, 'data')
    tree = os.path.join(tmp, 'tree')
    os.makedirs(data); os.makedirs(tree)
    open(os.path.join(tmp, 'auth.py'), 'w').write(
        '_DIR = "x"\n_DATA_DIR = "%s"\n_SHARED_NAME = ".sessions.json"\n' % data)
    allowed = os.path.join(data, '.sessions.json')
    roots = [data, tree]

    # 1. the sanctioned store alone -> clean
    json.dump(TOKEN, open(allowed, 'w'))
    os.chmod(allowed, 0o600)
    rc, out = run(tmp, roots)
    ok(rc == 0, f'the sanctioned store alone passes (rc={rc})\n{out}')

    # 2. a store under a DIFFERENT name, in another tree -> refused
    stray = os.path.join(tree, 'sessions-old-convention.json')
    json.dump(TOKEN, open(stray, 'w'))
    rc, out = run(tmp, roots)
    ok(rc == 1, 'a store under an unfamiliar name is refused')
    ok('sessions-old-convention.json' in out, 'and the refusal names the file')
    ok('tok-abc' not in out and 'example.com' not in out,
       'while printing NO token and no login -- the file is readable by anything on the box already')
    os.remove(stray)

    # 3. an ordinary JSON file is not a store
    json.dump({'name': 'edablo', 'version': '1.0'}, open(os.path.join(tree, 'sessions.json'), 'w'))
    rc, out = run(tmp, roots)
    ok(rc == 0, 'a JSON file that merely LOOKS like one by name is not flagged')
    os.remove(os.path.join(tree, 'sessions.json'))

    # 4. the rule needs a subject: nothing at the sanctioned path is a failure
    os.remove(allowed)
    rc, out = run(tmp, roots)
    ok(rc == 1, 'an empty sanctioned path fails rather than passing quietly')
    ok('no store at the sanctioned path' in out, 'and says which of the two silences it is')

    # 5. permissions: a world-readable live store is the original incident
    json.dump(TOKEN, open(allowed, 'w'))
    os.chmod(allowed, 0o644)
    rc, out = run(tmp, roots)
    ok(rc == 1, 'a world-readable store is refused (T1570 set 0600 for a reason)')
    ok('mode 644' in out, 'and the mode is reported')

    # 6. the SHALLOW route (T1581): SESSION_FILE from the environment puts a store
    #    in NO tree at all -- tempfile.mkdtemp() creates its directory in /tmp, so
    #    the store lands one level below it. This is the route that produced 52
    #    abandoned stores while the gate stayed green.
    os.chmod(allowed, 0o600)
    shallow = os.path.join(tmp, 'shallow')
    nested = os.path.join(shallow, 'sessmode_xyz')
    os.makedirs(nested)
    json.dump(TOKEN, open(os.path.join(nested, '.sessions.json'), 'w'))
    rc, out = run(tmp, roots, shallow=[shallow])
    ok(rc == 1, 'a store ONE level below a shallow root is found (the mkdtemp route)')
    ok('sessmode_xyz' in out, 'and the refusal names it')
    ok('tok-abc' not in out and 'example.com' not in out,
       'and STILL prints no token and no login, on this path too')

    # ...but the same tree with the shallow root not configured stays clean, which
    # is what proves the finding above came from the shallow scan and not from
    # HOST_ROOTS reaching it by some other route.
    rc, out = run(tmp, roots, shallow=[])
    ok(rc == 0, 'with no shallow root configured the same store is NOT reported')

    # 8. a root that is NOT on this host must be named, not skipped in silence.
    #    After the edit/serve trees split onto separate machines (T1628) two of
    #    the four HOST_ROOTS are legitimately absent on each, and before this the
    #    gate said "OK" over half its intended ground in exactly the words it
    #    uses over all of it. Absence stays a rc=0 -- a permanently red gate gets
    #    bypassed, not fixed -- so the whole guarantee is that it is VISIBLE.
    rc, out = run(tmp, roots + ['/nope/gone-after-the-split'], shallow=[])
    ok(rc == 0, 'an absent root does not fail the gate (it is legitimate after the split)')
    ok('NOT scanned' in out and 'gone-after-the-split' in out,
       'but it IS named, so "passed" can never imply ground it never covered')
    ok('%d of %d tree(s) scanned' % (len(roots), len(roots) + 1) in out,
       'and the header counts scanned-of-total, not just scanned')

    # 7. the depth limit is deliberate, so pin it: /tmp is ~6500 directories here
    #    and a gate that walks it all gets deleted as "the slow one". Two levels
    #    down is out of scope BY DESIGN -- if this ever starts passing, the scan
    #    went recursive and somebody should know it was a choice, not a bug.
    deep = os.path.join(nested, 'deeper')
    os.makedirs(deep)
    os.remove(os.path.join(nested, '.sessions.json'))
    json.dump(TOKEN, open(os.path.join(deep, '.sessions.json'), 'w'))
    rc, out = run(tmp, roots, shallow=[shallow])
    ok(rc == 0, 'TWO levels below a shallow root is out of scope by design (cheap beats thorough)')

# ---------------------------------------------------------------------------
# T1685: does the rule have a SUBJECT on this machine?
#
# `allowed` comes from auth.py, which TRAVELS WITH THE REPO, so a development machine
# resolves a path to a directory it is not supposed to have, the store is absent,
# and the gate returns 1 forever -- for a correct reason, on a machine that serves
# nothing. The predicate was true of ONE machine and became a claim about ALL of
# them the moment there were two.
#
# Four scenarios, and the last two are what stop the skip being a hole.
with tempfile.TemporaryDirectory() as tmp:
    data = os.path.join(tmp, 'data')
    tree = os.path.join(tmp, 'tree')
    os.makedirs(data)
    os.makedirs(tree)
    # Same shape sanctioned_path() actually parses (_DATA_DIR + _SHARED_NAME), not
    # a plausible-looking assignment: my first version wrote `SESSION_FILE = ...`,
    # the parser returned None, and all six new assertions failed with rc=2 --
    # a fixture that never reached the branch under test, reported as six defects.
    open(os.path.join(tmp, 'auth.py'), 'w', encoding='utf-8').write(
        '_DIR = "x"\n_DATA_DIR = "%s"\n_SHARED_NAME = ".sessions.json"\n' % data)
    roots = [tree]
    served = os.path.join(tmp, 'serve')

    # 1. no serving tree, no store -> LOUD skip, rc=0. Not a silent zero.
    rc, out = run(tmp, roots, shallow=[], serving=[served])
    ok(rc == 0, 'a machine with no serving tree does not fail for an absent store')
    ok('does not serve sessions' in out,
       '...and SAYS so -- a silent 0 here would be the failure this file exists against')

    # 2. CONTROL, and without it scenario 1 proves nothing: the same absence on a
    #    machine that DOES serve must still fail. Otherwise "rc=0" above would be
    #    indistinguishable from the gate simply having stopped caring.
    os.makedirs(served)
    rc, out = run(tmp, roots, shallow=[], serving=[served])
    ok(rc == 1, 'CONTROL: the same absent store on a SERVING machine still fails')
    ok('reading a store this gate does not know about' in out,
       '...with the original wording, unchanged')

    # 3. THE HOLE CHECK: a planted stray on a non-serving machine must STILL fail.
    #    The skip suspends only "the sanctioned store is absent"; a token store
    #    sitting somewhere it should not be is worth catching on any machine.
    os.rmdir(served)
    json.dump(TOKEN, open(os.path.join(tree, 'sessions-old.json'), 'w'))
    rc, out = run(tmp, roots, shallow=[], serving=[served])
    ok(rc == 1, 'a stray store still fails even when the machine serves nothing')
    ok('stray session store' in out, '...and is named, not merely counted')

if FAILS:
    print(f'test_session_store_gate: {len(FAILS)} of {PASS + len(FAILS)} FAILED')
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print(f'test_session_store_gate: all {PASS} checks passed')
