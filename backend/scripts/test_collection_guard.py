#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_collection_guard: an emptying envelope write needs explicit consent.

Guards the fix from T897. The bug it locks down: PUT /api/record-layouts/{id}
replaces the WHOLE {layouts:[...]} envelope, so it carries no evidence of INTENT
-- "the designer deleted the last layout" and "the client derived [] from a read
that failed" arrive byte-identical. On 2026-08-06 the second one turned a 196 KB
record layout into {"layouts": []} 1.3 seconds after a sub-second 401 on the
designer's autosave GET, and nothing in the stack said no.

The asymmetry that justifies a guard at all: emptying is rare and always
deliberate, while an accidental empty destroys everything and the panel offers
no undo. So the deliberate case pays one flag (?allowEmpty=1) and the accidental
case gets a 409 instead of a wipe.

Pure stdlib + tempfile: no registry, no DB, no tenant data root, runs anywhere.

    python3 backend/scripts/test_collection_guard.py
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.atomic_json import (   # noqa: E402
    CollectionEmptied, guard_collection_not_emptied, write_json_atomic,
)

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append("%s: got %r, want %r" % (label, got, want))


def raises(label, **kw):
    """True when the guard refused."""
    try:
        guard_collection_not_emptied(**kw)
        return False
    except CollectionEmptied:
        return True


d = tempfile.mkdtemp(prefix='t897-')
path = os.path.join(d, '859.json')

# The stored state: one real layout, the shape the incident destroyed.
write_json_atomic(path, {'layouts': [{'layoutId': 'rl_default', 'sections': [1, 2, 3]}]},
                  ensure_ascii=False, indent=2)

# 1. the incident itself -- empty over non-empty, no consent -> refused
check("empty over non-empty is refused",
      raises("wipe", path=path, key='layouts', new_cfg={'layouts': []}), True)

# 2. the same write WITH consent goes through (deleting the last layout is legal)
check("allow_empty lets a real delete through",
      raises("consented", path=path, key='layouts', new_cfg={'layouts': []}, allow_empty=True), False)

# 3. an ordinary edit is never touched -- this is a guard, not a diff check
check("non-empty over non-empty passes",
      raises("edit", path=path, key='layouts', new_cfg={'layouts': [{'layoutId': 'rl_default'}]}), False)

# 4. nothing stored yet -> nothing to lose (a first save of an empty collection
#    must not 409, or a fresh table could never be written at all)
check("empty over a missing file passes",
      raises("fresh", path=os.path.join(d, 'nope.json'), key='layouts', new_cfg={'layouts': []}), False)

# 5. stored file already empty -> nothing to lose
write_json_atomic(os.path.join(d, 'empty.json'), {'layouts': []})
check("empty over an already-empty file passes",
      raises("noop", path=os.path.join(d, 'empty.json'), key='layouts', new_cfg={'layouts': []}), False)

# 6. a corrupt stored file must not become a 409 wall -- the user would have no
#    way to write over it. Unreadable previous state = nothing provably to lose.
corrupt = os.path.join(d, 'corrupt.json')
with open(corrupt, 'w', encoding='utf-8') as fh:
    fh.write('{"layouts": [')
check("empty over a corrupt file passes",
      raises("corrupt", path=corrupt, key='layouts', new_cfg={'layouts': []}), False)

# 7. the payload key missing entirely is NOT an emptying write (the normalizer
#    owns that shape); the guard only ever fires on an explicit empty list.
check("absent key is not an emptying write",
      raises("absent", path=path, key='layouts', new_cfg={'_v': 1}), False)

# 8. the error carries the count, so the 409 body can tell the user what it saved
try:
    guard_collection_not_emptied(path, 'layouts', {'layouts': []})
    FAILS.append("expected CollectionEmptied")
except CollectionEmptied as exc:
    check("stored_count reported", exc.stored_count, 1)
    check("key reported", exc.key, 'layouts')

# 9. forms use the same guard under a different key
fpath = os.path.join(d, '873.json')
write_json_atomic(fpath, {'forms': [{'formId': 'fm_1'}, {'formId': 'fm_2'}]})
check("forms are guarded too",
      raises("forms", path=fpath, key='forms', new_cfg={'forms': []}), True)

# 10. the guard never writes anything itself
with open(path, encoding='utf-8') as fh:
    check("stored file untouched by the guard", len(json.load(fh)['layouts']), 1)

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_collection_guard: OK")
