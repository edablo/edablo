// SPDX-License-Identifier: AGPL-3.0-or-later
// test_config_panel_boundary.cjs — T1433
//
// The claim under test: a render crash inside a SETUP PANEL costs the designer
// that panel, not the whole page. Widgets on the canvas have been isolated since
// T61; the panels that configure them were not, so one `undefined.map` in any
// config chapter reached the root boundary in main.jsx and replaced the entire
// Designer with a Reload card — with unsaved layout work behind it.
//
// What this pins is the MECHANISM, not the four mount sites the audit listed.
// The protection lives at the doors: each inner panel is imported by its own
// door module and nowhere else, so a mount site added later cannot forget the
// boundary — there is no unguarded component left to reach for. Assert on the
// mount sites instead and the test passes on the day someone adds a fifth one
// without a wrapper, which is the only day it would have mattered.
//
// TWO doors, not one, and that is load-bearing: the first draft used a single
// module importing all three panels, which handed RecordLayoutDesigner an import
// edge to WidgetConfigPanel and closed a 7-hop cycle through widgets/viewTypes.js
// (check_import_cycles caught it). Assertion 4 keeps them apart.
//
// Run: node frontend/scripts/test_config_panel_boundary.cjs
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
// door module -> the inner panels it alone may import (by module basename)
const DOORS = {
  'components/GuardedConfigPanel.jsx': ['WidgetConfigPanel'],
  'components/GuardedRecordInspectors.jsx': ['WidgetInspector', 'SectionInspector'],
};
const rel = (f) => path.relative(SRC, f).split(path.sep).join('/');

let pass = 0;
const fails = [];
function ok(cond, what) { if (cond) pass++; else fails.push(what); }

function walk(dir, out = []) {
  for (const n of fs.readdirSync(dir)) {
    const p = path.join(dir, n);
    if (fs.statSync(p).isDirectory()) { if (n !== 'node_modules') walk(p, out); }
    else if (n.endsWith('.jsx') || n.endsWith('.js')) out.push(p);
  }
  return out;
}

const files = walk(SRC);
ok(files.length > 100, `walked the source tree (found ${files.length} modules)`);

// ── 1. every door exists, imports its panels, and guards each one
for (const [door, inners] of Object.entries(DOORS)) {
  const dp = path.join(SRC, door);
  if (!fs.existsSync(dp)) { fails.push(`${door} exists`); continue; }
  pass++;
  const src = fs.readFileSync(dp, 'utf8');
  ok(/import\s*\{\s*guardPanel\s*\}\s*from\s*'\.\/WidgetErrorBoundary'/.test(src), `${door} imports guardPanel`);
  for (const leaf of inners) {
    ok(new RegExp(`import\\s+${leaf}\\s+from\\s+'[^']*${leaf}'`).test(src), `${door} imports ${leaf}`);
    ok(new RegExp(`guardPanel\\(\\s*\\n?\\s*${leaf},`).test(src), `${door} passes ${leaf} through guardPanel()`);
  }
}

// ── 2. THE point: nobody outside its own door imports an inner panel
for (const [door, inners] of Object.entries(DOORS)) {
  for (const leaf of inners) {
    const offenders = files.filter((f) => {
      if (rel(f) === door) return false;
      return new RegExp(`from\\s+'[^']*(?:^|/)${leaf}'`, 'm').test(fs.readFileSync(f, 'utf8'));
    }).map(rel);
    ok(offenders.length === 0,
       `${leaf} is imported only by ${door}` + (offenders.length ? ` — mounted bare in: ${offenders.join(', ')}` : ''));
  }
}

