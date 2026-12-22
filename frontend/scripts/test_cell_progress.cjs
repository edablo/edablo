// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_cell_progress.cjs -- T2264: a placement's own bar look.
//
// pg_c146c5 stored slot2Fields[0] = {numberDisplay:'progress', barColor:'#22c55e',
// progressMax:100}; nothing read barColor / progressMax there, so the connector cut
// them and the panel ignored them. The maintainer 2026-11-22 (question 2): the FIELD's look
// (field_meta progressStart/End/Max) is the DEFAULT everywhere, a placement's own
// barColor / progressMax OVERRIDES it there and always wins. ONE function decides it,
// utils/progressColor.placementProgress, used by the card cell (MiniatureCard
// withProgress), the record field widget (FieldWidget) and table columns
// (buildColumns). This harness runs the REAL functions, cut out of the sources, and
// checks each caller still goes through placementProgress (no second precedence).
// Pure node, no browser. Run: node frontend/scripts/test_cell_progress.cjs
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
let pass = 0; const fails = [];
const check = (name, cond, detail) => { if (cond) pass++; else fails.push(name + (detail !== undefined ? '  ' + JSON.stringify(detail) : '')); };

// one top-level `export function NAME(...) { ... }` / `function NAME`, by brace count
function cut(file, name) {
  const src = fs.readFileSync(path.join(SRC, file), 'utf8');
  const m = new RegExp('(?:export\\s+)?function\\s+' + name + '\\s*\\(').exec(src);
  if (!m) throw new Error(name + ' not found in ' + file + ' -- the harness reads nothing');
  let i = src.indexOf('{', src.indexOf(')', m.index)), depth = 0;
  for (let j = i; j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}' && --depth === 0) return src.slice(m.index, j + 1).replace(/^export\s+/, '');
  }
  throw new Error('unbalanced ' + name);
}
const pcSrc = fs.readFileSync(path.join(SRC, 'utils/progressColor.js'), 'utf8');
const hexLine = pcSrc.split('\n').find(l => l.startsWith('const _HEX'));
if (!hexLine) throw new Error('_HEX not found in progressColor.js');
const body = [hexLine, cut('utils/progressColor.js', 'isHexColor'),
  cut('utils/progressColor.js', 'resolveProgressMode'), cut('utils/progressColor.js', 'placementProgress'),
  cut('components/MiniatureCard.jsx', 'withProgress'),
  'return { isHexColor, resolveProgressMode, placementProgress, withProgress };'].join('\n');
const { placementProgress, withProgress } = new Function(body)();

const plain = { title: 'Progress', uidt: 'Number' };
const styled = { ...plain, progressStart: '#ef4444', progressEnd: '#3b82f6', progressMax: 50 };

// the stored pg_c146c5 cell renders a green bar to 100 on a field without its own look
const old = { fieldId: 'field_9262', numberDisplay: 'progress', barColor: '#22c55e', progressMax: 100 };
let f = withProgress(plain, old);
check('pg_c146c5 cell -> bar + value (legacy numberDisplay read)', f.progressMode === 'barValue', f);
check('pg_c146c5 cell -> its colour is the bar (both stops)', f.progressStart === '#22c55e' && f.progressEnd === '#22c55e', f);
check('pg_c146c5 cell -> its max is the bar max', f.progressMax === 100, f);

// widget has a colour / max -> the WIDGET wins over the field's own look
f = withProgress(styled, { progressMode: 'bar', barColor: '#22c55e', progressMax: 100 });
check('widget colour wins over the field colours', f.progressStart === '#22c55e' && f.progressEnd === '#22c55e', f);
check('widget max wins over the field max', f.progressMax === 100, f);
// widget without them -> the FIELD's look stays
f = withProgress(styled, { progressMode: 'bar' });
check('widget without colour -> field colours', f.progressStart === '#ef4444' && f.progressEnd === '#3b82f6', f);
check('widget without max -> field max', f.progressMax === 50, f);
// piece by piece: widget sets only a colour -> field max stays
f = withProgress(styled, { progressMode: 'bar', barColor: '#22c55e' });
check('widget colour only -> its colour, field max', f.progressStart === '#22c55e' && f.progressMax === 50, f);
// neither -> nothing added, the built-in default (ProgressBar) applies
f = withProgress(plain, { progressMode: 'bar' });
check('neither -> no colour / max on the field (built-in default)',
  !('progressStart' in f) && !('progressEnd' in f) && !('progressMax' in f), f);

// a value-only cell is left alone; junk is ignored
check('value mode -> the field untouched', withProgress(styled, { progressMode: 'value', barColor: '#22c55e' }) === styled);
check('a non-hex colour is ignored', !('progressStart' in placementProgress({ barColor: 'green' })));
check('max 0 / negative / text is ignored', ['0', 0, -1, '100'].every(v => !('progressMax' in placementProgress({ progressMax: v }))));
check('nothing set -> nothing added', Object.keys(placementProgress({})).length === 0);

// one precedence: every bar placement calls placementProgress, spread AFTER the field
const read = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');
const fw = read('widgets/recordWidgets/FieldWidget.jsx');
check('FieldWidget: widget barColor/progressMax go through placementProgress',
  /\.\.\.placementProgress\(\{\s*barColor:\s*config\.barColor,\s*progressMax:\s*config\.progressMax\s*\}\)/.test(fw));
check('FieldWidget: placementProgress spread after ...field (widget wins)',
  fw.indexOf('...placementProgress(') > fw.indexOf('...field,', fw.indexOf('const displayField')));
const bc = read('utils/buildColumns.js');
check('buildColumns: table column colour/max go through placementProgress',
  /\{\s*\.\.\.schema,\s*\.\.\.placementProgress\(/.test(bc));
check('no second precedence function left (cellProgressFallback gone)',
  !/cellProgressFallback/.test(pcSrc + fw + bc + read('components/MiniatureCard.jsx')));

if (fails.length) {
  console.log(fails.map(x => 'FAIL ' + x).join('\n'));
  console.log(`${pass} passed, ${fails.length} failed`);
  process.exit(1);
}
console.log(`cell progress OK (${pass} checks)`);
