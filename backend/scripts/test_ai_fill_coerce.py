#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_fill_coerce.py
# T24/T25 -- AI fill engine coercion layer (router_ai_fill). Pure and DB-free:
# locks down the value contract between the model's JSON and the PATCH shapes
# the panel writes, incl. the T25 additions (multi-select, link_row) where a
# wrong coercion would silently write bad ids. Run from repo root:
#   python3 backend/scripts/test_ai_fill_coerce.py
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
# .env is gitignored -- a worktree checkout (T126) has no copy of its own,
# so fall back to the main edit tree's, same secrets either way.
for envp in (os.path.join(ROOT, '.env'), '/srv/edablo-src/.env'):
    if os.path.exists(envp):
        for line in open(envp):
            line = line.strip()
            if line and not line.startswith('#') and '=' in line:
                k, v = line.split('=', 1)
                os.environ.setdefault(k, v)
        break

from backend.router_ai_fill import (            # noqa: E402
    _fill_coerce, _fill_target_catalog,
    _FILL_LINK_CANDIDATES_CAP,
)
# T1753 S2: _fill_extract_json was one of five copies of the same parser and
# is gone. The checks below are kept AS THEY WERE, pointed at the shared one --
# they are part of the evidence that the move changed no behaviour (the rest
# is in test_ai_output_parity.py, which runs all five originals side by side).
from backend.ai_output import parse_json_object as _fill_extract_json   # noqa: E402

FAILS = []


def check(name, cond):
    print(('PASS ' if cond else 'FAIL ') + name)
    if not cond:
        FAILS.append(name)


# ---- _fill_extract_json ------------------------------------------------------
check('extract: raw json', _fill_extract_json('{"a": 1}') == {"a": 1})
check('extract: fenced json',
      _fill_extract_json('```json\n{"a": 1}\n```') == {"a": 1})
check('extract: prose-wrapped json',
      _fill_extract_json('Sure! {"a": 1} there you go') == {"a": 1})
check('extract: garbage -> {}', _fill_extract_json('nope') == {})
check('extract: non-dict -> {}', _fill_extract_json('[1,2]') == {})

# ---- scalar coercions ----------------------------------------------------------
TXT = {"model": "textfield"}
check('text: passthrough', _fill_coerce(TXT, "FV/2026/001", None) == ("value", "FV/2026/001", "FV/2026/001"))
check('text: empty -> null', _fill_coerce(TXT, "  ", None)[0] == "null")
check('text: None -> null', _fill_coerce(TXT, None, None)[0] == "null")

NUM = {"model": "numberfield"}
check('number: int', _fill_coerce(NUM, "42", None) == ("value", 42, "42"))
check('number: float', _fill_coerce(NUM, 3.5, None) == ("value", 3.5, "3.5"))
check('number: junk -> error', _fill_coerce(NUM, "12 000 PLN", None)[0] == "error")

DATE = {"model": "datefield", "_include_time": False}
check('date: trims time when date-only',
      _fill_coerce(DATE, "2026-05-15T10:00:00", None) == ("value", "2026-05-15", "2026-05-15"))
check('date: bad -> error', _fill_coerce(DATE, "15/05/2026", None)[0] == "error")
DATET = {"model": "datefield", "_include_time": True}
check('datetime: iso kept',
      _fill_coerce(DATET, "2026-05-15T10:00:00", None)[1] == "2026-05-15T10:00:00")

# ---- single-select --------------------------------------------------------------
SS = {"model": "singleselectfield", "options": ["Paid", "Unpaid"]}
check('single: case-insensitive canon + id',
      _fill_coerce(SS, "paid", {"Paid": 7, "Unpaid": 8}) == ("value", {"id": 7}, "Paid"))
check('single: unknown -> error', _fill_coerce(SS, "Overdue", {"Paid": 7})[0] == "error")

# ---- multi-select (T25) ---------------------------------------------------------
MS = {"model": "multipleselectfield", "options": ["Steel", "Alu", "Brass"]}
ms_map = {"Steel": 1, "Alu": 2, "Brass": 3}
st, val, disp = _fill_coerce(MS, ["steel", "Alu", "Steel"], ms_map)
check('multi: labels -> [{id}] deduped', st == "value" and val == [{"id": 1}, {"id": 2}])
check('multi: disp joined', disp == "Steel, Alu")
check('multi: single string wrapped', _fill_coerce(MS, "Brass", ms_map)[1] == [{"id": 3}])
check('multi: empty array -> null', _fill_coerce(MS, [], ms_map)[0] == "null")
check('multi: unknown label -> error', _fill_coerce(MS, ["Steel", "Gold"], ms_map)[0] == "error")

# ---- link_row (T24 S5 guard / T25) ---------------------------------------------
LK = {"model": "linkrowfield"}
lk_map = {"acme sp. z o.o.": 77, "xyz gmbh": 91}
st, val, disp = _fill_coerce(LK, ["ACME Sp. z o.o."], lk_map)
check('link: verbatim label -> [row ids]', st == "value" and val == [77])
check('link: disp keeps model casing', disp == "ACME Sp. z o.o.")
check('link: single string wrapped', _fill_coerce(LK, "XYZ GmbH", lk_map)[1] == [91])
check('link: hallucinated label -> error (never a write)',
      _fill_coerce(LK, ["Nonexistent Corp"], lk_map)[0] == "error")
check('link: empty -> null', _fill_coerce(LK, [], lk_map)[0] == "null")
st, val, _ = _fill_coerce(LK, ["acme sp. z o.o.", "ACME SP. Z O.O."], lk_map)
check('link: dedupe by resolved id', st == "value" and val == [77])

# ---- target catalog (prompt surface) -------------------------------------------
tgt = [
    {"id": "field_1", "title": "Invoice number", "model": "textfield"},
    {"id": "field_2", "title": "Client", "model": "linkrowfield"},
    {"id": "field_3", "title": "Status", "model": "singleselectfield", "options": ["Paid", "Unpaid"]},
]
cat = _fill_target_catalog(
    tgt,
    instructions={"field_1": "the invoice number, e.g. FV/2026/001"},
    link_labels={"field_2": ["Acme", "XYZ"]},
    link_trunc={"field_2": True},
)
check('catalog: instruction folded', 'instruction: the invoice number' in cat)
check('catalog: link candidates listed', 'VERBATIM from: Acme, XYZ' in cat)
check('catalog: truncation note',
      ('truncated to first %d rows' % _FILL_LINK_CANDIDATES_CAP) in cat)
check('catalog: select options listed', 'Paid, Unpaid' in cat)

print()
if FAILS:
    print('FAILED: %d check(s): %s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL OK (%s)' % 'test_ai_fill_coerce')
