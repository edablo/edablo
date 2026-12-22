#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T752 -- guard against the sidebar palette drifting between frontend and backend.

frontend/src/components/sidebarColors.js is the single source of truth. pdf_render
cannot import it, so `_BG_TINTS` mirrors its `sectionBg` column by hand -- and by
T752 that copy had silently lost 8 of 18 colours, which made those section
backgrounds print white. This script re-compares the two and fails loudly instead.

Both sides are parsed as TEXT (regex for the JS array, ast.literal_eval for the
Python dict), so running it needs no app config, no DB and no PIL -- importing
pdf_render would drag in router_export -> router_baserow -> pg.

    python3 backend/scripts/check_palette_sync.py          # exit 1 on drift
    python3 backend/scripts/check_palette_sync.py --emit   # print the fixed dict
"""
import ast
import re
import sys
from pathlib import Path

import gate_root   # T1561
ROOT = Path(gate_root.root_from_argv(Path(__file__).resolve().parents[2]))
JS = ROOT / 'frontend' / 'src' / 'components' / 'sidebarColors.js'
# T1485: the SECOND mirror this gate guards. The palette above drifted by losing
# colours; this one drifted by keeping a NUMBER that no longer matched, under a
# comment that said it did -- five weeks of chips printed paler than the screen.
# One mirror per file, both compared as text.
CHIP_JS = ROOT / 'frontend' / 'src' / 'utils' / 'chipColors.js'
CHIP_PY = ROOT / 'backend' / 'chip_colors.py'
RATIOS = ('CHIP_DIM_RATIO', 'ROW_BG_DIM_RATIO')
# T954: the THIRD mirror -- the categorical tone, screen and paper.
TONE_JS = ROOT / 'frontend' / 'src' / 'utils' / 'categoricalColors.js'
TONE_PY = ROOT / 'backend' / 'categorical_colors.py'
# T1179: the mirror used to live in pdf_render.py and this path was hard-coded
# to it. The S2 split moved `_BG_TINTS` to pdf_common.py and the gate went hard
# red for EVERY session on EVERY file -- not "palette drift" but "the file I was
# told to read no longer holds it", reported as the same failure. So find the
# module that DEFINES it rather than naming one: a split may move the constant
# again, and the gate should follow it instead of failing on it.
def _mirror_module():
    candidates = sorted((ROOT / 'backend').glob('pdf_*.py'))
    for c in candidates:
        try:
            if re.search(r"^_BG_TINTS\s*=", c.read_text(encoding='utf-8'), re.M):
                return c
        except OSError:
            continue
    return ROOT / 'backend' / 'pdf_render.py'   # nothing found -> report against the historical home


PY = _mirror_module()

# ids that may exist in _BG_TINTS without a matching palette row
ALLOWED_EXTRA = {'none', 'gray'}  # 'none' = no tint; 'gray' = legacy persisted id

_ROW = re.compile(r"\{\s*id:\s*'([a-z]+)'.*?sectionBg:\s*'(#[0-9a-fA-F]{6})'")


def palette_from_js(text):
    body = text.split('export const SIDEBAR_COLORS = [', 1)[-1].split('\n];', 1)[0]
    rows = _ROW.findall(body)
    if not rows:
        sys.exit('FAIL: could not parse any colour row out of sidebarColors.js')
    return dict(rows)


def tints_from_py(text):
    tree = ast.parse(text)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                getattr(t, 'id', None) == '_BG_TINTS' for t in node.targets):
            return ast.literal_eval(node.value)
    sys.exit('FAIL: _BG_TINTS not found in pdf_render.py')


def ratios_from_js(text):
    """Both ratios out of chipColors.js, whether or not they are exported."""
    out = {}
    for name in RATIOS:
        m = re.search(r"(?:export\s+)?const\s+%s\s*=\s*([0-9.]+)" % name, text)
        if m:
            out[name] = float(m.group(1))
    return out


def ratios_from_py(text):
    out = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if getattr(t, 'id', None) in RATIOS:
                    out[t.id] = ast.literal_eval(node.value)
    return out


def tone_problems(js, py):
    """The stored -> drawn table and the series order, compared as data."""
    rows = re.findall(r"\['([a-z]+)',\s*'(#[0-9a-f]{6})',\s*'(#[0-9a-f]{6})'\]", js)
    order = re.search(r"\.\.\.\[([^\]]*)\]\s*\.map\(n => HUES", js)
    brand = re.search(r"BRAND_ORANGE = '(#[0-9a-f]{6})'", js)
    if not rows or not order or not brand:
        return ['cannot read HUES / SERIES_COLORS / BRAND_ORANGE out of categoricalColors.js']
    ns = {}
    exec(compile(py, 'categorical_colors.py', 'exec'), ns)   # our own data module, no imports
    out = []
    if {s: d for _n, s, d in rows} != ns['TONED']:
        out.append('TONED differs from HUES')
    drawn = {n: d for n, _s, d in rows}
    if [brand.group(1)] + [drawn.get(n) for n in re.findall(r"'([a-z]+)'", order.group(1))] != ns['SERIES']:
        out.append('SERIES differs from SERIES_COLORS')
    if set(ns['TONED']) & set(ns['TONED'].values()) or brand.group(1) in ns['TONED']:
        out.append('a drawn colour (or brand orange) is itself mapped, so toning twice would change it')
    return out


def stray_mixes(root):
    """Any OTHER backend file re-implementing the mix. The bug this gate was
    extended for was not a wrong number typed once -- it was a SECOND copy that
    nobody had a reason to look at. One implementation is the invariant; a
    module that merely re-exports or wraps chip_colors is fine."""
    out = []
    for f in sorted((root / 'backend').rglob('*.py')):
        if f.name == 'chip_colors.py':
            continue
        try:
            text = f.read_text(encoding='utf-8')
        except OSError:
            continue
        for m in re.finditer(r"^def (_?mix_white)\(", text, re.M):
            body = text[m.end():m.end() + 600]
            # a delegating wrapper names the shared function; a copy does the maths
            if 'mix_white(' not in body.split('def ', 1)[0] and '255' in body:
                out.append(f"{f.relative_to(root)}:{text[:m.start()].count(chr(10)) + 1}")
    return out


def main():
    pal = palette_from_js(JS.read_text(encoding='utf-8'))
    tints = tints_from_py(PY.read_text(encoding='utf-8'))

    missing = [c for c in pal if c not in tints]
    extra = [c for c in tints if c not in pal and c not in ALLOWED_EXTRA]
    wrong = [(c, pal[c], tints[c]) for c in pal
             if c in tints and (tints[c] or '').lower() != pal[c].lower()]

    if '--emit' in sys.argv:
        print('_BG_TINTS = {')
        print("    'none': None,")
        line = '    '
        for cid, hexv in pal.items():
            piece = f"'{cid}': '{hexv}', "
            if len(line) + len(piece) > 80:
                print(line.rstrip())
                line = '    '
            line += piece
        print(line.rstrip())
        for cid in sorted(ALLOWED_EXTRA - {'none'}):
            if cid in tints:
                print(f"    '{cid}': '{tints[cid]}',  # legacy")
        print('}')
        return 0

    # T1485: ratios + the single-implementation rule, checked alongside the palette
    r_js = ratios_from_js(CHIP_JS.read_text(encoding='utf-8'))
    r_py = ratios_from_py(CHIP_PY.read_text(encoding='utf-8')) if CHIP_PY.exists() else {}
    absent = [n for n in RATIOS if n not in r_js or n not in r_py]
    drifted = [(n, r_js[n], r_py[n]) for n in RATIOS
               if n in r_js and n in r_py and abs(r_js[n] - r_py[n]) > 1e-9]
    strays = stray_mixes(ROOT)
    tones = tone_problems(TONE_JS.read_text(encoding='utf-8'), TONE_PY.read_text(encoding='utf-8'))

    if not (missing or extra or wrong or absent or drifted or strays or tones):
        print(f'check_palette_sync: OK -- {len(pal)} palette colours, _BG_TINTS in sync; '
              f'{len(RATIOS)} chip ratio(s) matched, one mix implementation'
              + gate_root.tag(ROOT))
        return 0

    for t in tones:
        print(f'TONE DRIFT: {t} (categoricalColors.js vs backend/categorical_colors.py)')
    for n in absent:
        print(f'MISSING ratio {n}: js={r_js.get(n, "-")} py={r_py.get(n, "-")} '
              f'(a ratio this gate cannot FIND is a mirror it cannot guard)')
    for n, want, got in drifted:
        print(f'RATIO DRIFT {n}: chipColors.js={want} backend/chip_colors.py={got}')
    for loc in strays:
        print(f'SECOND mix_white implementation: {loc} -- delegate to chip_colors.mix_white')

    for cid in missing:
        print(f'MISSING in _BG_TINTS: {cid} -> {pal[cid]}')
    for cid in extra:
        print(f'STALE in _BG_TINTS (no palette row): {cid}')
    for cid, want, got in wrong:
        print(f'MISMATCH {cid}: sidebarColors={want}  pdf_render={got}')
    print('\nRe-run with --emit to get the corrected dict.')
    return 1


if __name__ == '__main__':
    sys.exit(main())
