#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_pdf_calculator.py -- T1399: the printed Calculator.

The widget saves nothing, so paper cannot be checked against a table. What it CAN
be checked against is the screen's own contract: the print state carries only the
viewer's typed inputs, and the painter re-runs `router_calc.evaluate` over the
formulas in the widget config. So these assertions are about the two things that
could silently diverge -- the numbers, and the FORMAT they are printed in.

Run: python3 backend/scripts/test_pdf_calculator.py   (plain python, no server)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.pdf_instruments import _fmt_input, _fmt_value, _INSTRUMENTS, render_instrument  # noqa: E402

fails = []


def check(name, got, want):
    if got != want:
        fails.append(f"{name}: got {got!r}, want {want!r}")
    print(("PASS  " if got == want else "FAIL  ") + name)


def contains(name, hay, needle, present=True):
    hit = needle in hay
    if hit != present:
        fails.append(f"{name}: {'missing' if present else 'unexpected'} {needle!r}")
    print(("PASS  " if hit == present else "FAIL  ") + name)


# The real northwind widget: a service quote. Kept as the fixture because it is the
# one this ticket was written against, and its chain exercises what matters --
# a select driving if(), and results reading earlier results by label.
WIDGET = {
    'id': 'w_calc', 'type': 'calculator',
    'config': {
        'inputs': [
            {'key': 'godziny', 'label': 'Godziny', 'kind': 'number', 'default': 8},
            {'key': 'stawka', 'label': 'Stawka', 'kind': 'number', 'default': 180},
            {'key': 'tryb', 'label': 'Tryb', 'kind': 'select', 'default': 'Standard'},
            {'key': 'rabat_p', 'label': 'Rabat %', 'kind': 'number', 'default': 0},
        ],
        'outputs': [
            {'key': 'mnoznik', 'label': 'Mnożnik trybu',
             'formula': "if(field('Tryb') = 'Weekend', 2, 1)", 'decimals': 2},
            {'key': 'robocizna', 'label': 'Robocizna',
             'formula': "round(field('Godziny') * field('Stawka') * field('Mnożnik trybu'), 2)",
             'suffix': 'PLN', 'decimals': 2},
            {'key': 'boom', 'label': 'Broken', 'formula': "field('Nie ma takiego')"},
        ],
    },
}


def render(values):
    return render_instrument(WIDGET, 'calculator', {'kind': 'calculator', 'values': values},
                             {'tenant_id': 'northwind'}, 'pg_x')


# 1. The chain is re-run on paper, not trusted from the browser: a later formula
#    reads an earlier result BY LABEL, which only works if the painter feeds
#    results back into the row the way the widget's own endpoint does.
html = render({'Godziny': 8, 'Stawka': 180, 'Tryb': 'Standard', 'Rabat %': 0})
contains('Standard: robocizna 8 x 180 = 1 440,00', html, '1 440,00')
contains('Standard: multiplier printed as 1,00', html, '1,00')

html_wk = render({'Godziny': 8, 'Stawka': 180, 'Tryb': 'Weekend', 'Rabat %': 0})
contains('Weekend: the select drives if() -> 2 880,00', html_wk, '2 880,00')
contains('Weekend: multiplier 2,00', html_wk, '2,00')

# 2. The suffix and the grouping are the SCREEN's, not invented here.
contains('suffix from config reaches paper', html, 'PLN')

# 3. A formula the evaluator rejects prints its error, and does not take the
#    sheet down with it -- the screen shows the error next to that one row.
contains('a broken formula prints its error', html, 'Unknown field')
contains('...and the good rows still print', html, '1 440,00')

# 4. The formula text itself is on the sheet: the ticket asks for "inputs,
#    formulas and results", so the paper is a document, not just an answer.
contains('the formula is printed', html, "round(field(&#x27;Godziny&#x27;)")

# 5. An input added to the config after the viewer opened the page is missing
#    from the state. It must fall back to its DESIGNER DEFAULT, not drop out of
#    the row -- dropping it turns every formula that reads it into "Unknown
#    field", i.e. one stale tab would blank the whole sheet.
html_partial = render({'Tryb': 'Standard'})
contains('missing input falls back to its default', html_partial, '1 440,00')
contains('...so no formula reports it as unknown', html_partial, 'Unknown field: Godziny', present=False)

# 6. No state at all is a PLACEHOLDER, never a sheet of designer defaults
#    (the maintainer, 2026-09-04: paper shows what is on screen; no screen, no numbers).
none_html = render_instrument(WIDGET, 'calculator', {}, {'tenant_id': 'northwind'}, 'pg_x')
contains('no print state -> placeholder', none_html, 'Not printed')
contains('...and no numbers leak into it', none_html, '1 440,00', present=False)

# 7. A widget type nobody has taught to print still gets the T1342 placeholder,
#    which is the behaviour the dispatch tail used to provide directly.
unknown = render_instrument({'id': 'w', 'type': 'nosuch'}, 'nosuch', {}, {'tenant_id': 'northwind'}, 'pg_x')
# _unsupported_placeholder title-cases the type, so assert on what it really writes.
contains('unknown widget keeps the unsupported placeholder', unknown, 'Not printed')
contains('...and it names the type', unknown, 'Nosuch')

# 8. Formatting mirrors the widget's fmtResult, including its defaults.
check('whole number -> 0 decimals', _fmt_value(1440, {}), '1 440')
check('fraction -> 2 decimals', _fmt_value(1440.5, {}), '1 440,50')
check('explicit decimals win', _fmt_value(1440, {'decimals': 2}), '1 440,00')
check('chosen number format (T2396)', _fmt_value(2016, {'decimals': 2, 'separator': 'COMMA_PERIOD'}), '2,016.00')
check('no thousands sign when asked', _fmt_value(2016, {'decimals': 0, 'separator': ''}), '2016')
check('affixes wrap the number', _fmt_value(12, {'prefix': '~', 'suffix': 'PLN', 'decimals': 0}), '~ 12 PLN')
check('text result stays text', _fmt_value('Weekend', {}), 'Weekend')
check('empty result is an em dash', _fmt_value(None, {}), '—')
check('input prints as typed, not grouped', _fmt_input(2.5), '2.5')
check('whole input loses its .0', _fmt_input(180.0), '180')

# 9. The registry is the seam the other print tickets extend.
check('calculator is registered', 'calculator' in _INSTRUMENTS, True)
check('and it declares that it needs state', _INSTRUMENTS['calculator'].needs_state, True)

print()
if fails:
    print(f"FAIL: {len(fails)} problem(s)")
    for f in fails:
        print('  - ' + f)
    sys.exit(1)
print('PASS: printed calculator matches the screen contract')
