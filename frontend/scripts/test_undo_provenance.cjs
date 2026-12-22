// SPDX-License-Identifier: AGPL-3.0-or-later
// test_undo_provenance.cjs — T1578 (class KL-650)
//
// An undo entry recorded without `ctx` replays as a write that cannot say which
// widget it came from. Today that is harmless: a single PATCH is ungated, and the
// bulk path passes for the same reason it did before T1432. The day the first
// per-widget rule for PATCH lands, Ctrl+Z answers 403 and nobody connects it to
// that change -- which is the symptom KL-650 is named after. The cost of the bug
// is paid months after the cause, so the guard has to stand where the cause is.
//
// WHY A GUARD AND NOT A CLICK-THROUGH: the AI-fill path runs a real language
// model, and spending a provider request to confirm a query parameter is the
// wrong trade; the other paths need a designer-mode grid driven through
// double-click, typing and Ctrl+Z, which is a lot of machinery to assert the
// presence of two fields. What can be stated exactly is the property itself:
// every recorded undo step says where it came from.
//
// T1754 note on the repointing below: a gate rewritten to match the new text
// is how the property falls out quietly, so this one was proven red three
// ways after the edit (2026-09-19) -- dropping the origin from the modal's
// target, keeping it there but not forwarding it to the wire, and losing it
// on the UNDO call alone (the 403-on-Ctrl+Z case this file is named for).
// Each failed, each with the assertion that names that half.
//
// The window is FOUR LINES, not one, because the meta argument usually wraps
// onto the next line. A one-line version of this count reported six false
// positives on its first run -- including two sites that had just been fixed.
//
// Run: node frontend/scripts/test_undo_provenance.cjs
const fs = require('fs');
const path = require('path');
const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');

const files = [];
(function walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.jsx?$/.test(e.name)) files.push(p);
  }
})(SRC);

const sites = [];
for (const f of files) {
  const lines = fs.readFileSync(f, 'utf8').split('\n');
  lines.forEach((line, i) => {
    if (!line.includes('undoStore.record(')) return;
    const window = lines.slice(i, i + 4).join('\n');
    sites.push({ file: path.relative(SRC, f), line: i + 1, hasCtx: /\bctx\s*:/.test(window) });
  });
}

const missing = sites.filter(s => !s.hasCtx);
let pass = 0; const fails = [];
const ok = (c, w) => { if (c) pass++; else fails.push(w); };

ok(sites.length >= 15, `found the call sites (${sites.length}) -- a zero here would make the check vacuous`);
ok(missing.length === 0,
   `every undo step carries its origin. Without it, the replayed write cannot name its widget:\n` +
   missing.map(m => `      ${m.file}:${m.line}`).join('\n'));

// The origin has to reach the WIRE, or carrying it is decoration: undoStore
// replays through patchBrRecord / bulkPatchBrRows, which take pageId/widgetId.
const store = fs.readFileSync(path.join(SRC, 'state/undoStore.js'), 'utf8');
ok(/patchBrRecord\([^)]*ctx\?\.pageId/.test(store), 'undoStore passes ctx.pageId to the single-row replay');
ok(/bulkPatchBrRows\([^)]*ctx\?\.pageId/.test(store), 'and to the bulk replay');

// AiExtractModal is the reason this ticket exists: it is mounted WITHOUT PROPS,
// so its origin can only arrive with the job it is handed.
const modal = fs.readFileSync(path.join(SRC, 'components/AiExtractModal.jsx'), 'utf8');
ok(/setJob\(\{[\s\S]{0,300}?pageId: d\.pageId/.test(modal),
   'the AI modal takes the origin from the JOB (it has no props to take it from)');
ok(/pageId: job\.pageId/.test(modal) && /widgetId: job\.widgetId/.test(modal),
   'and it hands that origin to the write it asks for, not only to the undo step');

// T1754: the modal no longer performs the write. It builds a Proposal and
// state/proposalApply performs it, so the second half of the property moved
// there -- and it is a HALF: an origin sitting in op.target that the apply does
// not forward is decoration, exactly what the comment above warns about. Both
// assertions are needed, and pinning the old literal call
// `patchBrRecord(job.tableId, job.rowId, payload, job.pageId, job.widgetId)`
// is what pinned the SHAPE instead of the property -- it went red on a change
// that strengthened the very thing it guards (the origin now travels through
// one place for all four AI features instead of four copies).
//
// The write, the undo AND the redo must each carry it: an undo that replays
// context-less is the 403-on-Ctrl+Z this file is named for, and a redo that
// does is the same bug one keypress later.
// T2153: the executors and the inverses left proposalApply.js (900/900) for their own files.
const execJs = fs.readFileSync(path.join(SRC, 'state/proposalExecutors.js'), 'utf8');
const invJs = fs.readFileSync(path.join(SRC, 'state/proposalInverse.js'), 'utf8');
const rowUpdate = execJs.slice(execJs.indexOf('function execRowUpdate'),
                              execJs.indexOf('function execRowCreate'));
ok(rowUpdate.length > 0, 'found the row.update executor (a vacuous slice passes everything)');
const wireCalls = rowUpdate.match(/patchBrRecord\([^)]*\)/g) || [];
// T2073: the UNDO now runs through runInverse on a data inverse (the same form
// panel.ai_proposals stores and the connector replays), so the executor itself
// writes and redoes (2 calls) and hands pageId/widgetId to the inverse object;
// runInverse's row.patch is the third wire call. Same property, one hop longer.
ok(wireCalls.length === 2,
   'the row.update executor writes and redoes through patchBrRecord (2 calls)');
// [,)]: T2071 appended an opts argument (provenance headers) after widgetId;
// the property is that pageId + widgetId reach the wire, not that they are last.
ok(wireCalls.every(c => /pageId, widgetId[,)]/.test(c)),
   'and both carry pageId + widgetId to the wire');
ok(/kind: 'row\.patch'[^}]*pageId, widgetId/.test(rowUpdate),
   'the row.update inverse records pageId + widgetId');
const invPatch = invJs.slice(invJs.indexOf("case 'row.patch':"), invJs.indexOf("case 'table.delete_if_seed':"));
ok(/patchBrRecord\([^)]*inv\.pageId[^)]*inv\.widgetId/.test(invPatch),
   'and runInverse row.patch sends them to the wire on undo');

if (fails.length) {
  console.error(`FAIL test_undo_provenance: ${fails.length} of ${pass + fails.length}`);
  for (const f of fails) console.error('  - ' + f);
  process.exit(1);
}
console.log(`PASS test_undo_provenance (${pass} checks, ${sites.length} undo sites)`);
