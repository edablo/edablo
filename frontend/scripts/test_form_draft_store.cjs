#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_form_draft_store.cjs (T2056)
 *
 * The rules of the kept create-form draft, lifted from utils/formDraftStore.js and
 * executed against an in-memory localStorage. The maintainer's decisions 2026-10-26:
 * kept until Create or "Clear form"; closing keeps it; 7 days; per user + table +
 * form + parent record. The hook (useFormDraftKeep.jsx) only wires these to the
 * form lifecycle; WHAT is stored and WHAT may come back is decided here.
 *
 * Each rule has its reverse control, because the forward assertion passes for a
 * store that saves everything forever.
 */
'use strict';
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

// In-memory localStorage BEFORE the module loads (storage.js reads the global at call time).
const mem = new Map();
globalThis.localStorage = {
  get length() { return mem.size; },
  key: (i) => [...mem.keys()][i] ?? null,
  getItem: (k) => (mem.has(k) ? mem.get(k) : null),
  setItem: (k, v) => { mem.set(k, String(v)); },
  removeItem: (k) => { mem.delete(k); },
};

const MODULE = path.join(__dirname, '..', 'src', 'utils', 'formDraftStore.js');
const S = require('./src_module.cjs').loadModule(MODULE);
ok('formDraftStore.js loaded (functions and constants, not text)',
   ['draftKey', 'draftDiff', 'readDraft', 'writeDraft', 'forgetDraft', 'restorableValues', 'sweepDrafts']
     .every(n => typeof S[n] === 'function') && S.DRAFT_TTL_MS === 7 * 24 * 3600 * 1000,
   'renamed, reshaped, or the TTL is no longer 7 days');

// --- key: user + table + form + parent ---------------------------------------
const k = (o) => S.draftKey({ user: 'user1@northwind', tableId: 868, formId: 'f1', parentCtx: null, ...o });
ok('same form, same user -> same key', k({}) === k({}));
ok('another user does not see the draft', k({}) !== k({ user: 'ewa@northwind' }));
ok('another form on the same table is separate', k({}) !== k({ formId: 'f2' }));
ok('opened from parent A vs parent B -> separate drafts',
   k({ parentCtx: { tableId: 1, rowId: 5 } }) !== k({ parentCtx: { tableId: 1, rowId: 6 } }));
ok('no user or no table -> no key (nothing is stored anonymously)',
   S.draftKey({ user: '', tableId: 1 }) === null && S.draftKey({ user: 'a', tableId: null }) === null);

// --- only the difference from the seed is stored ------------------------------
const seed = { Status: 'New', Date: '2026-10-26' };
const key = k({});
S.writeDraft(key, { ...seed }, seed, 1000);
ok('an untouched form leaves NO entry (opening and closing stores nothing)', !mem.has(key));
S.writeDraft(key, { ...seed, Name: 'Retrofit R11' }, seed, 1000);
const e = JSON.parse(mem.get(key));
ok('typed field stored, seeded defaults NOT stored (a stale "today" cannot freeze in)',
   e.values.Name === 'Retrofit R11' && !('Date' in e.values) && !('Status' in e.values));
S.writeDraft(key, { ...seed, Name: '' }, seed, 1000);
ok('typing then clearing = clean again -> entry removed (absent and empty are one state)', !mem.has(key));
S.writeDraft(key, { ...seed, Status: '' }, seed, 1000);
ok('clearing a SEEDED value is a real change and is kept', JSON.parse(mem.get(key)).values.Status === '');

// --- TTL ----------------------------------------------------------------------
S.writeDraft(key, { Name: 'x' }, {}, 1000);
ok('read within 7 days returns the entry', S.readDraft(key, 1000 + S.DRAFT_TTL_MS - 1)?.values?.Name === 'x');
ok('read after 7 days returns nothing and removes it',
   S.readDraft(key, 1000 + S.DRAFT_TTL_MS) === null && !mem.has(key));

// --- what may come back ---------------------------------------------------------
const entry = { ts: 1, values: { Name: 'A', Date: '2026-10-01', Gone: 'x' } };
const back = S.restorableValues(entry, new Set(['Name', 'Date']), { Date: '2026-10-27' });
ok('a field the form still shows comes back', back.Name === 'A');
ok('a field no longer on the form (or not editable) is dropped', !('Gone' in back));
ok('a direct gesture this open (calendar day) outranks the stored value', !('Date' in back));
ok('without a forced value the stored date DOES come back (reverse control)',
   S.restorableValues(entry, new Set(['Date']), null).Date === '2026-10-01');

// --- forget / sweep -------------------------------------------------------------
S.writeDraft(key, { Name: 'x' }, {}, Date.now());
S.forgetDraft(key);
ok('forget (submit) removes the entry', !mem.has(key));
const old = k({ formId: 'old' }), fresh = k({ formId: 'fresh' });
mem.set(old, JSON.stringify({ v: 1, ts: 0, values: { a: 1 } }));
mem.set(fresh, JSON.stringify({ v: 1, ts: Date.now(), values: { a: 1 } }));
mem.set('northwind.other', '1');
S.sweepDrafts();
ok('sweep drops expired drafts, keeps live ones, never touches other keys',
   !mem.has(old) && mem.has(fresh) && mem.has('northwind.other'));

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
