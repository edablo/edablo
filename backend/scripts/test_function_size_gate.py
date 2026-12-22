#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What check_function_size can and cannot see (T1574).

Run: python3 backend/scripts/test_function_size_gate.py   (stdlib only)

The gate's docstring promises a list of FORMS it measures -- def, async def,
methods, nested functions, decorated functions, and on the JS side function
declarations, arrow constants, class methods and JSX components. Every one of
those is PLANTED here. A guard whose samples cover one spelling out of two is
how `z-[9999]` stayed invisible behind a misplaced `\\b` while the counter said
OK: green then means "I did not ask", and nothing distinguishes it from "there
is nothing there".

The plants are 301 lines -- one over the floor, the size a real function
actually reaches. A 3000-line sample would prove the gate can see an elephant.

Every assertion that expects a refusal checks the EXIT CODE, not the text: a
gate that cannot read its input must be distinguishable from a clean one by the
thing callers actually branch on.

THE JS/JSX HALF IS NOT MISSING -- IT LIVES IN
frontend/scripts/test_function_size_js.cjs, and it is there for a measured
reason. The gate reads JS through espree, which is installed by `npm ci` into
frontend/node_modules; after ci.yml split into two parallel jobs (T1615), this
file runs in the BACKEND job, where node_modules does not exist. Run 2592ace1:
`REFUSED -- the JS/JSX reader failed: Cannot find module 'espree'`, four
assertions red. The gate was RIGHT to refuse -- a parser it cannot load has not
found zero long functions -- so the fix is not to soften the gate and not to
skip the assertions here in silence, which is the shape this whole ticket keeps
deleting. Each half is tested where its toolchain lives.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATE = os.path.join(HERE, 'check_function_size.py')
REAL_SPANS = os.path.abspath(os.path.join(HERE, '..', '..', 'frontend', 'scripts', 'lib', 'functionSpans.cjs'))

passed = failed = 0


def ok(label, cond, extra=''):
    global passed, failed
    if cond:
        passed += 1
        print('PASS  ' + label)
    else:
        failed += 1
        print('FAIL  ' + label + ('  => ' + str(extra)[:400] if extra else ''))


def body(n):
    """n lines of plausible function body -- not padding a reader would delete."""
    return ''.join('    total += row[%d]\n' % i for i in range(n))


def run(root, *args):
    p = subprocess.run([sys.executable, GATE, '--root', root] + list(args),
                       capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def make_root(tmp, files):
    for rel, text in files.items():
        ap = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(ap), exist_ok=True)
        with open(ap, 'w', encoding='utf-8') as fh:
            fh.write(text)
    # T1625: the gate writes its baseline to <root>/backend/scripts/, and
    # write_baseline does NOT create that directory. Without this line every
    # `--regen` in this file died with FileNotFoundError and wrote nothing --
    # while the assertions AFTER it still passed, for unrelated reasons (an
    # absent baseline fails an oversized file just as a stale one would). The
    # regen tests were therefore inert from the day they were written.
    os.makedirs(os.path.join(tmp, 'backend', 'scripts'), exist_ok=True)
    lib = os.path.join(tmp, 'frontend', 'scripts', 'lib')
    os.makedirs(lib, exist_ok=True)
    os.makedirs(os.path.join(tmp, 'frontend', 'src'), exist_ok=True)
    link = os.path.join(lib, 'functionSpans.cjs')
    if not os.path.exists(link):
        # A symlink, so node resolves it to its real path and finds the repo's
        # espree; a copy here would be a second version to keep in step.
        os.symlink(REAL_SPANS, link)
    return tmp


# --------------------------------------------------------------------------
# Every FORM the docstring promises, each planted at 301 lines.
# --------------------------------------------------------------------------
PY_FORMS = {
    'def': 'def plain(row):\n    total = 0\n%s    return total\n' % body(298),
    'async def': 'async def fetched(row):\n    total = 0\n%s    return total\n' % body(298),
    'method': 'class Holder:\n    def method(self, row):\n        total = 0\n%s        return total\n'
              % ''.join('        total += row[%d]\n' % i for i in range(298)),
    # The INNER function is the 301-line one here; the outer is longer still,
    # which is the point -- both are reported and neither hides the other.
    'nested': 'def outer(row):\n    def inner(r):\n        total = 0\n%s        return total\n    return inner\n'
              % ''.join('        total += r[%d]\n' % i for i in range(298)),
    'decorated': '@staticmethod\ndef decorated(row):\n    total = 0\n%s    return total\n' % body(298),
}

