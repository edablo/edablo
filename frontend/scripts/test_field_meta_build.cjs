#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_field_meta_build.cjs
 * Regression guard for T81-S0 — the pure field_meta builders split out of
 * FieldEditorModal.save() into components/fieldEditor/fieldMetaBuild.js.
 * Run: node frontend/scripts/test_field_meta_build.cjs   (plain node)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   fieldMetaBuild.js -> buildDefaultValueObj, buildAiFillObj, applyFieldMetaEntry
 *   catalog.js        -> AI_FILL_SUPPORTED (the real supported-type set)
 * parseDuration is stubbed (h:mm -> seconds) — only its null / >0 contract
 * matters to buildDefaultValueObj. Exit 0 = all pass, 1 = any fail.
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

// AI_FILL_SUPPORTED — the real set from the catalog (may span multiple lines,
// terminated by the closing "]);" of the Set literal).
const catLines = fs.readFileSync(path.join(SRC, 'components/fieldEditor/catalog.js'), 'utf8').split(NL);
const aiIdx = catLines.findIndex(l => l.includes('AI_FILL_SUPPORTED') && l.includes('new Set'));
if (aiIdx < 0) throw new Error('AI_FILL_SUPPORTED not found in catalog.js');
let aiEnd = aiIdx;
while (aiEnd < catLines.length && !catLines[aiEnd].includes(');')) aiEnd++;
const aiSetSrc = catLines.slice(aiIdx, aiEnd + 1).join(NL).replace(/^export\s+/, '');

// isHexColor — real helper from progressColor.js, used by applyFieldMetaEntry
// (progress bar colour fields). Pulled in with its _HEX regex dependency so
// the eval sandbox has what the real fieldMetaBuild.js import provides.
const pcLines = fs.readFileSync(path.join(SRC, 'utils/progressColor.js'), 'utf8').split(NL);
const hexRegexSrc = pcLines.find(l => l.startsWith('const _HEX'));
if (!hexRegexSrc) throw new Error('_HEX not found in progressColor.js');
const isHexColorLine = pcLines.find(l => l.startsWith('export function isHexColor'));
if (!isHexColorLine) throw new Error('isHexColor not found in progressColor.js');
const isHexColorSrc = isHexColorLine.replace(/^export\s+/, '');

// DATE_ALLOWANCE_MODES -- the real list from utils/dateAllowance.js (T2266),
// passed into the sandbox as a parameter (the real import of fieldMetaBuild.js).
const { requireExport } = require('./src_module.cjs');
const DATE_ALLOWANCE_MODES = requireExport(path.join(SRC, 'utils/dateAllowance.js'), 'DATE_ALLOWANCE_MODES');

const fmLines = fs.readFileSync(path.join(SRC, 'components/fieldEditor/fieldMetaBuild.js'), 'utf8').split(NL);
const stub = 'const parseDuration = (s) => { const t = String(s == null ? "" : s).trim(); if (!t) return null; const m = t.match(/^([0-9]+):([0-9]{2})$/); return m ? (+m[1]) * 3600 + (+m[2]) * 60 : null; };';
const code = stub + NL + aiSetSrc + NL + hexRegexSrc + NL + isHexColorSrc + NL
  + block(fmLines, 'export function buildDefaultValueObj', '}').replace(/^export\s+/, '') + NL
  + block(fmLines, 'export function buildAiFillObj', '}').replace(/^export\s+/, '') + NL
  + block(fmLines, 'export function applyFieldMetaEntry', '}').replace(/^export\s+/, '') + NL
  + block(fmLines, 'export function applyProgressMeta', '}').replace(/^export\s+/, '') + NL
  + '; return { AI_FILL_SUPPORTED, buildDefaultValueObj, buildAiFillObj, applyFieldMetaEntry, applyProgressMeta };';
const { AI_FILL_SUPPORTED, buildDefaultValueObj, buildAiFillObj, applyFieldMetaEntry, applyProgressMeta } = new Function('DATE_ALLOWANCE_MODES', code)(DATE_ALLOWANCE_MODES);

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

const T_AI = AI_FILL_SUPPORTED.values().next().value;   // any REAL supported type

