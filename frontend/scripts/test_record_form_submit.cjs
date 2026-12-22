#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_record_form_submit.cjs -- the record-form submit request, carved out of
 * RecordFormModal so the component fits its function cap again (T2064 left it
 * at 727/720, CI run 40488430262 red). The move must change NOTHING the person
 * sees, so this pins the two things the request decides:
 *   - hidden fields never reach the server (T152), and the caller's draft is
 *     not mutated while they are dropped;
 *   - the request waits 90 s and does not raise the offline overlay (T2064):
 *     a slow Baserow INSERT must not look like a failed write.
 * Plus the wiring: the modal uses the module and no longer posts by itself.
 * Run: node frontend/scripts/test_record_form_submit.cjs
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

let pass = 0, fail = 0;
const ok = (l, c, d) => { c ? pass++ : fail++; console.log((c ? 'ok    ' : 'FAIL  ') + l + (c ? '' : '  -- ' + JSON.stringify(d))); };

const SRC = path.join(__dirname, '..', 'src');
const M = loadModule(path.join(SRC, 'utils', 'recordFormSubmit.js'));
const { submittableData, RECORD_FORM_SUBMIT_TIMEOUT_MS } = M;
ok('the module loaded', typeof submittableData === 'function' && typeof M.postRecordForm === 'function', Object.keys(M));

// ── T152: hidden fields are dropped, the draft itself is not touched ────────
const schemaMap = { 1: { title: 'Name' }, 2: { title: 'Secret' }, 3: { title: 'Note' } };
const draft = { Name: 'Węże i złączki', Secret: 'typed before it got hidden', Note: 'x' };
const data = submittableData(draft, new Set([2]), schemaMap);
ok('a hidden field is not sent', !('Secret' in data), data);
ok('visible fields are sent unchanged', data.Name === 'Węże i złączki' && data.Note === 'x', data);
ok('the caller\'s draft is NOT mutated', draft.Secret === 'typed before it got hidden', draft);
ok('a hidden id with no field in the schema is ignored, not a crash',
   JSON.stringify(submittableData({ A: 1 }, new Set([99]), schemaMap)) === '{"A":1}');
ok('no hidden fields = the whole draft', JSON.stringify(submittableData({ A: 1 }, [], schemaMap)) === '{"A":1}');

// ── T2064: the waiting posture ──────────────────────────────────────────────
ok('the submit waits 90 s, not the 15 s default', RECORD_FORM_SUBMIT_TIMEOUT_MS === 90000, RECORD_FORM_SUBMIT_TIMEOUT_MS);
const mod = fs.readFileSync(path.join(SRC, 'utils', 'recordFormSubmit.js'), 'utf8');
ok('postRecordForm passes that ceiling AND noOfflineReport',
   /timeoutMs:\s*RECORD_FORM_SUBMIT_TIMEOUT_MS,\s*noOfflineReport:\s*true/.test(mod));
ok('the target URL still comes from recordFormTarget (T1639)', /recordFormSubmitUrl\(tableId, ctx\)/.test(mod));
ok('formId / parentCtx / viaLink default to null as before',
   /formId:\s*formId \?\? null/.test(mod) && /parentCtx:\s*parentCtx \?\? null/.test(mod) && /viaLink:\s*viaLink \?\? null/.test(mod));

// ── wiring: one request path, the answers stay in the modal ────────────────
const modal = fs.readFileSync(path.join(SRC, 'components', 'RecordFormModal.jsx'), 'utf8');
ok('the modal submits through postRecordForm', /await postRecordForm\(\{ tableId, ctx: \{ pageId, widgetId, recordTableId \}/.test(modal));
ok('the modal no longer calls apiPost itself (one request path)', !/apiPost\(/.test(modal));
ok('the modal still tells a timeout apart from a failed write', /e\?\.isTimeout/.test(modal));

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