with tempfile.TemporaryDirectory() as tmp:
    files = {}
    for i, (form, src) in enumerate(PY_FORMS.items()):
        files['backend/form_%d.py' % i] = src
    root = make_root(tmp, files)

    for i, form in enumerate(PY_FORMS):
        rc, out = run(root, 'backend/form_%d.py' % i)
        ok('python form seen: %s' % form, rc == 1 and '301 lines' in out, (rc, out[:200]))

    # CONTROL: the same shape one line SHORTER must pass, or the gate is simply
    # failing everything and the assertions above measure nothing.
    with open(os.path.join(root, 'backend', 'form_0.py'), 'w', encoding='utf-8') as fh:
        fh.write('def plain(row):\n    total = 0\n%s    return total\n' % body(297))
    rc, out = run(root, 'backend/form_0.py')
    ok('CONTROL: 300 lines passes, so the verdict tracks the number', rc == 0, (rc, out[:200]))

# --------------------------------------------------------------------------
# Refusals: the gate must be able to say "I could not look".
# --------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    root = make_root(tmp, {'backend/ok.py': 'def small():\n    return 1\n'})

    rc, out = run(root)
    ok('no files given means the WHOLE TREE, and says so -- never "nothing to check"',
       rc == 0 and 'whole tree' in out, (rc, out[:200]))

    with open(os.path.join(root, 'backend', 'broken.py'), 'w', encoding='utf-8') as fh:
        fh.write('def broken(:\n    pass\n')
    rc, out = run(root, 'backend/broken.py')
    ok('a python file that does not parse is a REFUSAL, not a clean file',
       rc == 2 and 'REFUSED' in out, (rc, out[:200]))

    rc, out = run(root, 'backend/ok.py')
    ok('a file with nothing long passes and SAYS WHAT IT COUNTED',
       rc == 0 and 'function(s) in 1 file(s) checked' in out, (rc, out[:200]))

    rc, out = run(root, 'README.md')
    ok('a path outside the watched roots is named, not silently dropped',
       rc == 0 and 'nothing checked' in out, (rc, out[:200]))

# --------------------------------------------------------------------------
# The baseline: what it licenses, and what it stops licensing.
# --------------------------------------------------------------------------
# CONTROL for the line above: "whole tree" must mean it, not an empty walk that
# happens to exit 0. A long function nobody named still has to fail.
with tempfile.TemporaryDirectory() as tmp:
    root = make_root(tmp, {'backend/unnamed.py':
                           'def grower(row):\n    total = 0\n%s    return total\n' % body(298)})
    rc, out = run(root)
    ok('CONTROL: an unnamed long function fails the no-argument run',
       rc == 1 and 'unnamed.py::grower' in out, (rc, out[:200]))

