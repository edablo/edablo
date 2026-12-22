#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * T2385 -- the AI extract window shows a suggested date in the field's own format
 * (21/09/2026), not as the server's ISO label (2026-09-21), like the rest of the panel.
 * Extracts the REAL dateLabel out of src/components/AiExtractModal.jsx.
 * Run: node frontend/scripts/test_ai_extract_date_label.cjs   (exit 0 = all pass)
 */
const fs = require('fs');
const path = require('path');

const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'AiExtractModal.jsx'), 'utf8');
const m = /function dateLabel\([\s\S]*?\n\}\n/.exec(src);
if (!m) { console.error('FAIL  dateLabel not found in AiExtractModal.jsx'); process.exit(1); }
const dateLabel = new Function(m[0] + '\nreturn dateLabel;')();   // eslint-disable-line no-new-func

let failed = 0;
const eq = (name, got, want) => { const ok = got === want; if (!ok) failed++; console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : `  got ${JSON.stringify(got)} want ${JSON.stringify(want)}`}`); };

eq('EU', dateLabel('2026-09-21', 'EU'), '21/09/2026');
eq('US', dateLabel('2026-09-21', 'US'), '09/21/2026');
eq('ISO stays', dateLabel('2026-09-21', 'ISO'), '2026-09-21');
eq('time part kept', dateLabel('2026-09-21 14:30', 'EU'), '21/09/2026 14:30');
eq('not a date: untouched', dateLabel('Returned', 'EU'), 'Returned');
eq('empty: untouched', dateLabel('', 'EU'), '');
process.exit(failed ? 1 : 0);
