#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T876 -- guard against the group-by blacklist drifting between frontend and backend.

frontend/src/utils/groupableFields.js is the single source of truth: its
UNGROUPABLE_UIDTS decides which fields the pickers (designer + both runtime ones)
refuse to offer. config_integrity.py cannot import it, so _UNGROUPABLE_MODELS
mirrors the same rule in Baserow MODEL names -- and until T876 that copy had
drifted into a 12-model list that turned perfectly valid group-by rows into
"type_incompatible" tombstones. This script re-compares the two and fails loudly.

The two sides speak different vocabularies (uidt vs Baserow model), so the uidt
set is translated through router_baserow_schema._TYPE_MAP (inverted) plus the
formula sub-types _live_fields() derives per formula_type.

All three files are parsed as TEXT (regex for the JS Set, ast.literal_eval for the
Python dicts/sets), so running this needs no app config, no DB and no imports --
config_integrity would drag in psycopg2, router_baserow_schema the whole FastAPI
app.

    python3 backend/scripts/check_groupable_sync.py          # exit 1 on drift
    python3 backend/scripts/check_groupable_sync.py --emit   # print the fixed set
"""
import ast
import re
import sys
from pathlib import Path

import gate_root   # T1561
ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parents[2]))
JS = ROOT / 'frontend' / 'src' / 'utils' / 'groupableFields.js'
PY = ROOT / 'backend' / 'config_integrity.py'
TYPES = ROOT / 'backend' / 'router_baserow_schema.py'

# uidts with no row in _TYPE_MAP. Formula sub-types are produced by
# _live_fields()/router_baserow_schema from database_formulafield.formula_type,
# so they all resolve back to the one Baserow model. 'ID' is the synthetic row-id
# column and has no Baserow field row at all -- it can never reach the resolver,
# which only validates field_XXXX tokens.
EXTRA_UIDT_MODEL = {
    'Formula': 'formulafield',
    'FormulaNumber': 'formulafield',
    'FormulaDate': 'formulafield',
    'FormulaBoolean': 'formulafield',
    'FormulaText': 'formulafield',
    'ID': None,
}

_JS_SET = re.compile(r"UNGROUPABLE_UIDTS\s*=\s*new Set\(\[(.*?)\]\)", re.S)
_JS_STR = re.compile(r"'([^']+)'")


def uidts_from_js(text):
    m = _JS_SET.search(text)
    if not m:
        sys.exit('FAIL: could not find UNGROUPABLE_UIDTS in groupableFields.js')
    return set(_JS_STR.findall(m.group(1)))


def _assigned(tree, name):
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id == name:
                    return ast.literal_eval(node.value)
    return None


def models_from_py(text):
    got = _assigned(ast.parse(text), '_UNGROUPABLE_MODELS')
    if got is None:
        sys.exit('FAIL: could not find _UNGROUPABLE_MODELS in config_integrity.py')
    return set(got)


def uidt_to_model(text):
    got = _assigned(ast.parse(text), '_TYPE_MAP')
    if not got:
        sys.exit('FAIL: could not find _TYPE_MAP in router_baserow_schema.py')
    out = {uidt: model for model, uidt in got.items()}
    out.update(EXTRA_UIDT_MODEL)
    return out


def expected_models(uidts, mapping):
    unknown = sorted(u for u in uidts if u not in mapping)
    if unknown:
        sys.exit('FAIL: uidt(s) in UNGROUPABLE_UIDTS with no Baserow model mapping: '
                 + ', '.join(unknown) + '\n       add them to EXTRA_UIDT_MODEL if intentional.')
    return {mapping[u] for u in uidts if mapping[u] is not None}


def main():
    uidts = uidts_from_js(JS.read_text(encoding='utf-8'))
    mapping = uidt_to_model(TYPES.read_text(encoding='utf-8'))
    want = expected_models(uidts, mapping)
    have = models_from_py(PY.read_text(encoding='utf-8'))

    if '--emit' in sys.argv:
        print('_UNGROUPABLE_MODELS = {')
        for m in sorted(want):
            print(f'    "{m}",')
        print('}')
        return 0

    missing = want - have          # JS forbids it, backend would call it valid
    extra = have - want            # backend tombstones what the picker offers
    if not missing and not extra:
        print(f'check_groupable_sync: OK -- group-by blacklist in sync ({len(want)} model(s): '
              + ', '.join(sorted(want) or ['<none>']) + ')' + gate_root.tag(ROOT))
        return 0

    print('FAIL: group-by blacklist drift between '
          'frontend/src/utils/groupableFields.js and backend/config_integrity.py')
    if extra:
        print('  backend blocks types the picker offers -> valid group-by rows '
              'become "type_incompatible" tombstones:')
        for m in sorted(extra):
            print(f'    - {m}')
    if missing:
        print('  backend accepts types the picker refuses:')
        for m in sorted(missing):
            print(f'    + {m}')
    print('  fix: python3 backend/scripts/check_groupable_sync.py --emit')
    return 1


if __name__ == '__main__':
    sys.exit(main())