console.log('=== buildDefaultValueObj ===');
const dvBase = { dvRating: null, dvDuration: '', dvLongText: '', dvLink: [], dateDefaultMode: 'none', dvDate: '' };
eq('text -> null', buildDefaultValueObj({ ...dvBase, type: 'text' }), null);
eq('rating 3 -> {rating,3}', buildDefaultValueObj({ ...dvBase, type: 'rating', dvRating: 3 }), { kind: 'rating', value: 3 });
eq('rating 3.6 rounds to 4', buildDefaultValueObj({ ...dvBase, type: 'rating', dvRating: 3.6 }), { kind: 'rating', value: 4 });
eq('rating null -> null', buildDefaultValueObj({ ...dvBase, type: 'rating' }), null);
eq('rating 0 -> null (>=1 gate)', buildDefaultValueObj({ ...dvBase, type: 'rating', dvRating: 0 }), null);
eq('duration 1:30 -> 5400s', buildDefaultValueObj({ ...dvBase, type: 'duration', dvDuration: '1:30' }), { kind: 'duration', value: 5400 });
eq('duration empty -> null', buildDefaultValueObj({ ...dvBase, type: 'duration' }), null);
eq('duration 0:00 -> null (>0 gate)', buildDefaultValueObj({ ...dvBase, type: 'duration', dvDuration: '0:00' }), null);
eq('long_text hi -> obj', buildDefaultValueObj({ ...dvBase, type: 'long_text', dvLongText: 'hi' }), { kind: 'long_text', value: 'hi' });
eq('long_text blank -> null', buildDefaultValueObj({ ...dvBase, type: 'long_text', dvLongText: '   ' }), null);
eq('link_row keeps finite ids', buildDefaultValueObj({ ...dvBase, type: 'link_row', dvLink: [{ id: 5 }, { id: NaN }, { id: 7 }] }), { kind: 'link_row', value: [5, 7] });
eq('link_row all-bad ids -> null', buildDefaultValueObj({ ...dvBase, type: 'link_row', dvLink: [{ id: NaN }] }), null);
eq('link_row empty -> null', buildDefaultValueObj({ ...dvBase, type: 'link_row' }), null);
eq('date today sentinel', buildDefaultValueObj({ ...dvBase, type: 'date', dateDefaultMode: 'today' }), { kind: 'date', value: 'today' });
eq('date specific trimmed', buildDefaultValueObj({ ...dvBase, type: 'date', dateDefaultMode: 'specific', dvDate: ' 2026-01-01 ' }), { kind: 'date', value: '2026-01-01' });
// T722: email / url / phone_number ride the panel-side layer, because Baserow
// accepts text_default only on TextFieldType and drops it for these three.
eq('email -> {text}', buildDefaultValueObj({ ...dvBase, type: 'email', textDefault: 'a@example.org' }), { kind: 'text', value: 'a@example.org' });
eq('url trimmed -> {text}', buildDefaultValueObj({ ...dvBase, type: 'url', textDefault: ' https://x.io ' }), { kind: 'text', value: 'https://x.io' });
eq('phone_number -> {text}', buildDefaultValueObj({ ...dvBase, type: 'phone_number', textDefault: '+48123' }), { kind: 'text', value: '+48123' });
eq('email blank -> null', buildDefaultValueObj({ ...dvBase, type: 'email', textDefault: '   ' }), null);
eq('email undefined -> null', buildDefaultValueObj({ ...dvBase, type: 'email' }), null);
eq('text stays native (no panel obj)', buildDefaultValueObj({ ...dvBase, type: 'text', textDefault: 'native' }), null);
eq('date specific empty -> null', buildDefaultValueObj({ ...dvBase, type: 'date', dateDefaultMode: 'specific', dvDate: '  ' }), null);
eq('date mode none -> null', buildDefaultValueObj({ ...dvBase, type: 'date', dvDate: '2026-01-01' }), null);

