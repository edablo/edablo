// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
// T1352: an export must not start while an optimistic row write is still on the
// wire, or the server renders the pre-edit row.
//
// Two halves on purpose. The BEHAVIOUR half executes the real counter lifted out
// of api/baserow.js (that block imports nothing, so it runs as-is) -- a test that
// reimplemented the semantics would pass while the shipped code drifted. The
// STATIC half guards the wiring the behaviour half cannot see: that PdfButton
// actually awaits, and that patchBrRecord is still counted.
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const api = fs.readFileSync(path.join(SRC, 'api', 'baserow.js'), 'utf8');
const btn = fs.readFileSync(path.join(SRC, 'components', 'PdfButton.jsx'), 'utf8');

let pass = 0, fail = 0;
const ok = (label, cond) => { if (cond) { pass++; console.log('  ok  ' + label); }
  else { fail++; console.log('  FAIL ' + label); } };

// ---- behaviour: run the real counter -------------------------------------
const start = api.indexOf('let _pendingWrites = 0;');
const end   = api.indexOf('/** Partial-update a single row.');
if (start < 0 || end < 0 || end <= start) {
  console.log('  FAIL could not lift the counter block out of api/baserow.js'); fail++;
} else {
  const block = api.slice(start, end).replace(/\bexport (const|function) /g, '$1 ');
  const mod = new Function(block + '\nreturn { pendingRowWrites, awaitRowWrites, _writeStarted, _writeSettled };')();

  ok('idle: no writes pending', mod.pendingRowWrites() === 0);
  ok('idle: resolves immediately', mod.awaitRowWrites() instanceof Promise);

  mod._writeStarted(); mod._writeStarted();
  ok('two writes counted', mod.pendingRowWrites() === 2);

  let settled = false;
  const waited = mod.awaitRowWrites().then(v => { settled = v; });
  mod._writeSettled();
  ok('still waiting while one write is open', mod.pendingRowWrites() === 1);

  (async () => {
    await new Promise(r => setImmediate(r));
    ok('not resolved before the last write answers', settled === false);
    mod._writeSettled();
    await waited;
    ok('resolves true once every write answered', settled === true);
    ok('counter back to zero', mod.pendingRowWrites() === 0);

    // fail-open: a hung write must not hold a document hostage
    mod._writeStarted();
    const t0 = Date.now();
    const gave = await mod.awaitRowWrites({ timeoutMs: 60 });
    ok('gives up after timeoutMs and returns false', gave === false && Date.now() - t0 >= 55);
    ok('never goes negative', (mod._writeSettled(), mod._writeSettled(), mod.pendingRowWrites() === 0));

    // ---- static: the wiring ------------------------------------------------
    ok('patchBrRecord counts itself', /_writeStarted\(\);[\s\S]{0,400}?patchBrRecord|patchBrRecord[\s\S]{0,200}?_writeStarted\(\)/.test(api));
    ok('patchBrRecord always decrements (finally)', /\.finally\(_writeSettled\)/.test(api));
    ok('PdfButton imports the waiter', /awaitRowWrites/.test(btn));
    const awaitIdx = btn.indexOf('await awaitRowWrites()');
    ok('PdfButton awaits before ANY generator runs',
       awaitIdx > 0 && ['generateDrillPdf(', 'generateRecordPdf(', 'generatePagePdf(']
         .every(g => btn.indexOf(g, awaitIdx) > awaitIdx && btn.indexOf(g) > awaitIdx));

    console.log('\n%s: %d passed, %d failed', fail ? 'FAIL' : 'PASS', pass, fail);
    process.exit(fail ? 1 : 0);
  })();
}
