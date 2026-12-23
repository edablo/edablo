#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_field_meta_contract.cjs
 * Contract guard for T1022 -- the WRITER and the READER of field_meta must not
 * drift apart. Run: node frontend/scripts/test_field_meta_contract.cjs
 *
 * The writer is fieldEditor/fieldMetaBuild.applyFieldMetaEntry (what the field
 * editor persists); the reader is utils/fieldMeta.applyFieldMeta (what every
 * rendering surface -- grid, drill list, record detail, cards, designer preview
 * -- merges onto the raw Baserow schema). A key the editor saves but the reader
 * ignores is invisible everywhere it matters, and nothing else fails.
 *
 * That has now happened twice: T829 S5 consolidated four hand-copied merges into
 * one list and dropped keys on the way in, and c9cf563d (T985 S1) deleted the
 * checkboxStyle line while adding a comment above it -- three days of every
 * boolean rendering the default check. This test is the single list guarding the
 * single list.
 *
 * Keys the reader deliberately ignores live in EXEMPT with a reason each. They
 * are behaviour/validation/permission attributes read straight off the raw
 * field_meta by their own consumers (fieldMetaRef, the config panels, the
 * server), never off the enriched schema entry. EXEMPT is checked in BOTH
 * directions: an unknown entry fails as loudly as a missing one.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

// -- the READER, evaluated from real source (pure module, no imports) ---------
const readerSrc = fs.readFileSync(path.join(SRC, 'utils/fieldMeta.js'), 'utf8');
if (/^\s*import /m.test(readerSrc)) {
  console.log('FAIL  utils/fieldMeta.js grew an import -- this harness evals it bare');
  process.exit(1);
}
const applyFieldMeta = new Function(
  readerSrc.replace(/^export\s+/gm, '') + NL + '; return applyFieldMeta;'
)();

// -- the WRITER's key list, parsed from real source ---------------------------
const wLines = fs.readFileSync(path.join(SRC, 'components/fieldEditor/fieldMetaBuild.js'), 'utf8').split(NL);
const wStart = wLines.findIndex(l => l.startsWith('export function applyFieldMetaEntry'));
if (wStart < 0) throw new Error('applyFieldMetaEntry not found in fieldMetaBuild.js');
let wEnd = wStart;
while (wEnd < wLines.length && wLines[wEnd] !== '}') wEnd++;
const writerBody = wLines.slice(wStart, wEnd + 1).join(NL);
const writerKeys = new Set();
for (const m of writerBody.matchAll(/existing\.([A-Za-z_][A-Za-z0-9_]*)/g)) writerKeys.add(m[1]);
if (writerKeys.size < 10) throw new Error('writer key scan found only ' + writerKeys.size + ' keys -- parser drifted');

// -- keys the reader is ALLOWED to ignore, each with the reason ---------------
// editRoles is NOT here on purpose: the grid mirrors it (T112), so it must ride
// the enrichment like any display key.
const EXEMPT = {
  displayFieldId: 'link_row title choice -- resolved where link chips are built, not from the schema entry',
  roleAccess:     'field VISIBILITY gate -- consumed from raw field_meta before a column is ever built',
  range:          'numeric min/max validation -- read off raw field_meta by the editors that enforce it',
  unique:         'write-time constraint -- enforced server-side, nothing to render',
  required:       'write-time constraint -- enforced server-side, nothing to render',
  defaultValue:   'panel-side default (T52) -- applied when a row is CREATED, not when one is displayed',
  ai_fill:        'AI fill config (T24) -- consumed by the AiExtract surfaces from raw field_meta',
  linkFilter:     'linked-record candidate filter (T101) -- consumed by the pickers, not by a renderer',
  pastDates:      'T2266 legacy alias -- read INTO dateAllowance, never carried under its own name; the writer only deletes it',
};

