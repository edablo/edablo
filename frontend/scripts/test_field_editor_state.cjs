#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_field_editor_state.cjs (T1480)
 *
 * FieldEditorModal held 130 separate pieces of state in one component -- sixteen
 * times the point at which a React component stops being readable, and the
 * largest fan-out of state in the repo. The audit's own reason: with 130
 * independent setters there is no form model, so hydrating an edit takes 130
 * calls in one effect and every new field type adds two to four more.
 *
 * This is a RATCHET, not a threshold. It does not say 130 was wrong or that some
 * number is right; it says the count may go DOWN and not back up. That is the
 * shape the audit asked for ("każde nowe pole typu dokłada 2-4 kolejne") -- the
 * file regrew quietly for months because nothing counted.
 *
 * It also pins the two properties that make the first cut safe, because both are
 * invisible in review and neither would fail a test:
 *
 *  - the change-detection baseline has exactly ONE writer. It is a snapshot of
 *    the field as loaded, and the whole point of collapsing 29 states into it is
 *    that nothing writes it piecemeal afterwards. A second writer would restore
 *    the old shape under a new name.
 *  - the snapshot is committed OVER NAMED DEFAULTS. The prefill effect fills a
 *    bare object as it walks the payload, and one branch (link_row) writes
 *    conditionally -- so `setOrig(_orig)` would leave `linkMulti` undefined for
 *    every other field type and the multi->single warning would compare against
 *    nothing. Collapsing N states into an object turns N defaults into one, and
 *    says nothing about it.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
// T1606: one reporter, and one rule -- truncate the ENTRY, never the COUNT.
// The copy that stood here cut `extra` at 240 characters, and `extra` is where a
// rule puts its LIST of violations: fourteen findings printed as four and a half,
// with nothing to say the rest existed.
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

// The ratchet. Lower it in the commit that earns it; never raise it.
const CAP = 100;   // T709: rollup function, separator and order share one state (useRollupAgg)

const modal = read('components/FieldEditorModal.jsx');
const prefill = read('components/fieldEditor/useFieldPrefill.js');
const catalog = read('components/fieldEditor/catalog.js');

const states = (modal.match(/^\s*const \[\s*\w*\s*,\s*set\w+\s*\]\s*=\s*useState[<(]/gm) || []).length;
ok('FieldEditorModal state count is at or under its ratchet (' + CAP + ')', states <= CAP,
   states + ' useState pair(s) -- if this is a deliberate reduction, lower CAP in the same commit');
if (states < CAP) {
  console.log('NOTE  the count is ' + states + ', below the ratchet of ' + CAP + ' -- lower CAP to lock the win in');
}

// One writer for the baseline.
const writers = (prefill.match(/\bsetOrig\(/g) || []).length
              + (modal.match(/\bsetOrig\(/g) || []).length;
ok('the change-detection baseline has exactly one writer', writers === 1,
   writers + ' call(s) to setOrig across the modal and its prefill hook');

// ...and it merges over named defaults rather than replacing them.
ok('the baseline is committed over named defaults',
   /setOrig\(\{\s*\.\.\.ORIG_DEFAULTS,\s*\.\.\._orig\s*\}\)/.test(prefill),
   'setOrig does not spread ORIG_DEFAULTS -- a conditional branch would leave its key undefined');
ok('...and those defaults live where both readers already import from',
   /export const ORIG_DEFAULTS = \{/.test(catalog),
   'ORIG_DEFAULTS is not in fieldEditor/catalog.js (importing it from the modal would be a cycle)');

// Every key the snapshot declares is one the prefill actually fills.
const block = (catalog.match(/export const ORIG_DEFAULTS = \{([\s\S]*?)\n\};/) || [null, ''])[1];
const declared = [...block.matchAll(/^\s*(\w+):/gm)].map(m => m[1]);
const written = new Set([...prefill.matchAll(/_orig\.(\w+)\s*=/g)].map(m => m[1]));
const unfilled = declared.filter(k => !written.has(k));
ok('every key in the baseline is one the prefill fills', declared.length > 0 && unfilled.length === 0,
   'declared ' + declared.length + ', never written: ' + unfilled.join(', '));

console.log('\n=== ' + R.pass + ' passed, ' + R.fail + ' failed ===');
process.exit(R.fail ? 1 : 0);
