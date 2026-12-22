#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_timeline.py -- T1321: the printed timeline is the FRAME the
screen shows. Pure python: rows and the print state are literal, paint is a stub.
Self-skips when the import chain is unavailable (CI without backend deps).
    python3 backend/scripts/test_pdf_timeline.py
"""
import os, re, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_views import _render_timeline
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_timeline", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

R = lambda rid, name, s, e, grp='', pr=None: {'kind': 'data', 'rowid': rid, 'val': {'f_s': s, 'f_e': e, 'f_l': name, 'f_g': grp, 'f_p': pr}, 'chips': {}}
rows = [
    R(6, 'API backend', '2026-08-28', '2026-09-14', 'Build', '40'),
    R(7, 'Frontend shell', '2026-08-30', '2026-09-11', 'Build'),
    R(9, 'Integration tests', '2026-09-12', '2026-09-20', 'Test'),
    R(12, 'Go-live', '2026-09-30', None, 'Launch'),                 # milestone
    R(13, 'Hypercare', '2026-09-30', '2026-10-14', 'Launch'),
    R(15, 'Long: support contract', '2026-05-05', '2027-04-30', 'Launch'),   # clamped both sides
    R(16, 'Bad data', '2026-09-06', '2026-09-03', 'Build'),          # end before start
    R(17, 'Retrospective', '2026-12-17', '2026-12-17', 'Launch'),    # outside the window
    R(14, 'Security review', None, None, 'Test'),                    # unscheduled
    R(18, 'Blank phase', '2026-09-09', '2026-09-10', ''),            # No group
]
tl = {'startFieldId': 'f_s', 'endFieldId': 'f_e', 'labelFieldId': 'f_l', 'groupFieldId': 'f_g', 'rowHeight': 'M', 'progressFieldId': 'f_p',
      'window': {'start': '2026-08-31', 'days': 56, 'zoom': 'week'},
      'axis': [{'label': l, 'widthPct': 12.5} for l in ['31 Aug', '7 Sep', '14 Sep', '21 Sep', '28 Sep', '5 Oct', '12 Oct', '19 Oct']],
      'todayPct': 3.571, 'groups': [{'key': 'Build', 'label': 'Build', 'collapsed': False}, {'key': 'Test', 'label': 'Test', 'collapsed': True},
                                    {'key': 'Launch', 'label': 'Launch', 'collapsed': False}, {'key': '__none__', 'label': 'No group', 'collapsed': False}],
      'edges': [['6', '7'], ['6', '9'], ['7', '9'], ['9', '12']]}
paint = lambda rid, chips: (('#bbf7d0', '#111', None) if rid == 6 else None)

html = _render_timeline(rows, tl, paint=paint)
ok('renders an svg', '<svg' in html)
ok('8 axis tick labels from the screen', html.count('class="tk">') >= 8 and '19 Oct' in html and '31 Aug' in html)
ok('today line drawn at the screen fraction', 'stroke="#dc2626" stroke-width="1"/>' in html and '<circle' in html)
ok('swimlane headers in the screen order', html.index('Build') < html.index('Test') < html.index('Launch') < html.index('No group'))
ok('collapsed group shows its header with count, no bars', '(collapsed)' in html and 'Integration tests' not in html)
ok('milestone is a diamond, label beside it', '<polygon' in html and 'Go-live' in html)
ok('painted bar keeps its screen colour', 'fill="#bbf7d0"' in html)
ok('unpainted bar gets the default slate', 'fill="#94a3b8"' in html)
ok('bad data: red stroke and says so', 'stroke="#dc2626" stroke-width="1"' in html and '(end before start)' in html)
ok('clamped bar has square corners', 'rx="0"' in html)
ok('row outside the window is not drawn', 'Retrospective' not in html)
ok('footer counts unscheduled / outside / collapsed', '1 unscheduled' in html and '1 outside this window' in html and '1 in collapsed groups' in html)
arrows = re.findall(r'<path d="M[^"]+" fill="none" stroke="#6b7280"', html)
ok('arrows: only edges whose both ends are visible (6>7); 9 is collapsed, so 6>9, 7>9, 9>12 are skipped', len(arrows) == 1, len(arrows))
ok('arrow marker defined once', html.count('id="tlarr"') == 1)
ok('progress 40 -> a darker inner rect', 'fill-opacity="0.18"' in html and html.count('fill-opacity="0.18"') == 1)
# legacy state (no window): data span fallback
legacy = _render_timeline(rows, {'startFieldId': 'f_s', 'endFieldId': 'f_e', 'labelFieldId': 'f_l'}, paint=None)
ok('legacy state without a window still renders (data span)', '<svg' in legacy and '2026-05-05' in legacy)
ok('no start field -> placeholder', 'no start field' in _render_timeline(rows, {}, None).lower())
ok('nothing dated -> placeholder', 'No dated' in _render_timeline([R(1, 'x', None, None)], {'startFieldId': 'f_s'}, None))
print(f"\n=== {passed} passed, {failed} failed ===")
sys.exit(1 if failed else 0)