console.log('=== buildAiFillObj ===');
const aiBase = { aiEnabled: false, aiSourceKind: '', aiSourceFieldId: '', aiPrompt: '', aiRecompute: false };
eq('unsupported type -> null even fully set', buildAiFillObj({ ...aiBase, type: '___nope___', aiEnabled: true, aiPrompt: 'x' }), null);
eq('supported, all empty -> null', buildAiFillObj({ ...aiBase, type: T_AI }), null);
eq('enabled only', buildAiFillObj({ ...aiBase, type: T_AI, aiEnabled: true }), { enabled: true });
eq('source fields', buildAiFillObj({ ...aiBase, type: T_AI, aiSourceKind: 'fields' }), { source: { kind: 'fields' } });
eq('source attachment + field id', buildAiFillObj({ ...aiBase, type: T_AI, aiSourceKind: 'attachment', aiSourceFieldId: 'field_9' }), { source: { kind: 'attachment', field_id: 'field_9' } });
eq('attachment field id ignored for fields kind', buildAiFillObj({ ...aiBase, type: T_AI, aiSourceKind: 'fields', aiSourceFieldId: 'field_9' }), { source: { kind: 'fields' } });
eq('prompt trimmed', buildAiFillObj({ ...aiBase, type: T_AI, aiPrompt: '  do it  ' }), { prompt: 'do it' });
eq('blank prompt dropped', buildAiFillObj({ ...aiBase, type: T_AI, aiPrompt: '   ' }), null);
eq('recompute flag', buildAiFillObj({ ...aiBase, type: T_AI, aiRecompute: true }), { recompute_on_source_change: true });
eq('full config survives disabled (keeps setup)', buildAiFillObj({ ...aiBase, type: T_AI, aiSourceKind: 'attachment', aiSourceFieldId: 'field_9', aiPrompt: 'p', aiRecompute: true }),
  { source: { kind: 'attachment', field_id: 'field_9' }, prompt: 'p', recompute_on_source_change: true });

console.log('=== applyFieldMetaEntry ===');
const snapBase = { type: 'text', displayLabel: '', linkText: '', displayFieldId: '', roleAccess: null,
  rangeObj: null, uniqueCstr: false, requiredCstr: false, cbStyle: null, ratStyle: null,
  sortAlpha: false, maxFilesCfg: '', dvObj: null, aiFillObj: null, plfObj: null,
  aanVal: false, anfVal: '', aaoVal: false, addRolesVal: [] };
// empty snap wipes a fully-populated existing entry (set-or-delete ladder)
const full = { displayLabel: 'X', linkReplacementText: 'Y', displayFieldId: 'field_1', roleAccess: ['owner'],
  range: { min: 1 }, unique: true, required: true, checkboxStyle: { icon: 'a' }, ratingStyle: { icon: 'b' },
  sortAlphabetically: true, maxFiles: 3, defaultValue: { kind: 'rating', value: 2 }, ai_fill: { enabled: true },
  linkFilter: { conditions: [1] }, allowAddLinked: true, addLinkedFormId: 'f1', allowAddOptions: true, addRoles: ['editor'],
  customLeftover: 'kept' };
const wiped = applyFieldMetaEntry({ ...full }, snapBase);
eq('empty snap wipes managed keys, keeps foreign', wiped, { customLeftover: 'kept' });
const built = applyFieldMetaEntry({}, { ...snapBase, type: 'url', displayLabel: ' Lbl ', linkText: ' Open ',
  roleAccess: ['owner', 'editor'], rangeObj: { min: 0, max: 9 }, uniqueCstr: true, requiredCstr: true,
  sortAlpha: true, dvObj: { kind: 'long_text', value: 'd' }, aiFillObj: { enabled: true },
  plfObj: { conditions: [{}] }, aaoVal: true, addRolesVal: ['editor'] });
eq('full snap (url) sets trimmed keys', built, {
  displayLabel: 'Lbl', linkReplacementText: 'Open', roleAccess: ['owner', 'editor'],
  range: { min: 0, max: 9 }, unique: true, required: true, sortAlphabetically: true,
  defaultValue: { kind: 'long_text', value: 'd' }, ai_fill: { enabled: true },
  linkFilter: { conditions: [{}] }, allowAddOptions: true, addRoles: ['editor'] });