with tempfile.TemporaryDirectory() as tmp:
    long_fn = 'def grower(row):\n    total = 0\n%s    return total\n' % body(298)
    root = make_root(tmp, {'backend/mod.py': long_fn})
    os.makedirs(os.path.join(root, 'backend', 'scripts'), exist_ok=True)

    rc, out = run(root, '--regen')
    ok('regen records the long function', rc == 0 and '1 function(s) over 300' in out, out[:200])

    # --regen must CREATE the directory it writes into, not assume it. It used to
    # die with an unhandled FileNotFoundError -- and that crash hid a real hole
    # for a while: these very tests ran regen against roots without the
    # directory, so every regen died, and the assertions after them still passed,
    # because a MISSING baseline fails an oversized file exactly as a stale one
    # does (KL-792). The control is a root where nothing has been created.
    bare = tempfile.mkdtemp()
    os.makedirs(os.path.join(bare, 'backend'), exist_ok=True)
    with open(os.path.join(bare, 'backend', 'mod.py'), 'w', encoding='utf-8') as fh:
        fh.write('def grower(row):\n    total = 0\n%s    return total\n' % body(298))
    rc_b, out_b = run(bare, '--regen')
    wrote = os.path.isfile(os.path.join(bare, 'backend', 'scripts', 'function_size_baseline.txt'))
    ok('regen creates the directory it writes into rather than crashing',
       rc_b == 0 and wrote, (rc_b, wrote, out_b[:160]))

    rc, out = run(root, 'backend/mod.py')
    ok('a baselined function passes at its recorded size', rc == 0, (rc, out[:200]))

    with open(os.path.join(root, 'backend', 'mod.py'), 'w', encoding='utf-8') as fh:
        fh.write('def grower(row):\n    total = 0\n%s    return total\n' % body(299))
    rc, out = run(root, 'backend/mod.py')
    ok('one line MORE than the baseline fails', rc == 1 and '+1' in out, (rc, out[:200]))

    # A rename must not silently inherit the old entry's licence.
    with open(os.path.join(root, 'backend', 'mod.py'), 'w', encoding='utf-8') as fh:
        fh.write('def renamed(row):\n    total = 0\n%s    return total\n' % body(298))
    rc, out = run(root, 'backend/mod.py')
    ok('a RENAMED function does not inherit the old entry -- it is capped at 300',
       rc == 1 and 'renamed' in out, (rc, out[:200]))

    # An entry that fell to the floor binds nothing and must be dropped, not lowered.
    with open(os.path.join(root, 'backend', 'mod.py'), 'w', encoding='utf-8') as fh:
        fh.write('def grower(row):\n    return 1\n')
    run(root, '--regen')
    with open(os.path.join(root, 'backend', 'scripts', 'function_size_baseline.txt'), encoding='utf-8') as fh:
        text = fh.read()
    ok('an entry at or below the floor is DROPPED, not lowered to a number that binds nothing',
       'backend/mod.py::grower' not in text, text[-200:])

# --------------------------------------------------------------------------
# --regen on ONE file must not freeze the rest of the tree.
# --------------------------------------------------------------------------
with tempfile.TemporaryDirectory() as tmp:
    mine = 'def mine(row):\n    total = 0\n%s    return total\n' % body(298)
    theirs = 'def theirs(row):\n    total = 0\n%s    return total\n' % body(298)
    root = make_root(tmp, {'backend/mine.py': mine, 'backend/theirs.py': theirs})
    rc, out = run(root, '--regen')
    ok('the blanket regen this block stands on actually ran', rc == 0, (rc, out[:200]))
    # Somebody else's file grows while I shrink mine -- the situation a blanket
    # --regen quietly blesses.
    with open(os.path.join(root, 'backend', 'theirs.py'), 'w', encoding='utf-8') as fh:
        fh.write('def theirs(row):\n    total = 0\n%s    return total\n' % body(320))
    with open(os.path.join(root, 'backend', 'mine.py'), 'w', encoding='utf-8') as fh:
        fh.write('def mine(row):\n    total = 0\n%s    return total\n' % body(290))
    run(root, '--regen', 'backend/mine.py')
    rc, out = run(root, 'backend/theirs.py')
    ok("--regen on ONE file leaves somebody else's growth still failing",
       rc == 1 and 'theirs' in out, (rc, out[:200]))
    rc, out = run(root, 'backend/mine.py')
    ok('...and does re-record the file it was given', rc == 0, (rc, out[:200]))


# --------------------------------------------------------------------------
# T1625 (T1622's twin): a path REJECTED by in_scope must not become a
# whole-tree rebuild.
#
# `only` was built from the paths that pass in_scope(), and the ones that fail
# were dropped in silence. Drop them ALL and `only` is empty -- which regen()
# reads as "no scope given", i.e. the whole tree. So a typo in a path rewrote
# every row while the message read as if it had done what was asked. Measured
# 2026-09-07 on the real tree: `--regen README.md` changed four rows, among them
# TableGridModals 464 -> 439, which the caller had neither named nor touched.
#
# Note what is NOT the bug, because it is where anyone would test first and it
# behaves correctly: an in-scope path that does not EXIST keeps `only` non-empty,
# matches nothing, and leaves the baseline alone. The gate is safe exactly where
# it gets tested and unsafe exactly where a typo lands.
# --------------------------------------------------------------------------
def baseline_text(root):
    # Returns None rather than raising, so "the regen never wrote a baseline"
    # arrives as a NAMED failure instead of a traceback that stops the run
    # before any assertion is reached -- which is how this whole family of
    # tests stayed inert (T1625).
    path = os.path.join(root, 'backend', 'scripts', 'function_size_baseline.txt')
    if not os.path.exists(path):
        return None
    with open(path, encoding='utf-8') as fh:
        return fh.read()


