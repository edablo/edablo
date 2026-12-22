#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_view_formatting.cjs
 * Regression guard for per-view value formatting + v2-envelope threading (E10 S7/S8/S9).
 * Run: node frontend/scripts/test_view_formatting.cjs   (plain node, no build / no test framework)
 *
 * Extracts the REAL pure functions from source so it tracks the actual code:
 *   columnHelpers.jsx     -> applyDateFormat
 *   utils/numberFormat.js -> fmtNumber (moved out of columnHelpers, T1344)
 *   envelopeMachinery.js  -> applyEnvelopePatch, flattenForPanel
 *   ViewRouter.jsx        -> viewToFlat
 * Asserts: date/number formatting output, number-override precedence, field-ID keying,
 * and that fieldFormats / allowEnlarge / photoFieldId round-trip through the v2 envelope
 * per-view (write -> typeConfig -> renderer flat / editor reload) without leaking across views.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

function block(lines, prefix, endLine) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== endLine) j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}

const chLines = fs.readFileSync(path.join(SRC, 'components/table/columnHelpers.jsx'), 'utf8').split(NL);
// T1344: fmtNumber moved out of columnHelpers.jsx into the import-free leaf
// utils/numberFormat.js, so the StatTile could stop keeping a second copy of it
// (statValue.js is evaluated as TEXT by test_group_aggregate.cjs and cannot carry
// an import to a .jsx module). Same function, same text -- only the file changed;
// `export ` is stripped so the block still evaluates as a bare declaration.
const nfLines = fs.readFileSync(path.join(SRC, 'utils/numberFormat.js'), 'utf8')
  .replace(/^export /gm, '').split(NL);
const monthsLine = chLines.find(l => l.startsWith('const _MONTHS_SHORT'));
if (!monthsLine) throw new Error('_MONTHS_SHORT not found');
const brDateMapLine = chLines.find(l => l.startsWith('const _BR_DATE_FMT'));
if (!brDateMapLine) throw new Error('_BR_DATE_FMT not found');
const fmtCode = monthsLine + NL + brDateMapLine + NL + block(chLines, 'const brDateFmt', '};') + NL + block(chLines, 'const applyDateFormat', '};') + NL + block(nfLines, 'const fmtNumber', '};');
const { applyDateFormat, fmtNumber, brDateFmt } = new Function(fmtCode + NL + '; return { applyDateFormat, fmtNumber, brDateFmt };')();

