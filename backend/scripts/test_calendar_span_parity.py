#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The printed calendar buckets a run exactly as the screen does (T1811).

WHY THIS FILE AND NOT MORE ASSERTIONS NEXT TO THE CODE: after T1804 the rule
"which days does this event occupy" has TWO implementations -- spans.js::spanKeys
for the screen, pdf_views.py::_span_keys for paper. Two copies of date arithmetic
drift, and on a calendar the drift is SILENT: the printout is not empty and not
broken, it just shows a different week than the screen, and nobody re-reads a
page that looks fine. So the cases live in ONE file, backend/scripts/
calendar_span_cases.json, lifted verbatim from the assertions the screen's test
was written from, and both sides are held to it.

A fixture the JS side does not read yet is half a guard, and that half is the one
this file can own; the other half is one line in frontend/scripts/
test_calendar_spans.cjs and belongs to whoever holds that file.

Run: python3 backend/scripts/test_calendar_span_parity.py   (plain python, no framework).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..'))

from backend.calendar_spans import _span_keys, _span_seg, _MAX_SPAN_DAYS   # noqa: E402
from backend.pdf_views import _render_calendar   # noqa: E402

CASES = os.path.join(HERE, 'calendar_span_cases.json')

PASS, FAIL = [], []


def check(label, got, want):
    if got != want:
        FAIL.append(label)
        print('FAIL  %s\n        got  %r\n        want %r' % (label, got, want))
    else:
        PASS.append(label)


with open(CASES, encoding='utf-8') as fh:
    fx = json.load(fh)

# A sweep is worthless if it swept nothing, and an empty case list reads exactly
# like a passing one (KL-894).
check('the fixture carries cases (found %d)' % len(fx['cases']), len(fx['cases']) >= 15, True)
check('the cap in the fixture matches the cap in the code',
      _MAX_SPAN_DAYS, fx['maxSpanDays'])

for c in fx['cases']:
    check('%s  [%s -> %s]' % (c['why'], c['start'], c['end']),
          _span_keys(c['start'], c['end'], c['clampFrom'], c['clampTo']),
          c['want'])

for c in fx['segCases']:
    w = c['want']
    check('%s  [%s..%s @ %s]' % (c['why'], c['start'], c['end'], c['key']),
          _span_seg(c['start'], c['end'], c['key']),
          (w['multi'], w['first'], w['last']))

cap = fx['_capCase']
check(cap['why'], len(_span_keys(cap['start'], cap['end'])), cap['wantLength'])


# ── the renderer, not just the arithmetic ────────────────────────────────────
# The arithmetic being right is not the same sentence as the printout being
# right: the bug T1811 records was a correct date landing in ONE bucket.
# Count the CHIP, not the string 'cal-e': _cal_ev_vars emits --cal-ev-fs,
# --cal-ev-img, --cal-ev-pad and --cal-ev-h on the wrapper, so a bare substring
# count starts every assertion four too high -- and four is close enough to a
# real answer to look like an off-by-one in the arithmetic. The needle stops at
# 'cal-e' without the closing quote on purpose: a continuation chip carries
# 'cal-e cal-e0l', and a needle ending in '"' silently counted zero of those.
CHIP = '<div class="cal-e'


def _row(rowid, start, end=None):
    v = {'d': start}
    if end is not None:
        v['e'] = end
    return {'kind': 'data', 'rowid': rowid, 'val': v}


# No titleFieldId on purpose: the chip then renders the raw date value instead of
# going through _cell_html, which wants a full row envelope (chips, colours). This
# test is about WHICH BUCKET a row lands in, and a fixture carrying half a render
# pipeline would fail for reasons that have nothing to do with that.
CAL = {'dateFieldId': 'd', 'endFieldId': 'e',
       'cursor': {'y': 2026, 'm': 8}, 'size': 'auto'}          # cursor.m is 0-based -> September

html = _render_calendar([_row(1, '2026-09-14', '2026-09-17')], CAL)
# One run, four days: the chip has to appear four times, once per day cell.
check('a four-day run prints on all four days', html.count(CHIP), 4)