eq('linkText only for url type', applyFieldMetaEntry({}, { ...snapBase, type: 'text', linkText: 'Open' }), {});
eq('displayFieldId only for link_row', applyFieldMetaEntry({}, { ...snapBase, type: 'link_row', displayFieldId: 'field_7' }), { displayFieldId: 'field_7' });
eq('displayFieldId dropped off-type', applyFieldMetaEntry({}, { ...snapBase, type: 'text', displayFieldId: 'field_7' }), {});
eq('checkbox style only for boolean', applyFieldMetaEntry({}, { ...snapBase, type: 'boolean', cbStyle: { icon: 'x' } }), { checkboxStyle: { icon: 'x' } });
eq('rating style only for rating', applyFieldMetaEntry({}, { ...snapBase, type: 'rating', ratStyle: { icon: 'y' } }), { ratingStyle: { icon: 'y' } });
eq('maxFiles int >=1 for file', applyFieldMetaEntry({}, { ...snapBase, type: 'file', maxFilesCfg: '4' }), { maxFiles: 4 });
eq('maxFiles empty dropped', applyFieldMetaEntry({ maxFiles: 4 }, { ...snapBase, type: 'file', maxFilesCfg: '' }), {});
eq('maxFiles 0 dropped (>=1 gate)', applyFieldMetaEntry({}, { ...snapBase, type: 'file', maxFilesCfg: '0' }), {});
eq('T2705 size limits for a file field', applyFieldMetaEntry({}, { ...snapBase, type: 'file', maxFileMbCfg: '5', maxTotalMbCfg: '20' }), { maxFileMb: 5, maxTotalMb: 20 });
eq('T2705 empty size limits dropped', applyFieldMetaEntry({ maxFileMb: 5, maxTotalMb: 20 }, { ...snapBase, type: 'file', maxFileMbCfg: '', maxTotalMbCfg: '' }), {});
eq('addLinkedFormId gated by aanVal', applyFieldMetaEntry({}, { ...snapBase, aanVal: true, anfVal: 'f1' }), { allowAddLinked: true, addLinkedFormId: 'f1' });
eq('form id dropped when +New off', applyFieldMetaEntry({ addLinkedFormId: 'f1' }, { ...snapBase, anfVal: 'f1' }), {});
eq('addRoles dropped when empty', applyFieldMetaEntry({ addRoles: ['editor'] }, { ...snapBase }), {});
const mut = { displayLabel: 'old' };
const ret = applyFieldMetaEntry(mut, { ...snapBase, displayLabel: 'new' });
eq('mutates and returns the same object', ret === mut && mut.displayLabel === 'new', true);

// T2215: the conditional-rollup save path writes the Progress bar keys through
// applyProgressMeta ALONE -- it must set them, drop them, and leave every other key.
console.log('=== applyProgressMeta (T2215) ===');
eq('Max 1 + colours persist', applyProgressMeta({}, { progressStart: '#ef4444', progressEnd: '#22c55e', progressMax: 1 }),
  { progressStart: '#ef4444', progressEnd: '#22c55e', progressMax: 1 });
eq('Max only (colours null) keeps just Max', applyProgressMeta({}, { progressStart: null, progressEnd: null, progressMax: 1 }), { progressMax: 1 });
eq('empty Max drops it, keeps colours', applyProgressMeta({ progressMax: 5, progressStart: '#111111' }, { progressStart: '#111111', progressEnd: null, progressMax: null }), { progressStart: '#111111' });
eq('Max 0 / negative / NaN dropped', [0, -3, NaN].map(m => applyProgressMeta({ progressMax: 9 }, { progressStart: null, progressEnd: null, progressMax: m })), [{}, {}, {}]);
eq('foreign keys untouched', applyProgressMeta({ displayLabel: 'L', roleAccess: ['owner'], range: { min: 1 } }, { progressStart: null, progressEnd: null, progressMax: 1 }),
  { displayLabel: 'L', roleAccess: ['owner'], range: { min: 1 }, progressMax: 1 });
eq('same rules as applyFieldMetaEntry', applyProgressMeta({}, { progressStart: '#abcdef', progressEnd: 'red', progressMax: 100 }),
  applyFieldMetaEntry({}, { ...snapBase, progressStart: '#abcdef', progressEnd: 'red', progressMax: 100 }));

console.log(NL + '=== T2266 dateAllowance ===');
eq('date + future kept', applyFieldMetaEntry({}, { ...snapBase, type: 'date', dateAllowanceVal: 'future' }), { dateAllowance: 'future' });
eq('date + today_past kept', applyFieldMetaEntry({}, { ...snapBase, type: 'date', dateAllowanceVal: 'today_past' }), { dateAllowance: 'today_past' });
eq('date + any date -> absent', applyFieldMetaEntry({ dateAllowance: 'past' }, { ...snapBase, type: 'date', dateAllowanceVal: '' }), {});
eq('unknown mode dropped', applyFieldMetaEntry({}, { ...snapBase, type: 'date', dateAllowanceVal: 'yesterday' }), {});
eq('off-type dropped', applyFieldMetaEntry({}, { ...snapBase, type: 'text', dateAllowanceVal: 'future' }), {});
eq('legacy pastDates migrated (removed, new key written)', applyFieldMetaEntry({ pastDates: 'block', displayLabel: 'X' }, { ...snapBase, type: 'date', displayLabel: 'X', dateAllowanceVal: 'today_future' }), { displayLabel: 'X', dateAllowance: 'today_future' });

console.log(NL + (fail ? 'FAILED' : 'OK') + '  pass=' + pass + ' fail=' + fail);
process.exit(fail ? 1 : 0);