// ── 3. guardPanel builds the guarded type ONCE, at module level. Called from
// inside a render it would hand React a new component type every pass, remount
// the panel, and drop the chapter the designer was in.
const eb = fs.readFileSync(path.join(SRC, 'components', 'WidgetErrorBoundary.jsx'), 'utf8');
ok(/export function guardPanel\(/.test(eb), 'guardPanel lives next to the boundary it applies');
ok(/variant="panel"/.test(eb), 'guardPanel asks for the panel-shaped fallback');
for (const door of Object.keys(DOORS)) {
  const src = fs.readFileSync(path.join(SRC, door), 'utf8');
  const inFunction = /(?:function\s+\w+\s*\([^)]*\)\s*\{|=>\s*\{)[\s\S]*?guardPanel\(/.test(src);
  ok(!inFunction, `${door} calls guardPanel() at module level, not inside a render`);
}

// ── 3b. the door's read() names props the inner panel actually takes. These are
// the panel's identity and its way out, and a rename on the other side breaks
// them SILENTLY: the panel keeps working, and only the fallback -- the thing
// nobody sees until the day it matters -- loses its Close button and its tag.
const READ_PROPS = {
  'components/GuardedConfigPanel.jsx': { 'components/WidgetConfigPanel.jsx': ['widgetId', 'onClose'] },
  'components/GuardedRecordInspectors.jsx': {
    'components/recordDesigner/WidgetInspector.jsx': ['setupId', 'setSetupId'],
    'components/recordDesigner/SectionInspector.jsx': ['setupSectionId', 'setSetupSectionId'],
  },
};
for (const [door, panels] of Object.entries(READ_PROPS)) {
  const doorSrc = fs.readFileSync(path.join(SRC, door), 'utf8');
  for (const [panel, props] of Object.entries(panels)) {
    const src = fs.readFileSync(path.join(SRC, panel), 'utf8');
    // the destructured parameter list of the component's own definition
    // Brace-MATCH the parameter object: a naive indexOf('}') stops at the first
    // default value (`config={}`, `schemaMap = {}`) and reads a parameter list
    // three names long. First draft did that and reported two live props missing.
    const at = src.indexOf('export default function');
    const open = src.indexOf('{', at);
    let depth = 0, end = open;
    for (let i = open; i < src.length; i++) {
      if (src[i] === '{') depth++;
      else if (src[i] === '}' && --depth === 0) { end = i; break; }
    }
    const params = src.slice(open, end + 1);
    for (const prop of props) {
      ok(new RegExp(`\\bp\\.${prop}\\b`).test(doorSrc), `${door} reads p.${prop}`);
      ok(new RegExp(`\\b${prop}\\b`).test(params), `${panel} still takes a \`${prop}\` prop`);
    }
  }
}

// ── 4. the doors stay apart: one module importing every panel closes the T791
// cycle through widgets/viewTypes.js.
const cfgDoor = fs.readFileSync(path.join(SRC, 'components/GuardedConfigPanel.jsx'), 'utf8');
const recDoor = fs.readFileSync(path.join(SRC, 'components/GuardedRecordInspectors.jsx'), 'utf8');
// Imports only — both files NAME the other door in their comments, on purpose:
// each says why the split exists. Prose is not an import edge.
const importsOf = (src) => (src.match(/^import[\s\S]*?from\s*'[^']*';/gm) || []).join('\n');
ok(!/WidgetInspector|SectionInspector/.test(importsOf(cfgDoor)), 'the config-panel door does not import the record inspectors');
ok(!/WidgetConfigPanel/.test(importsOf(recDoor)), 'the record-inspector door does not import WidgetConfigPanel');

// ── 5. the panel fallback is not the cell fallback wearing a different label.
// A setup panel is a sibling of the page, so `position:absolute; inset:0` would
// stretch the card across everything — the failure mode the boundary exists to
// prevent. It must also offer a way out: wrapping from outside removes the
// SetupWindow shell, close button included.
// Search for the branch's end FROM the branch, not from the top of the file:
// guardPanel() above it also contains a 4-space `return (`, so an indexOf from 0
// lands before the slice even starts and every assertion below reads an empty
// string — five silent passes. (First draft did exactly that.)
const _vIdx = eb.indexOf("this.props.variant === 'panel'");
const panelBody = eb.slice(_vIdx, eb.indexOf('\n    return (', _vIdx));
ok(panelBody.length > 200, 'boundary branches on variant');
ok(/position:\s*'fixed'/.test(panelBody), 'panel fallback is position:fixed, not absolute-inset');
ok(!/inset:\s*0/.test(panelBody), 'panel fallback does not use inset:0');
ok(/>\s*Close\s*</.test(panelBody), 'panel fallback offers Close');
ok(/>\s*Retry\s*</.test(panelBody), 'panel fallback offers Retry');
// The default (cell) fallback must be untouched by T1433 — T61's contract.
ok(/position:\s*'absolute',\s*inset:\s*0/.test(eb), 'the cell fallback still fills its cell (T61 unchanged)');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