let emCode = fs.readFileSync(path.join(SRC, 'components/widgetConfig/envelopeMachinery.js'), 'utf8').replace(/export /g, '');
const vrLines = fs.readFileSync(path.join(SRC, 'widgets/ViewRouter.jsx'), 'utf8').split(NL);
const viewToFlatSrc = block(vrLines, 'export function viewToFlat', '}').replace(/export /, '');
const { applyEnvelopePatch, flattenForPanel, viewToFlat } =
  new Function(emCode + NL + viewToFlatSrc + NL + '; return { applyEnvelopePatch, flattenForPanel, viewToFlat };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

console.log('=== S7 formatters (real columnHelpers code) ===');
eq('date iso', applyDateFormat('2026-01-09', 'iso'), '2026-01-09');
eq('date dmy_slash', applyDateFormat('2026-01-09', 'dmy_slash'), '09/01/2026');
eq('date mdy_slash', applyDateFormat('2026-01-09', 'mdy_slash'), '01/09/2026');
eq('date dmy_dot', applyDateFormat('2026-01-09', 'dmy_dot'), '09.01.2026');
eq('date d_mon_y', applyDateFormat('2026-01-09', 'd_mon_y'), '9 Jan 2026');
eq('date empty fmt unchanged', applyDateFormat('2026-01-09', ''), '2026-01-09');
eq('date null safe', applyDateFormat(null, 'iso'), null);
eq('datetime slice', applyDateFormat('2026-12-31T23:59:00', 'dmy_slash'), '31/12/2026');
eq('num comma_period', fmtNumber(1234.5, 2, 'COMMA_PERIOD'), '1,234.50');
eq('num period_comma', fmtNumber(1234.5, 2, 'PERIOD_COMMA'), '1.234,50');
eq('num default toFixed', fmtNumber(1234.5, 2, ''), '1234.50');
eq('num no_formatting toFixed', fmtNumber(1234.5, 2, 'no_formatting'), '1234.50');
eq('num 0 decimals rounds', fmtNumber(1234.5, 0, 'PERIOD_COMMA'), '1.235');

console.log('=== E18-S1 number format = native Baserow only (fieldFormats format keys ignored) ===');
function eff(ov, schema) {
  // mirrors buildColumns numFmtMap (E18-S1): native schema is the ONLY source; ov no longer overrides format
  return {
    decimals: schema.dtxs != null ? parseInt(schema.dtxs) : 2,
    separator: schema.number_separator || '',
    prefix: schema.number_prefix || '',
    suffix: schema.number_suffix || '',
  };
}
const schema = { dtxs: '2', number_separator: 'COMMA_PERIOD', number_prefix: '$', number_suffix: '' };
// legacy fieldFormats override MUST be ignored now (format is global/native)
const e1 = eff({ decimals: 0, separator: 'PERIOD_COMMA', prefix: '', suffix: 'x' }, schema);
eq('native decimals (ov ignored)', e1.decimals, 2);
eq('native separator (ov ignored)', e1.separator, 'COMMA_PERIOD');
eq('native prefix (ov ignored)', e1.prefix, '$');
eq('native suffix (ov ignored)', e1.suffix, '');
eq('rendered native cell ignores ov', (e1.prefix || '') + fmtNumber(1234.5, e1.decimals, e1.separator) + (e1.suffix || ''), '$1,234.50');
const e2 = eff({}, schema);
eq('no ov -> native decimals', e2.decimals, 2);
eq('no ov -> native separator', e2.separator, 'COMMA_PERIOD');
eq('no ov -> native prefix', e2.prefix, '$');

console.log('=== E18-S1 native date format mapping (real brDateFmt) ===');
eq('brDateFmt EU', brDateFmt({ date_format: 'EU' }), 'dmy_slash');
eq('brDateFmt US', brDateFmt({ date_format: 'US' }), 'mdy_slash');
eq('brDateFmt ISO', brDateFmt({ date_format: 'ISO' }), 'iso');
eq('brDateFmt missing -> empty', brDateFmt({}), '');
eq('brDateFmt null schema -> empty', brDateFmt(null), '');
eq('native EU renders dmy', applyDateFormat('2026-01-09', brDateFmt({ date_format: 'EU' })), '09/01/2026');
eq('native US renders mdy', applyDateFormat('2026-01-09', brDateFmt({ date_format: 'US' })), '01/09/2026');
eq('native ISO renders iso', applyDateFormat('2026-01-09', brDateFmt({ date_format: 'ISO' })), '2026-01-09');

console.log('=== envelope threading (real applyEnvelopePatch / viewToFlat / flattenForPanel) ===');
const widget = {
  _v: 2,
  shared: { databaseId: 'baserow', tableId: '865', developerFilter: { logicalOperator: 'and', conditions: [] }, permissions: { visibleTo: [] } },
  views: [
    { viewId: 'v_t', type: 'table', typeConfig: { columns: { field_8818: { visible: true } }, colOrder: ['field_8818'], allowEnlarge: true } },
    { viewId: 'v_c', type: 'calendar', typeConfig: {} },
    { viewId: 'v_m', type: 'miniatures', typeConfig: {} },
  ],
};
const tIdx = 0, cIdx = 1, mIdx = 2;
// E18-S1: format keys removed from fieldFormats; only F12 progress-bar display remains per-view.
const progressFF = { field_111: { display: 'progress', max: 50, showValue: false, barColor: '#22c55e' } };
const w1 = applyEnvelopePatch(widget, tIdx, { fieldFormats: progressFF });
eq('progress write lands in table typeConfig.fieldFormats', w1.views[tIdx].typeConfig.fieldFormats, progressFF);
eq('table columns preserved', J(w1.views[tIdx].typeConfig.columns), J(widget.views[tIdx].typeConfig.columns));
eq('no leak to calendar', w1.views[cIdx].typeConfig.fieldFormats, undefined);
eq('no leak to miniatures', w1.views[mIdx].typeConfig.fieldFormats, undefined);
eq('shared untouched', J(w1.shared), J(widget.shared));
const flatR = viewToFlat(w1.shared, w1.views[tIdx]);
eq('viewToFlat (renderer) exposes fieldFormats', flatR.fieldFormats, progressFF);
eq('flattenForPanel (editor reload) exposes fieldFormats', flattenForPanel(w1, tIdx).fieldFormats, progressFF);
const memo = { columns: flatR.columns, colOrder: flatR.colOrder, fieldFormats: flatR.fieldFormats };
eq('widgetColConfig memo carries fieldFormats', !!memo.fieldFormats, true);
eq('progress display threaded', (memo.fieldFormats && memo.fieldFormats['field_111'] || {}).display, 'progress');
eq('progress max threaded', (memo.fieldFormats && memo.fieldFormats['field_111'] || {}).max, 50);
eq('unconfigured field empty', (memo.fieldFormats && memo.fieldFormats['field_999'] || {}).display, undefined);
const w2 = applyEnvelopePatch(widget, mIdx, { allowEnlarge: false, photoFieldId: 'field_8605', photoSide: 'right', lines: [{ size: 'main', fields: [{ fieldId: 'field_8606' }] }] });
eq('S8 allowEnlarge lands in miniatures', w2.views[mIdx].typeConfig.allowEnlarge, false);
eq('S9 photoFieldId string stored', w2.views[mIdx].typeConfig.photoFieldId, 'field_8605');
eq('S9 lines fieldId string stored', w2.views[mIdx].typeConfig.lines[0].fields[0].fieldId, 'field_8606');
eq('S8/S9 no leak: table allowEnlarge unchanged', w2.views[tIdx].typeConfig.allowEnlarge, true);
eq('S8/S9 no leak: table has no photoFieldId', w2.views[tIdx].typeConfig.photoFieldId, undefined);
const flatM = viewToFlat(w2.shared, w2.views[mIdx]);
eq('S8 renderer sees allowEnlarge', flatM.allowEnlarge, false);
eq('S9 renderer sees photoFieldId', flatM.photoFieldId, 'field_8605');
const schemaMap = { field_8605: { title: 'Photo', uidt: 'Attachment' }, field_8606: { title: 'Name', primary: true } };
eq('S9 renderer schemaMap[photoFieldId] resolves', !!schemaMap[flatM.photoFieldId], true);
eq('S9 renderer schemaMap[line.fieldId] resolves', (schemaMap[flatM.lines[0].fields[0].fieldId] || {}).title, 'Name');

console.log(NL + 'RESULT: ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
