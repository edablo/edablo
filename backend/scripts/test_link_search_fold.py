#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2421: the link-index search blob is pre-folded in SQL (translate) so the
picker's client fold has little left to do. That is only safe while every
pre-folded letter maps to EXACTLY what the client fold would produce for it,
otherwise a query typed one way stops finding text stored the other way.

Asserts, reading the real sources:
  - _FOLD_FROM / _FOLD_TO in router_links.py have equal length, no duplicates,
    lowercase sources only (translate runs after lower());
  - each pair equals the client fold of that letter: NFD, combining marks
    dropped, the stroke letters mapped by FOLD_MAP in utils/textFold.js;
  - the index SELECT really wraps the blob in translate(lower(...), FROM, TO).
Run: python3 backend/scripts/test_link_search_fold.py   (exit 0 = pass)
"""
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
links = (ROOT / "backend" / "router_links.py").read_text(encoding="utf-8")
fold_js = (ROOT / "frontend" / "src" / "utils" / "textFold.js").read_text(encoding="utf-8")

fails = []
def ok(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  -- " + str(detail)))
    if not cond:
        fails.append(name)

m_from = re.search(r'^_FOLD_FROM = "([^"]*)"', links, re.M)
m_to = re.search(r'^_FOLD_TO = "([^"]*)"', links, re.M)
ok("constants present", bool(m_from and m_to))
if not (m_from and m_to):
    sys.exit(1)
src, dst = m_from.group(1), m_to.group(1)
ok("equal length", len(src) == len(dst), (len(src), len(dst)))
ok("no duplicate source letters", len(set(src)) == len(src))
ok("sources are lowercase", src == src.lower())

# The client's stroke-letter map, read from textFold.js, single-letter targets only
# (translate() cannot emit two letters, so ß/æ/œ stay with the client).
fmap = dict(re.findall(r"'(.)': '([a-z]+)'", fold_js.split("const FOLD_MAP", 1)[1].split("};", 1)[0]))
ok("FOLD_MAP read from textFold.js", "ł" in fmap, fmap)

def client_fold(c):
    c = fmap.get(c, c)
    return "".join(x for x in unicodedata.normalize("NFD", c) if not unicodedata.combining(x)).lower()

bad = [(a, b, client_fold(a)) for a, b in zip(src, dst) if client_fold(a) != b]
ok("every pair equals the client fold of that letter", not bad, bad)
ok("index SELECT folds the blob with translate(lower(...))",
   bool(re.search(r"translate\(lower\(concat_ws\(", links)) and "'{_FOLD_FROM}', '{_FOLD_TO}'" in links)

print(f"\n{'FAIL' if fails else 'PASS'}: link search fold -- {len(fails)} failed")
sys.exit(1 if fails else 0)
