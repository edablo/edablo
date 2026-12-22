#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/gen_dxf_font.py -- T1971.

The DXF preview draws text with three.js and helvetiker_regular.typeface.json,
which has 208 glyphs and NOT ONE Polish letter (not even "o-acute"). three.js
substitutes '?' for a missing glyph (FontLoader: glyphs[char] || glyphs['?']),
so a drawing whose text decoded correctly still read "NUMER CZ??CI".

This script ADDS the glyphs helvetiker lacks in U+00A0..U+017F (Latin-1
Supplement + Latin Extended-A: every Polish, Czech, Slovak, German letter, plus
degree, plus-minus, diameter, micro...) from Liberation Sans (SIL OFL 1.1,
metric-compatible with Helvetica/Arial). Existing helvetiker glyphs are kept
byte-for-byte, so ASCII text renders exactly as before.

Scale: helvetiker's units are not Liberation's em/2048 -- the factor is measured
as the median advance-width ratio over the ASCII letters both fonts share.

    python3 backend/scripts/gen_dxf_font.py [--ttf /usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf]
Re-running is idempotent: glyphs added earlier are regenerated, originals untouched.
"""
import argparse
import json
import os
import statistics
import sys

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_JSON = os.path.join(HERE, '..', '..', 'frontend', 'src', 'widgets', 'CadViewer', 'helvetiker_regular.typeface.json')
MARK = 't1971_added_glyphs'


class TypefacePen(BasePen):
    """Glyph outline -> three.js typeface 'o' string (q/b list the END point first)."""
    def __init__(self, glyphset, k):
        super().__init__(glyphset)
        self.k, self.out = k, []

    def _p(self, *pts):
        return ' '.join(f'{round(x * self.k)} {round(y * self.k)}' for x, y in pts)

    def _moveTo(self, p):
        self.out.append('m ' + self._p(p))

    def _lineTo(self, p):
        self.out.append('l ' + self._p(p))

    def _qCurveToOne(self, c, p):
        self.out.append('q ' + self._p(p, c))

    def _curveToOne(self, c1, c2, p):
        self.out.append('b ' + self._p(p, c1, c2))

    def _closePath(self):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--ttf', default='/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf')
    a = ap.parse_args()
    data = json.load(open(FONT_JSON, encoding='utf-8'))
    glyphs = data['glyphs']
    for ch in data.get(MARK, ''):
        glyphs.pop(ch, None)                       # regenerate what we added before
    tt = TTFont(a.ttf)
    cmap, hmtx, gs = tt.getBestCmap(), tt['hmtx'], tt.getGlyphSet()
    upm = tt['head'].unitsPerEm
    ratios = [glyphs[c]['ha'] / hmtx[cmap[ord(c)]][0]
              for c in 'abcdeghkmnopqsuvwxyzABCDEFGHKLMNOPRSUVWXYZ'
              if c in glyphs and ord(c) in cmap and hmtx[cmap[ord(c)]][0]]
    k = statistics.median(ratios)
    added = []
    for cp in range(0xA0, 0x180):
        ch = chr(cp)
        if ch in glyphs or cp not in cmap:
            continue
        name = cmap[cp]
        pen = TypefacePen(gs, k)
        gs[name].draw(pen)
        adv = hmtx[name][0]
        xs = [float(t) for seg in pen.out for t in seg.split()[1::2]] or [0.0]
        glyphs[ch] = {'x_min': min(xs), 'x_max': max(xs), 'ha': round(adv * k), 'o': ' '.join(pen.out) + ' '}
        added.append(ch)
    data[MARK] = ''.join(added)
    data['t1971_added_from'] = f'Liberation Sans Regular (SIL Open Font License 1.1), scale {k:.4f} (unitsPerEm {upm})'
    with open(FONT_JSON, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    print(f'added {len(added)} glyphs, scale {k:.4f}: {"".join(added)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
