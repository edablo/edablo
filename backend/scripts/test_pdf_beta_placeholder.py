#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_beta_placeholder.py -- T1414: a beta widget's sheet
names the REAL cause. Before this, a beta widget never mounted, so it published no
print state, and the printer fell back to its own "no state" rule -- true sentences
pointing at the wrong culprit ("this view was not open", "the clock was not on
screen"). They sent the reader after a user who forgot to open something, when the
cause was a widget gated off this channel.

The two assertions that matter are the ones that SEPARATE those cases: a beta
widget and a stateless instrument now both end in a placeholder, and only one of
them is what this ticket fixed. Pure python, no network, no browser.
    python3 backend/scripts/test_pdf_beta_placeholder.py
"""
import os, sys
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from backend.pdf_render import _render_widget
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_pdf_beta_placeholder", e)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

W = lambda wid, wtype: {'id': wid, 'type': wtype, 'config': {}}
beta = lambda label: {'kind': 'beta', 'label': label}

# 1. A beta widget on the VIEW path (map is beta and goes through _render_view).
html = _render_widget(W('w1', 'map'), {'w1': beta('Route map')}, None, 'p1')
ok("beta view says beta", 'beta' in html.lower(), html[:160])
ok("beta view names the widget", 'Route map' in html, html[:160])
ok("beta view does NOT blame the user for not opening it",
   'was not planned' not in html and 'was not open' not in html, html[:160])

# 2. A beta widget on the INSTRUMENT path. The check sits BEFORE the type
# dispatch, so an instrument never reaches its own painter -- deliberate, and the
# reason this assertion exists separately from the one above.
html_i = _render_widget(W('w2', 'timer'), {'w2': beta('Timer')}, None, 'p1')
ok("beta instrument says beta", 'beta' in html_i.lower(), html_i[:160])
ok("beta instrument names the widget", 'Timer' in html_i, html_i[:160])
ok("beta instrument does NOT say the clock was off screen",
   'not on screen' not in html_i, html_i[:160])

# 3. THE SEPARATION. A widget with NO state keeps its own message -- if this ever
# starts saying "beta", the guard has stopped discriminating and every unopened
# widget would be blamed on a release channel it has nothing to do with.
html_none = _render_widget(W('w3', 'map'), {}, None, 'p1')
ok("no-state view keeps its own cause", 'beta' not in html_none.lower(), html_none[:160])
ok("no-state view still explains itself", 'Not printed' in html_none, html_none[:160])

# 4. A beta label is escaped like any other user-supplied string.
html_x = _render_widget(W('w4', 'map'), {'w4': beta('<script>x</script>')}, None, 'p1')
ok("beta label is escaped", '<script>' not in html_x, html_x[:160])

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