html_pt = _render_calendar([_row(1, '2026-09-14')], CAL)
check('a point event still prints exactly once', html_pt.count(CHIP), 1)

# The regression this ticket exists to stop, stated as its own assertion: with NO
# end field configured the renderer must behave as it did before _span_keys
# existed -- same html, not merely the same count.
no_end = dict(CAL)
no_end.pop('endFieldId')
check('with no end field configured the output is byte-identical to the point path',
      _render_calendar([_row(1, '2026-09-14', '2026-09-17')], no_end),
      _render_calendar([_row(1, '2026-09-14')], no_end))

# Degradation: a reversed pair is bad data, and bad data must not remove a row
# from the page -- the failure mode nobody reports, because nothing looks wrong.
check('an end BEFORE the start still prints the row, once',
      _render_calendar([_row(1, '2026-09-14', '2026-09-10')], CAL).count(CHIP), 1)
check('a run that starts in the previous month still prints its visible tail',
      _render_calendar([_row(1, '2026-08-30', '2026-09-02')], CAL).count(CHIP), 2)
check('a run entirely outside the printed month prints nothing',
      _render_calendar([_row(1, '2026-01-01', '2026-01-09')], CAL).count(CHIP), 0)

# Scale other than month: the client supplies the visible days, and they keep
# deciding what is drawable.
# ── flat edges and the week-row label (the maintainer 2026-09-22) ─────────────────────
# A run reads as ONE run only if the corners that continue are square and the
# label is not repeated in every cell. Both are visible to a reader, so both get
# an assertion rather than a comment.
_four = _render_calendar([_row(1, '2026-09-14', '2026-09-17')], CAL)
# Read the chips' class lists rather than counting substrings: 'cal-e cal-e0l'
# contains 'cal-e' twice over as a substring, so substring arithmetic here
# produces numbers that are wrong in a plausible-looking way.
_cls = re.findall(r'<div class="(cal-e[^"]*)"', _four)
check('a four-day run paints four chips', len(_cls), 4)
check('the opening day continues to the RIGHT only',
      _cls[0], 'cal-e cal-e0r')
check('the two middle days continue on BOTH sides',
      _cls[1:3], ['cal-e cal-e0l cal-e0r', 'cal-e cal-e0l cal-e0r'])
check('the closing day continues from the LEFT only',
      _cls[3], 'cal-e cal-e0l')
check('a point event squares NOTHING -- the shape every calendar prints today',
      re.findall(r'<div class="(cal-e[^"]*)"',
                 _render_calendar([_row(1, '2026-09-14')], CAL)), ['cal-e'])

# 14 Sep 2026 is a Monday, so a run 14->17 sits inside ONE week row: the label is
# written once, at its start, and the three continuation cells carry the bar only.
check('the label is written once per run inside one week row',
      _four.count('2026-09-14'), 1)
# 19 Sep 2026 is a Saturday: this run crosses into the next week row, which
# re-announces it -- otherwise that row's bar arrives unnamed and paper, unlike
# the screen, has no hover to fall back on.
_cross = _render_calendar([_row(1, '2026-09-19', '2026-09-22')], CAL)
check('a run crossing a week boundary re-announces itself on the new row',
      _cross.count('2026-09-19'), 2)

WEEK = {'dateFieldId': 'd', 'endFieldId': 'e', 'scale': 'week',
        'days': ['2026-09-14', '2026-09-15', '2026-09-16', '2026-09-17',
                 '2026-09-18', '2026-09-19', '2026-09-20'], 'size': 'auto'}
check('a run prints on every visible day of a week view',
      _render_calendar([_row(1, '2026-09-15', '2026-09-18')], WEEK).count(CHIP), 4)
check('a run is cut to the visible days, not drawn past them',
      _render_calendar([_row(1, '2026-09-12', '2026-09-30')], WEEK).count(CHIP), 7)

print('\n%d passed, %d failed' % (len(PASS), len(FAIL)))
sys.exit(1 if FAIL else 0)
