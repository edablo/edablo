#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_check_bare_handlers.py -- T1407: the gate catches the
T1372 shape (KL-687) and nothing that is fine. Pure python on fixture text.
    python3 backend/scripts/test_check_bare_handlers.py
"""
import os, sys, tempfile
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
import check_bare_handlers as g  # noqa: E402

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

def hits(src):
    with tempfile.NamedTemporaryFile('w', suffix='.jsx', delete=False, encoding='utf-8') as fh:
        fh.write(src); path = fh.name
    try:
        return g.scan(path)
    finally:
        os.unlink(path)

BUG = """
const plan = async (orderIds = null) => { if (!canPlan && !orderIds) return; };
export default function W() {
  return <button type="button" onClick={plan} disabled={!canPlan}>Plan route</button>;
}
"""
h = hits(BUG)
ok('the T1372 shape is a hit: DOM button, fn declared with a non-event first param', len(h) == 1 and h[0][2] == 'plan(orderIds = null)', h)
ok('hit reports the line of the attribute, not of the declaration', h and h[0][0] == 4, h)

ok('arrow at the call site passes', hits(BUG.replace('onClick={plan}', 'onClick={() => plan()}')) == [])
ok('component tag passes (the callee decides what it passes)', hits(BUG.replace('<button type="button"', '<Button')) == [])
ok('member-expression tag passes too', hits(BUG.replace('<button type="button"', '<Ui.Button')) == [])
ok('event-named first param passes', hits(BUG.replace('(orderIds = null)', '(e)')) == [] and hits(BUG.replace('(orderIds = null)', '(clickEvent, extra)')) == [])
ok('destructured first param passes ({ target })', hits(BUG.replace('(orderIds = null)', '({ target })')) == [])
ok('rest param passes', hits(BUG.replace('(orderIds = null)', '(...args)')) == [])
ok('no params passes', hits(BUG.replace('(orderIds = null)', '()')) == [])
ok('single unparenthesised param is a hit', len(hits(BUG.replace('async (orderIds = null) =>', 'orderIds =>'))) == 1)
ok('function declaration is a hit', len(hits(BUG.replace('const plan = async (orderIds = null) =>', 'function plan(orderIds)'))) == 1)
ok('useCallback declaration is a hit', len(hits(BUG.replace('const plan = async (orderIds = null) =>', 'const plan = useCallback((orderIds) =>'))) == 1)
ok('undeclared identifier (prop / setter / import) passes', hits(BUG.replace('const plan = async (orderIds = null) => { if (!canPlan && !orderIds) return; };', 'import { plan } from "./x";')) == [])
ok('marker on the attribute line passes', hits(BUG.replace('disabled={!canPlan}>', 'disabled={!canPlan}>{/* edablo-lint-allow-handler: plan ignores its arg */}')) == [] or
   hits(BUG.replace('onClick={plan}', 'onClick={plan} /* edablo-lint-allow-handler */')) == [])
ok('a commented-out attribute passes', hits(BUG.replace('onClick={plan}', '/* onClick={plan} */')) == [])
ok('attribute inside a nested expression of another tag is not misattributed',
   hits("const go = (id) => id;\nexport default () => <div title={x > 1 ? 'a' : 'b'}><Btn onClick={go} /></div>;") == [])
ok('two DOM handlers, one fine one not -> exactly one hit',
   len(hits("const go = (id) => id; const ev = (e) => e;\nexport default () => <div onClick={ev}><span onMouseDown={go} /></div>;")) == 1)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
