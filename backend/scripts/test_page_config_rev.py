#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1767 -- a page config cannot be overwritten by a writer who never saw the
version it is overwriting.

POST /api/page-config/{id} writes the WHOLE page. Two designers on one page, or
a designer and the Operator's page.save, used to overwrite each other in silence:
last write wins, and the loser's only evidence was that their work was gone.

The rule is T1025's, reaching the page. The half that is easy to get wrong is not
the refusal -- it is WHEN NOT TO REFUSE:

  · a missing revision on EITHER side lets the write through. A first save, a
    legacy file, or a client that sends no base cannot be PROVEN stale, and
    refusing on a maybe blocks real work to guard a hypothetical.
  · the client must adopt the revision the save RETURNS. Without that, the second
    autosave is stale against the browser's own first one, and every save after
    the first 409s -- a guard that refuses the person it is protecting.

Both are asserted here, because both fail in the direction that looks like the
feature working.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.pageconfig_schema import (                                  # noqa: E402
    REV_KEY, envelope_rev, is_stale_page_write, normalize_page_rev, stamp_page_rev,
)

PASS, FAIL = 0, []


def check(label, cond, extra=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + (f'  [{extra}]' if extra is not None else ''))


# ── S2: a legacy file reads as rev 0 ─────────────────────────────────────────
check('a config with no revision reads as rev 0, so the guard can engage on it',
      normalize_page_rev({'pageId': 'p'})[REV_KEY] == 0)
check('...and a config that HAS one is left alone',
      normalize_page_rev({'pageId': 'p', REV_KEY: 7})[REV_KEY] == 7)
check('rev 0 is a real revision, not a missing one (the bool/int trap)',
      envelope_rev({REV_KEY: 0}) == 0 and envelope_rev({}) is None)
check('a hand-edited non-integer revision counts as MISSING, never as a number '
      'to compare -- a wrong comparison would refuse legitimate writes',
      envelope_rev({REV_KEY: '3'}) is None and envelope_rev({REV_KEY: True}) is None)

# ── the bump ─────────────────────────────────────────────────────────────────
check('a first save on a legacy page stamps rev 1',
      stamp_page_rev({'pageId': 'p'}, {})[REV_KEY] == 1)
check('a save on rev 4 stamps 5', stamp_page_rev({'pageId': 'p'}, {REV_KEY: 4})[REV_KEY] == 5)
check('the bump does not mutate its inputs',
      (lambda c, st: (stamp_page_rev(c, st), REV_KEY not in c)[1])({'pageId': 'p'}, {REV_KEY: 2}))

# ── the refusal ──────────────────────────────────────────────────────────────
check('⚠ a payload built on an older revision is STALE (the whole point)',
      is_stale_page_write({REV_KEY: 4}, 3) is True)
check('a payload built on the current revision is not',
      is_stale_page_write({REV_KEY: 4}, 4) is False)
check('a payload from the FUTURE is also refused -- it cannot have seen rev 4',
      is_stale_page_write({REV_KEY: 4}, 9) is True)

# ── when NOT to refuse ───────────────────────────────────────────────────────
check('⚠ no revision on disk (first save / legacy file) -> let it through',
      is_stale_page_write({}, 3) is False)
check('⚠ a client that sends no base -> let it through, staleness is unproven',
      is_stale_page_write({REV_KEY: 4}, None) is False)
check('neither side has one -> through', is_stale_page_write({}, None) is False)
check('a garbage base is treated as absent, not as 0 (which would be stale)',
      is_stale_page_write({REV_KEY: 4}, 'three') is False)

# ── the sequence a real editor performs ──────────────────────────────────────
# Load legacy -> save -> save again, adopting the returned rev each time. This is
# the case the guard must NOT break, and the one that breaks first if the client
# forgets to adopt what the server returned.
stored = {}
loaded = normalize_page_rev({'pageId': 'p'})
base = loaded[REV_KEY]
for i in (1, 2, 3):
    check(f'autosave #{i} is accepted', not is_stale_page_write(stored, base))
    stored = stamp_page_rev({'pageId': 'p', 'n': i}, stored)
    base = stored[REV_KEY]          # the client adopts what the save returned
check('three saves in a row leave rev 3', stored[REV_KEY] == 3)

# The same sequence WITHOUT adopting -- the failure this guard would otherwise
# inflict on the only person using it.
stored2, frozen = {}, normalize_page_rev({'pageId': 'p'})[REV_KEY]
stored2 = stamp_page_rev({'pageId': 'p'}, stored2)
check('⚠ a client that does NOT adopt the returned rev is stale on its SECOND '
      'save -- this is why the hook keeps revRef, not the config object',
      is_stale_page_write(stored2, frozen) is True)

# ── a colleague saving in between ────────────────────────────────────────────
mine = 1
theirs = stamp_page_rev({'pageId': 'p', 'who': 'them'}, {REV_KEY: 1})
check('after a colleague saves, my rev-1 payload is refused',
      is_stale_page_write(theirs, mine) is True)
check('...and once I adopt their revision, my next save goes through',
      is_stale_page_write(theirs, theirs[REV_KEY]) is False)

# ── the import cycle this nearly shipped ─────────────────────────────────────
# ⚠ recordlayout_schema imports FROM pageconfig_schema at its own top, so a
# module-level import back is a cycle -- and one that HIDES, because whichever
# module loads first decides whether it raises. It passed locally (tests that
# import pageconfig_schema first) and killed five suites in CI (which imports
# recordlayout_schema first). Both orders are asserted here so the next person
# to reach for a top-level import finds out in one second instead of in a red
# branch.
import importlib   # noqa: E402
import subprocess  # noqa: E402

for first, second in (('backend.recordlayout_schema', 'backend.pageconfig_schema'),
                      ('backend.pageconfig_schema', 'backend.recordlayout_schema')):
    r = subprocess.run([sys.executable, '-c',
                        f'import sys; sys.path.insert(0, {ROOT!r});'
                        f'import {first}; import {second}'],
                       capture_output=True, text=True)
    check(f'importing {first.split(".")[-1]} FIRST does not raise',
          r.returncode == 0, r.stderr.strip()[-160:])

_rl = importlib.import_module('backend.recordlayout_schema')
check('the revision KEY is the same string on both sides (it is duplicated as a '
      'literal to break the cycle, so nothing else holds them together)',
      _rl.REV_KEY == REV_KEY, (_rl.REV_KEY, REV_KEY))

print(f'{PASS} passed, {len(FAIL)} failed')
for f in FAIL:
    print('FAIL: ' + f)
sys.exit(1 if FAIL else 0)
