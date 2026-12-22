#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1755 S4: the Operator's view vocabulary is a MIRROR, so make it provable.

backend/operator_schema.py constrains what the model may answer about a view --
`sort`, `group` and `columns`. The CLIENT is what applies that answer, and the
client already had its own spelling long before this ticket:
frontend/src/components/table/useTableViewExport.js builds `sort` and `groupBy`
as [{fieldId, desc}] and columns as [{fieldId, ...}] for export and PDF.

If the two spellings drift, nothing raises. The client applies the keys it
recognises and ignores the rest, so a sort the model asked for silently does
not happen and the user gets a view that is almost what they wanted -- the
exact failure shape T1021 wrote its operator mirror for ("the NL filter emits a
row the builder cannot show as what it means"), one vocabulary later.

Two directions, both checked, because they fail differently:
  * a key in the SCHEMA that the client does not read  -> the model is taught to
    say something nobody applies;
  * a key the client READS that the schema forbids     -> the model may never
    ask for a view the product supports.

Pure stdlib -- no FastAPI, no node. The schema is read with `ast` (importing
backend.operator_schema pulls router_ai_nlfilter and its relative imports), the
JS with a small reader over the literal it is required to keep plain.

Run: python3 backend/scripts/test_operator_vocab_mirror.py   (exit 0 = passed).
"""
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = os.path.join(ROOT, "backend", "operator_schema.py")
JS = os.path.join(ROOT, "frontend", "src", "components", "table", "useTableViewExport.js")

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


def schema_props():
    """OPERATOR_SCHEMA out of operator_schema.py, without importing it."""
    tree = ast.parse(open(PY, encoding="utf-8").read(), filename=PY)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, "id", None) == "OPERATOR_SCHEMA" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("OPERATOR_SCHEMA not found in %s -- did it move or become computed?" % PY)


def item_keys(schema, name):
    """The per-entry keys the schema allows for a list-valued property."""
    prop = (schema.get("properties") or {}).get(name) or {}
    items = prop.get("items") or {}
    return set((items.get("properties") or {}))


SCHEMA = schema_props()
js = open(JS, encoding="utf-8").read()

check('the schema parsed to something (a vacuous mirror passes everything)',
      bool(SCHEMA.get("properties")))

# ---- what the CLIENT spells -------------------------------------------------
# These two lines are the client's definition of the shapes; read them rather
# than restating them, so a rename over there fails HERE instead of silently.
m_sort = re.search(r"const sort = \(sorting \|\| \[\]\)\.map\(s => \((\{[^}]*\})\)\)", js)
m_group = re.search(r"const groupBy = \(activeGrouping \|\| \[\]\)\.map\(g => \((\{[^}]*\})\)\)", js)
check('found the client sort shape', bool(m_sort))
check('found the client groupBy shape', bool(m_group))
if not (m_sort and m_group):
    print('\n  useTableViewExport.js no longer spells sort/groupBy where this test looks.')
    print('  That is the drift this file exists to catch -- update the reader AND check')
    print('  the schema still matches, do not just relax the regex.')
    sys.exit(1)

client_sort = set(re.findall(r"(\w+):", m_sort.group(1)))
client_group = set(re.findall(r"(\w+):", m_group.group(1)))
check('client sort is keyed fieldId + desc', client_sort == {"fieldId", "desc"})
check('client grouping is keyed fieldId + desc', client_group == {"fieldId", "desc"})

# ---- the mirror proper ------------------------------------------------------
for name, client in (("sort", client_sort), ("group", client_group)):
    schema_keys = item_keys(SCHEMA, name)
    check('%-7s: schema keys == client keys' % name, schema_keys == client)
    for extra in sorted(schema_keys - client):
        print('      TAUGHT-BUT-IGNORED: the model may return %r in %s; the client never reads it'
              % (extra, name))
    for missing in sorted(client - schema_keys):
        print('      UNREACHABLE: the client applies %r in %s; the schema forbids the model asking'
              % (missing, name))

cols = item_keys(SCHEMA, "columns")
check('columns are keyed by fieldId', cols == {"fieldId"})
check('the client builds its columns on fieldId too', 'fieldId: c.id' in js)

# ---- the properties themselves ---------------------------------------------
props = set(SCHEMA.get("properties") or {})
check('the answer covers exactly where/sort/group/columns/explanation',
      props == {"where", "sort", "group", "columns", "explanation"})
check('explanation is REQUIRED -- a view nobody can read back cannot be checked',
      "explanation" in (SCHEMA.get("required") or []))
check('the schema refuses keys it does not name',
      SCHEMA.get("additionalProperties") is False)
for name in ("sort", "group", "columns"):
    prop = SCHEMA["properties"][name]
    check('%-7s: entries refuse unknown keys' % name,
          (prop.get("items") or {}).get("additionalProperties") is False)
    check('%-7s: fieldId is required on every entry' % name,
          "fieldId" in ((prop.get("items") or {}).get("required") or []))

# `desc` must be a BOOLEAN, not a string: "false" is truthy in JS, so a string
# here reverses a sort the moment the model quotes it.
for name in ("sort", "group"):
    t = (((SCHEMA["properties"][name].get("items") or {}).get("properties") or {})
         .get("desc") or {}).get("type")
    check('%-7s: desc is typed boolean (a quoted "false" sorts the wrong way)' % name,
          t == "boolean")

print()
if FAILS:
    print('FAILED %d:' % len(FAILS))
    for f in FAILS:
        print('  - ' + f)
    print()
    print('  The Operator vocabulary and the client that applies it have drifted.')
    print('  Edit BOTH in the same commit -- a sort the client cannot read is a')
    print('  sort that silently does not happen.')
    sys.exit(1)
print('operator vocabulary mirror OK (%d properties, sort/group/columns aligned with the client)'
      % len(props))
