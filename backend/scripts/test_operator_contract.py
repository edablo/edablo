#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_operator_contract.py
# T1755 S2/S5 -- the Operator endpoint's contract, without a model and without a DB.
# Run from repo root:  python3 backend/scripts/test_operator_contract.py
#
# The checks that matter here are about the PROMPT and the GATE, because those
# are the two things that fail silently. A prompt that stops teaching the
# {{currentUser}} token still answers -- it just answers with somebody's name
# baked into the filter, which works today and breaks the day that filter is run
# by a colleague. A gate narrowed by one edit still answers for owners, which is
# exactly how T1747's Help button spent months rendering for designers and
# returning 403.
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import          # noqa: E402

try:
    from backend.main import app
    from backend import ai_gate
    from backend.router_ai_operator import _operator_system, _identity_block, _current_view_block, OperatorReq
    from backend.operator_schema import OPERATOR_SCHEMA
    from backend.user_tokens import TOKENS
except Exception as e:                                        # pragma: no cover
    skip_import("test_operator_contract", e)

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


FIELDS = [
    {"id": "field_1", "fid": 1, "title": "Due", "uidt": "Date", "model": "datefield",
     "options": [], "lookup_options": [], "link_table_id": None, "link_primary_col": None},
    {"id": "field_2", "fid": 2, "title": "Status", "uidt": "SingleSelect",
     "model": "singleselectfield", "options": ["Open", "Done"], "lookup_options": [],
     "link_table_id": None, "link_primary_col": None},
]

# ---- the route exists -------------------------------------------------------
paths = {getattr(r, "path", "") for r in app.routes}
check('POST /api/ai/operator is registered', "/api/ai/operator" in paths)

# ---- the gate ---------------------------------------------------------------
check('operator is in the AI gate matrix', "operator" in ai_gate.FEATURES)
check('operator is open to every signed-in user (it is FOR end users)',
      ai_gate.FEATURES["operator"] is ai_gate._any_signed_in)
check('an unknown feature still fails closed', ai_gate.ai_allowed({}, "operatorr") is False)

# ---- the prompt -------------------------------------------------------------
blocks = _operator_system("Jobs", FIELDS)
check('the system prompt is split into a cached half and a volatile half', len(blocks) == 2)
stable, volatile = blocks[0]["text"], blocks[1]["text"]
check('the stable half carries the cache breakpoint',
      blocks[0]["cache_control"]["type"] == "ephemeral")
check('today\'s date is in the VOLATILE half', volatile.startswith("Today is"))
check('...and NOT in the cached half (a date in the prefix costs the cache daily)',
      "Today is" not in stable)

check('the prompt lists this table\'s fields', all(f["id"] in stable for f in FIELDS))
check('the prompt teaches sort', '"sort"' in stable)
check('the prompt teaches grouping', '"group"' in stable)
check('the prompt teaches columns', '"columns"' in stable)
check('the prompt still teaches the filter operators (it reuses nl-filter\'s)',
      "operator" in stable and "conditions" in stable)
check('explanation is asked for in the user\'s language',
      "explanation" in stable and "language" in stable.lower())

# THE design decision of this endpoint, pinned: the model is taught the TOKEN,
# and the caller's identity never enters the prompt. See the module header for
# the three reasons; this is the check that keeps them true.
ident = _identity_block()
check('the prompt teaches the {{currentUser}} token', TOKENS[0] in ident)
check('...and says not to guess a name', "do NOT guess" in ident or "not guess" in ident.lower())
check('the token vocabulary is inside the CACHED half', TOKENS[0] in stable)

# A prompt built for two different callers must be byte-identical -- that is
# what makes the cached prefix shared tenant-wide instead of per person, and it
# is only true while no identity is substituted into it.
again = _operator_system("Jobs", FIELDS)[0]["text"]
check('the cached prompt is identical between builds (no per-user substitution)',
      stable == again)
for leak in ("@", "claude@example.com"):
    check('no address-shaped text leaked into the prompt (%r)' % leak,
          leak not in stable.replace("e.g.", ""))

# ---- the current-view block (volatile by definition) ------------------------
req = OperatorReq(tableId=1, query="x", currentFilters="Status = Open",
                  currentSort=[{"fieldId": "field_1", "desc": True}])
blk = _current_view_block(req)
check('the current filters reach the model', "Status = Open" in blk)
check('the current sort reaches the model', "field_1" in blk and "desc" in blk)
check('an empty view contributes nothing',
      _current_view_block(OperatorReq(tableId=1, query="x")) == "")
check('the current view is NOT in the cached half (it changes per request)',
      "Status = Open" not in stable)

# A sort entry that is not a dict must not take the endpoint down -- the client
# sends whatever its state holds.
check('a malformed sort entry does not crash the block builder',
      isinstance(_current_view_block(
          OperatorReq(tableId=1, query="x", currentSort=["field_1", None])), str))

# ---------------------------------------------------------------------------
# T1755 Verify: the schema must be one the API will ACCEPT.
#
# `value` shipped as `{}` -- an empty schema -- and the API refuses that outright:
# "Empty schema ({}) that accepts any JSON value is not supported. Please specify
# a concrete type." Every `mode=view` call died 400 upstream and arrived in the
# panel as "AI could not process that request (400)": the one mode this feature
# exists for never worked on a live build. Nothing caught it, because the OTHER
# mode has no free-form value and kept answering.
#
# So the rule is checked as a CLASS, not as one field. An empty schema is legal
# JSON Schema and reads as "anything", which is exactly why it gets written -- and
# it is rejected wherever it appears, including in a branch added later.
def _empty_schemas(node, path='$'):
    """Every place a schema object is {} -- the shape the API refuses."""
    out = []
    if isinstance(node, dict):
        if not node and path != '$':
            out.append(path)
        for k, v in node.items():
            if k in ('properties', 'items', 'additionalProperties') or isinstance(v, (dict, list)):
                if k == 'properties' and isinstance(v, dict):
                    for pk, pv in v.items():
                        out += _empty_schemas(pv, '%s.%s' % (path, pk))
                elif k == 'items':
                    out += _empty_schemas(v, path + '[]')
                elif isinstance(v, dict) and k not in ('enum',):
                    out += _empty_schemas(v, '%s.%s' % (path, k))
    return out


_empties = _empty_schemas(OPERATOR_SCHEMA)
check('OPERATOR_SCHEMA contains no empty schema -- the API refuses {} outright',
      not _empties)
if _empties:
    print('        empty at: ' + ', '.join(_empties))

_value = (OPERATOR_SCHEMA['properties']['where']['properties']['conditions']
          ['items']['properties']['value'])
check('...and a condition VALUE names concrete types',
      isinstance(_value.get('type'), list) and len(_value['type']) > 1)
check('...including the ID LISTS link_row and multi-select carry (INSTRUKCJA: [1,2,3])',
      'array' in (_value.get('type') or []))
# A type LIST is understood by ai_output.validate; anyOf is NOT (its header says
# so). Using anyOf here would silently disarm the second belt -- the API would
# still constrain generation, and our own check would stop looking.
check('...as a type LIST, not anyOf -- the shape our own validator can still check',
      'anyOf' not in _value)

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    sys.exit(1)
print('operator endpoint contract OK')
