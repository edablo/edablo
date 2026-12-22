#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_ai_article_suggest.py
# T74 -- AI-assisted linked-record suggest: locks down the pure matching layer
# of router_ai_article (normalization, parameter parsing, exact/score logic,
# haystack flattening, LLM-JSON parsing). DB-free and LLM-free: these are the
# functions a wrong tweak would silently break (an exact match regressing to a
# paid LLM call, or a false "exact" hiding better candidates). Run from repo
# root:
#   python3 backend/scripts/test_ai_article_suggest.py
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

from backend.router_ai_article import (           # noqa: E402
    _cell_text, _norm, _fmt_num, parse_query, score_row,
)

# T1753 S2: _parse_suggest_json was one of five copies of the same parser and is
# gone; the checks below are unchanged and now exercise the shared one.
from backend.ai_output import parse_json   # noqa: E402


def _parse_suggest_json(text):
    return parse_json(text, default={})

FAILS = []


def check(name, cond):
    print(('PASS  ' if cond else 'FAIL  ') + name)
    if not cond:
        FAILS.append(name)


# ---- _norm -------------------------------------------------------------------
check('norm unifies x / times-sign / spacing',
      _norm('M6 \u00d7 40') == 'm6x40' and _norm('m6 X 40') == 'm6x40'
      and _norm('M6x40') == 'm6x40')
check('norm strips Polish diacritics incl. l-stroke',
      _norm('\u015aruba z \u0142bem, d\u0142ugo\u015b\u0107') == 'sruba z lbem, dlugosc')
check('norm decimal comma only between digits',
      _norm('M2,5x10') == 'm2.5x10' and _norm('stal, ocynk') == 'stal, ocynk')

# ---- _cell_text (jsonb array-formula shapes) ----------------------------------
check('cell_text flattens link/array-formula jsonb',
      _cell_text([{'id': 1, 'value': '#1 | Ocynk | M20x65'}]) == '#1 | Ocynk | M20x65')
check('cell_text joins multi-element arrays',
      _cell_text([{'value': 'A'}, {'value': 'B'}]) == 'A B')
check('cell_text scalars and None',
      _cell_text(None) == '' and _cell_text('x') == 'x' and _cell_text(5) == '5')

# ---- parse_query ---------------------------------------------------------------
p = parse_query('M6x40')
check('parse M6x40', p['thread'] == 6 and p['length'] == 40
      and p['tokens'] == [] and p['nums'] == [])
p = parse_query('M6 d\u0142ugo\u015b\u0107 40 stal nierdzewna')
check('parse thread + Polish length keyword + tokens',
      p['thread'] == 6 and p['length'] == 40
      and p['tokens'] == ['stal', 'nierdzewna'])
p = parse_query('M6 40 stal')
check('parse bare number promoted to length',
      p['thread'] == 6 and p['length'] == 40 and p['nums'] == []
      and p['tokens'] == ['stal'])
p = parse_query('\u015bruba m8 iso 4017')
check('parse keeps implausible bare number out of length (ISO norm)',
      p['thread'] == 8 and p['length'] is None and p['nums'] == [4017]
      and p['tokens'] == ['sruba', 'iso'])
p = parse_query('podk\u0142adka 8')
check('parse no-thread query degrades to tokens+nums',
      p['thread'] is None and p['tokens'] == ['podkladka'] and p['nums'] == [8])
p = parse_query('M2,5x10')
check('parse decimal-comma thread', p['thread'] == 2.5 and p['length'] == 10)

# ---- score_row -----------------------------------------------------------------
HAY26 = _norm('#26 | Ocynk | M6x20 | ISO-4017 | \u015aruba z \u0142bem sze\u015bciok\u0105tnym')
HAY27 = _norm('#27 | Nierdzewna | M6x30 | ISO-7380 | \u015aruba z \u0142bem kulistym')
HAY1 = _norm('#1 | Ocynk | M20x65 | ISO-4017 | \u015aruba z \u0142bem sze\u015bciok\u0105tnym')

ex, _ = score_row(HAY26, parse_query('m6x20 ocynk'))
check('exact: thread+length+material all present', ex is True)
ex, _ = score_row(HAY26, parse_query('m6 ocynk'))
check('exact: thread-only query matches m6x20 row', ex is True)
ex, s26 = score_row(HAY26, parse_query('M6 40 stal'))
_, s27 = score_row(HAY27, parse_query('M6 40 stal'))
check('partial: M6x40 request is not exact on m6x20/m6x30 rows', ex is False)
check('closer length ranks higher (m6x30 over m6x20 for target 40)', s27 > s26 > 0)
ex, s1 = score_row(HAY1, parse_query('m2'))
check('no false thread hit: m2 never matches M20 rows', ex is False and s1 == 0)
ex, _ = score_row(HAY26, parse_query('iso 4017'))
check('norm-number query hits ISO-4017 as standalone number', ex is True)
ex, _ = score_row(HAY26, parse_query('sruba m6x20'))
check('diacritics-free token matches diacritic label', ex is True)

# ---- _parse_suggest_json --------------------------------------------------------
check('json: clean', _parse_suggest_json('{"suggestions":[]}') == {'suggestions': []})
check('json: fenced',
      _parse_suggest_json('```json\n{"suggestions":[{"id":3,"reason":"r"}]}\n```')
      == {'suggestions': [{'id': 3, 'reason': 'r'}]})
check('json: embedded slice',
      _parse_suggest_json('Sure! {"suggestions":[{"id":7,"reason":"x"}]} hope it helps')
      == {'suggestions': [{'id': 7, 'reason': 'x'}]})
check('json: garbage -> {}', _parse_suggest_json('total nonsense') == {})

# ---- fmt ------------------------------------------------------------------------
check('fmt_num trims trailing zero', _fmt_num(6.0) == '6' and _fmt_num(2.5) == '2.5')

print()
if FAILS:
    print('FAILED: %d -> %s' % (len(FAILS), ', '.join(FAILS)))
    sys.exit(1)
print('ALL OK (%s)' % os.path.basename(__file__))