with tempfile.TemporaryDirectory() as tmp:
    mine = 'def mine(row):\n    total = 0\n%s    return total\n' % body(298)
    theirs = 'def theirs(row):\n    total = 0\n%s    return total\n' % body(298)
    root = make_root(tmp, {'backend/mine.py': mine, 'backend/theirs.py': theirs,
                           'README.md': '# not a file this gate bookkeeps\n'})
    run(root, '--regen')
    # Both shrink. Nobody is named -- the caller fat-fingers the path instead.
    for rel, n in (('backend/mine.py', 290), ('backend/theirs.py', 290)):
        with open(os.path.join(root, rel), 'w', encoding='utf-8') as fh:
            fh.write('def %s(row):\n    total = 0\n%s    return total\n'
                     % (rel.split('/')[-1][:-3], body(n)))
    before = baseline_text(root)
    ok('a blanket --regen actually WRITES a baseline (make_root must create '
       'backend/scripts/ -- without it every regen here dies unread)',
       before is not None, 'no baseline after --regen: the regen tests are inert')
    rc, out = run(root, '--regen', 'README.md')
    ok('--regen REFUSES when every named path is out of scope',
       rc == 2, (rc, out[:200]))
    ok('...and names the path it rejected, so the caller can see the typo',
       'README.md' in out, out[:200])
    ok('...and leaves the baseline BYTE-IDENTICAL -- the whole ticket',
       baseline_text(root) == before, 'baseline was rewritten by a refused call')

    # A junk path ALONGSIDE a real one must not refuse: the real one is honoured
    # and the junk is named out loud rather than dropped in silence.
    rc, out = run(root, '--regen', 'README.md', 'backend/mine.py')
    ok('a rejected path next to a real one does not block the real one', rc == 0, (rc, out[:200]))
    ok('...and the ignored path is reported, not swallowed', 'ignoring README.md' in out, out[:200])
    # The row nobody named must be BYTE-IDENTICAL, and that has to be read from
    # the file. Asking the gate whether theirs.py passes cannot fail here: it
    # shrank to 293, so it is inside its cap whether the row still says 301 or
    # was wrongly rebuilt down to nothing. An assertion that holds before AND
    # after the bug it guards is measuring an adjacent property.
    rows_after = [l for l in (baseline_text(root) or '').splitlines()
                  if l.strip() and not l.startswith('#')]
    rows_before = [l for l in (before or '').splitlines()
                   if l.strip() and not l.startswith('#')]
    ok("...while the row nobody named is unchanged, read from the file",
       [l for l in rows_after if 'theirs' in l] == [l for l in rows_before if 'theirs' in l],
       ([l for l in rows_before if 'theirs' in l], [l for l in rows_after if 'theirs' in l]))
    ok('CONTROL: and the file that WAS named did change, so the run did something',
       [l for l in rows_after if 'mine' in l] != [l for l in rows_before if 'mine' in l],
       ([l for l in rows_before if 'mine' in l], [l for l in rows_after if 'mine' in l]))

with tempfile.TemporaryDirectory() as tmp:
    root = make_root(tmp, {'backend/mine.py': 'def mine(row):\n    total = 0\n%s    return total\n' % body(298)})
    run(root, '--regen')
    before = baseline_text(root)
    # In-scope but non-existent: `only` stays non-empty, so this is NOT the bug.
    rc, out = run(root, '--regen', 'backend/does_not_exist.py')
    ok('an in-scope path that does not exist is scoped, not a whole-tree rebuild',
       rc == 0 and baseline_text(root) == before, (rc, out[:160]))
    # And the blanket form stays available -- it just says so.
    rc, out = run(root, '--regen')
    ok('a blanket --regen still works and announces WHOLE TREE',
       rc == 0 and 'WHOLE TREE' in out, (rc, out[:160]))

print('\n%d passed, %d failed' % (passed, failed))
sys.exit(1 if failed else 0)
