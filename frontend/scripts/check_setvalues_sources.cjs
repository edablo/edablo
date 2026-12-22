#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * check_setvalues_sources.cjs — T1528: the set-values button's DYNAMIC value
 * sources are spelled in two places, and they must agree.
 *
 * WHY A GATE AND NOT A COMMENT. The screen offers a source; the server resolves
 * it. If the screen gains one the server does not know, the press fails at 422 --
 * loud, and fine. The dangerous direction is the other one and the subtler one:
 * a source RENAMED on the server while the screen keeps the old spelling. Every
 * saved button then carries a src nothing resolves, and because the value travels
 * inside the action rather than the request, no existing test looks at it.
 *
 * Both lists are read from the code that USES them, never restated here — this
 * file holds no vocabulary of its own, so it cannot be the thing that is stale.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const ROOT = path.join(__dirname, '..', '..');
const JS  = fs.readFileSync(path.join(ROOT, 'frontend/src/components/widgetConfig/SetValuesFields.jsx'), 'utf8');
// T2009: the vocabulary and the resolver moved out of router_actions.py (size cap).
const PY  = fs.readFileSync(path.join(ROOT, 'backend/action_dynamic_values.py'), 'utf8');

// --- the screen's list: keys of the DYNAMIC_SOURCES object literal ------------
const jsBlock = JS.match(/export const DYNAMIC_SOURCES = \{([\s\S]*?)\n\};/);
const jsSrcs = jsBlock ? [...jsBlock[1].matchAll(/^\s{2}(\w+):\s*\{/gm)].map(m => m[1]).sort() : [];

// --- the server's list: the _DYNAMIC_SOURCES tuple ---------------------------
const pyTuple = PY.match(/_DYNAMIC_SOURCES = \(([^)]*)\)/);
const pySrcs = pyTuple ? [...pyTuple[1].matchAll(/'([^']+)'/g)].map(m => m[1]).sort() : [];

// --- the server's list must also be what it actually BRANCHES on -------------
// A name in the tuple that no branch handles would refuse at press time while
// the tuple claims it is known -- the tuple would be documentation, not truth.
const pyBranches = [...PY.matchAll(/if src == '([^']+)':/g)].map(m => m[1]).sort();

// --- a source must be offered for a kind the screen can actually SET --------
// DYNAMIC_SOURCES[x].kinds is filtered against the field's kind at render time,
// and SETTABLE decides which fields appear at all. A source declared for a kind
// outside SETTABLE can therefore never be reached: dead configuration that reads
// as a working feature, which is the shape T1528 exists to remove.
const settableBlock = JS.match(/const SETTABLE = \{([\s\S]*?)\n\};/);
const settable = settableBlock ? [...settableBlock[1].matchAll(/(\w+):/g)].map(m => m[1]) : [];
const declaredKinds = jsBlock ? [...jsBlock[1].matchAll(/kinds:\s*\[([^\]]*)\]/g)]
  .flatMap(m => [...m[1].matchAll(/'([^']+)'/g)].map(k => k[1])) : [];
const orphanKinds = [...new Set(declaredKinds)].filter(k => !settable.includes(k));

// The parse is proved before it is used (KL-894): an empty list would make every
// comparison below vacuously true, and this gate would pass by finding nothing.
ok('both vocabularies were parsed', jsSrcs.length > 0 && pySrcs.length > 0,
   `screen=${JSON.stringify(jsSrcs)} server=${JSON.stringify(pySrcs)} — a regex found nothing, so the file moved or the shape changed`);
ok('the screen offers exactly what the server resolves',
   JSON.stringify(jsSrcs) === JSON.stringify(pySrcs),
   `screen=${JSON.stringify(jsSrcs)} server=${JSON.stringify(pySrcs)}`);
ok('the SETTABLE list and the kinds were parsed', settable.length > 0 && declaredKinds.length > 0,
   `settable=${JSON.stringify(settable)} kinds=${JSON.stringify(declaredKinds)}`);
ok('every source is offered for a kind the screen can SET',
   orphanKinds.length === 0,
   `these kinds are not in SETTABLE, so the source can never appear: ${JSON.stringify(orphanKinds)}`);
ok('every source the server DECLARES it also BRANCHES on',
   JSON.stringify(pySrcs) === JSON.stringify(pyBranches),
   `declared=${JSON.stringify(pySrcs)} branched=${JSON.stringify(pyBranches)}`);

// T2009: the field list comes from getBrFields, which answers {fields:[...]}.
// Reading `r?.list || r` crashed the record designer on any set-values button.
const fetchLine = (JS.match(/getBrFields\(tableId\)[\s\S]{0,600}?setFields\(([^;]*)\);/) || [])[1] || '';
ok('the screen reads the field list from .fields (the endpoint shape)',
   /\.fields\b/.test(fetchLine), `setFields(${fetchLine})`);

// The count is printed on success on purpose: a green line with no number is
// indistinguishable from a green line that inspected nothing (KL-765).
if (!R.fail) console.log('check_setvalues_sources: OK (%d dynamic source(s) in step: %s)', jsSrcs.length, jsSrcs.join(', '));
process.exit(R.fail ? 1 : 0);