// -- a plausible saved value per writer key -----------------------------------
// A key with no sample fails the test ON PURPOSE: adding one to the writer must
// be a conscious decision about whether the reader carries it.
const SAMPLES = {
  transitions:         [{ role: 'role1', from: 'New', to: 'Done' }],   // T2538: written with Save changes
  displayLabel:        'Etykieta',
  linkReplacementText: 'Otworz',
  displayAsUrl:        true,
  displayFieldId:      'field_7',
  roleAccess:          ['owner'],
  editRoles:           ['owner', 'role3'],
  range:               { min: 0, max: 9 },
  unique:              true,
  required:            true,
  checkboxStyle:       { icon: 'pencilLine', color: 'green' },
  ratingStyle:         { icon: 'star', color: 'orange' },
  sortAlphabetically:  true,
  location:            true,
  checklist:           true,            // T701
  dateAllowance:       'future',        // T2266
  pastDates:           'block_today',   // T2266 legacy alias -- the writer only DELETES it
  render_mode:         'markdown',
  maxFiles:            3,
  defaultValue:        { kind: 'rating', value: 2 },
  ai_fill:             { enabled: true },
  linkFilter:          { conditions: [{}] },
  allowAddLinked:      true,
  addLinkedFormId:     'form_1',
  allowAddOptions:     true,
  addRoles:            ['role3'],
  webhookSilent:       true,
  selectStyle:         { options: [{ value: 'a', color: 'green' }] },
  progressStart:       '#ef4444',
  progressEnd:         '#22c55e',
  progressMax:         50,
};

let pass = 0, fail = 0;
function check(label, ok, detail) {
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + (ok || !detail ? '' : '   ' + detail));
}

console.log('=== every writer key has a sample ===');
for (const k of [...writerKeys].sort()) {
  check('sample for ' + k, Object.prototype.hasOwnProperty.call(SAMPLES, k),
    'add ' + k + ' to SAMPLES, then decide: enriched by applyFieldMeta, or EXEMPT with a reason');
}

console.log(NL + '=== EXEMPT names real writer keys ===');
for (const k of Object.keys(EXEMPT).sort()) {
  check('EXEMPT ' + k + ' is still written', writerKeys.has(k),
    'the writer no longer saves it -- drop the exemption');
}

console.log(NL + '=== round trip: writer key -> applyFieldMeta ===');
const fmFull = {};
for (const k of writerKeys) if (k in SAMPLES) fmFull[k] = SAMPLES[k];
const enriched = applyFieldMeta({ id: 'field_1', title: 'F', uidt: 'Boolean' }, fmFull);
for (const k of [...writerKeys].sort()) {
  const exempt = Object.prototype.hasOwnProperty.call(EXEMPT, k);
  const carried = Object.prototype.hasOwnProperty.call(enriched, k);
  if (exempt) {
    check(k + ' stays out (exempt)', !carried,
      'applyFieldMeta now carries it -- remove it from EXEMPT');
  } else {
    check(k + ' survives the round trip', carried,
      'saved by the editor, dropped by applyFieldMeta -> invisible in grid, drill, record detail, cards');
  }
}

console.log(NL + '=== the T1022 case, spelled out ===');
const cbStyle = { icon: 'pencilLine', color: 'green' };
const cbOut = applyFieldMeta({ id: 'field_8882', uidt: 'Boolean' }, { checkboxStyle: cbStyle });
check('a boolean carries its configured glyph', JSON.stringify(cbOut.checkboxStyle) === JSON.stringify(cbStyle),
  'this is the regression c9cf563d shipped');
check('input is never mutated', applyFieldMeta(Object.freeze({ id: 'f' }), { displayLabel: 'L' }).displayLabel === 'L');
check('empty field_meta returns the same reference', (() => { const f = { id: 'f' }; return applyFieldMeta(f, {}) === f; })());

console.log(NL + (fail ? 'FAILED' : 'OK') + '  pass=' + pass + ' fail=' + fail);
process.exit(fail ? 1 : 0);
