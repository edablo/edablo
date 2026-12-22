// SPDX-License-Identifier: AGPL-3.0-or-later
// T2450 (release review of 38da8bdce): nested drill-list panels share the placeholder
// '__linked__'; closing the inner one must not wipe the outer one's host widget.
// Loads the REAL module source. Run: node frontend/scripts/test_host_widget_ctx.cjs
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '../src/state/hostWidgetCtx.js'), 'utf8')
  .replace(/export function /g, 'function ');
// eslint-disable-next-line no-new-func
const m = new Function(`${src}; return { pushHostWidgetCtx, hostWidgetCtxOf };`)();
let fails = 0;
const check = (name, ok, d) => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : ' ' + JSON.stringify(d)}`); if (!ok) fails++; };
const outer = m.pushHostWidgetCtx('__linked__', 'w_outer');
check('outer panel open -> its widget', m.hostWidgetCtxOf('__linked__') === 'w_outer');
const inner = m.pushHostWidgetCtx('__linked__', 'w_inner');
check('inner panel on top -> its widget', m.hostWidgetCtxOf('__linked__') === 'w_inner');
inner();
check('inner closed -> the outer panel keeps its widget', m.hostWidgetCtxOf('__linked__') === 'w_outer');
inner();
check('a second release is harmless', m.hostWidgetCtxOf('__linked__') === 'w_outer');
const a = m.pushHostWidgetCtx('__linked__', 'w_a');
outer();
check('closing the outer first leaves the newer panel in force', m.hostWidgetCtxOf('__linked__') === 'w_a');
a();
check('all closed -> no hint', m.hostWidgetCtxOf('__linked__') === null);
check('no id -> nothing registered', (m.pushHostWidgetCtx('__linked__', null)(), m.hostWidgetCtxOf('__linked__') === null));
console.log(fails ? `FAILED ${fails}` : 'host widget ctx OK');
process.exit(fails ? 1 : 0);
