#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_record_buttons_parity.cjs -- T940 (Designer parity).
 *
 * A record's action buttons used to be fetched and rendered only when the
 * viewer was NOT designer-capable (`editMode`). That is a capability gate on a
 * piece of the END-USER render, and it produced the asymmetry the parity epic
 * exists to remove:
 *
 *   - widget action buttons (WidgetActionButtons) render in every mode, but
 *   - the record button strip vanished for a designer -- including where no
 *     designer is on screen at all, because the host forced the read engine
 *     (a linked master-detail pane passes noDesigner, T962).
 *
 * So the designer configured record buttons and could not see them without
 * leaving Designer for View-As, and the master-detail pane showed one set of
 * controls to the designer and another to the user they were designing for.
 *
 * The rule this pins: the strip carries NO mode gate at all. Not `editMode`,
 * and not `isDesign` either -- unlike the pinned header canvas, which the
 * designer replaces with its own header zone, this strip has no counterpart
 * inside the layout designer, so hiding it there subtracts information rather
 * than avoiding a duplicate. The one thing that may hide it is having no
 * buttons configured.
 *
 *   node frontend/scripts/test_record_buttons_parity.cjs
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src', 'components', 'RecordDetailBody.jsx');
const src = fs.readFileSync(SRC, 'utf8');

let failed = 0;
const check = (name, cond, detail) => {
  console.log((cond ? 'PASS  ' : 'FAIL  ') + name + (cond || detail === undefined ? '' : '  => ' + JSON.stringify(detail)));
  if (!cond) failed++;
};

// --- the fetch --------------------------------------------------------------
const fetchIdx = src.indexOf("/api/actions/buttons");
check('the record-buttons fetch is still there', fetchIdx > 0);

// the enclosing useEffect: from the last `useEffect(` before the call to the
// dependency array that closes it.
const effStart = src.lastIndexOf('useEffect(', fetchIdx);
const effEnd = src.indexOf('}, [', fetchIdx);
const eff = src.slice(effStart, src.indexOf('\n', effEnd));
const deps = (eff.match(/\}, \[([^\]]*)\]/) || [, ''])[1].split(',').map(s => s.trim()).filter(Boolean);

check('the fetch carries no mode gate',
  !/if\s*\(\s*(editMode|isDesign)\s*\|\|/.test(eff), eff.split('\n')[1]);
check('it still bails without a page/widget to ask about',
  /if\s*\(\s*!pageId\s*\|\|\s*!widgetId\s*\)/.test(eff), eff.split('\n')[1]);
check('the dependency array is exactly what the effect reads',
  deps.join(',') === 'pageId,widgetId,tableId', deps);

// --- the render -------------------------------------------------------------
check('the strip renders on the button list alone, with no mode gate',
  /\{recordButtons\.length > 0 && \(/.test(src)
  && !/\{!\s*(editMode|isDesign)\s*&&\s*recordButtons\.length/.test(src));

// --- the neighbour that legitimately KEEPS its gate -------------------------
// The pinned header has a replacement on screen in design mode, so it stays
// gated. If someone "unifies" the two, this is where it shows up.
check('the pinned header keeps its own isDesign gate',
  /\{!isDesign && hasContent && \(/.test(src));
check('isDesign still means "the embedded designer owns the screen"',
  /const isDesign = editMode && !!effLayout\?\.layoutId && !noDesigner;/.test(src));

// --- the asymmetry that started this ----------------------------------------
const WAB = path.join(__dirname, '..', 'src', 'components', 'WidgetActionButtons.jsx');
const wab = fs.readFileSync(WAB, 'utf8');
check('widget action buttons carry no mode gate of their own (control)',
  !/\beditMode\b|\bdesignMode\b|canEditInterface/.test(wab));

// --- the namespace the list is read from ------------------------------------
// Second half of the same gap, found by measurement: the strip rendered, and
// stayed empty. GET /api/actions/buttons answered from LIVE whatever the client
// was reading, so a record button added in Designer was invisible until publish
// -- while POST /api/actions/run already honoured a `draft` flag, i.e. the
// server was willing to RUN a button it refused to LIST.
const backend = fs.readFileSync(
  path.join(__dirname, '..', '..', 'backend', 'router_actions.py'), 'utf8');
const listFn = backend.slice(backend.indexOf("@router.get('/api/actions/buttons')"),
                             backend.indexOf('return JSONResponse', backend.indexOf("@router.get('/api/actions/buttons')")));
check('the buttons endpoint takes a draft flag', /def list_record_buttons\([^)]*draft: bool/.test(listFn));
check('it resolves the namespace through interface_namespace (designer-gated)',
  /namespace=interface_namespace\(ctx, bool\(draft\)\)/.test(listFn));
check('the record body asks with the client draft flag',
  /apiGet\(withDraft\('\/api\/actions\/buttons/.test(src));
check('the record body imports withDraft from the one helper',
  /import \{ withDraft \} from '\.\.\/state\/interfaceView';/.test(src));
const drawer = fs.readFileSync(
  path.join(__dirname, '..', 'src', 'components', 'RecordDetailDrawer.jsx'), 'utf8');
check('the drawer (same endpoint, second reader) asks the same way',
  /apiGet\(withDraft\(`\/api\/actions\/buttons/.test(drawer)
  && /import \{ withDraft \} from '\.\.\/state\/interfaceView';/.test(drawer));

// T2726: a linked record of another table must not show buttons the server refuses there
check('both readers name the table of the open record',
  /'&tableId=' \+ encodeURIComponent\(tableId/.test(src) && /&tableId=\$\{encodeURIComponent\(tableId/.test(drawer));

console.log(failed ? `\n${failed} check(s) failed` : '\nall checks passed');
process.exit(failed ? 1 : 0);
