#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2196 #5 -- an open embedded designer saves against the revision it OPENED on, not the one it
// reads a millisecond before the PUT. Loads the REAL source of beginLayoutDesignSession /
// saveRecordLayoutDesign from api/builder.js and runs it against stubs.
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '../src/api/builder.js'), 'utf8');
const a = src.indexOf('const _designRev = new Map();');
const b = src.indexOf('/** Panel-side field property overlay');
if (a < 0 || b < 0) { console.log('FAIL  cannot find the block'); process.exit(1); }
const body = src.slice(a, b).replace(/export const /g, 'const ');
let pass = 0, fail = 0;
const eq = (w, x, y) => { const ok = JSON.stringify(x) === JSON.stringify(y);
  ok ? pass++ : fail++; console.log((ok ? 'PASS  ' : 'FAIL  ') + w + (ok ? '' : '  got ' + JSON.stringify(x) + ' want ' + JSON.stringify(y))); };

(async () => {
  let storedRev = 5, puts = [];
  const mk = () => {
    const apiGet = async () => ({ _rev: storedRev, layouts: [{ layoutId: 'L1', grid: [] }] });
    const putRecordLayouts = async (t, b, o) => { puts.push(o.baseRev); storedRev += 1; return { rev: storedRev, layouts: b.layouts }; };
    return new Function('apiGet', 'putRecordLayouts', body + '; return { beginLayoutDesignSession, endLayoutDesignSession, saveRecordLayoutDesign };')(apiGet, putRecordLayouts);
  };
  let m = mk();
  // no session: the save is based on what it reads itself (unchanged behaviour)
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [1] });
  eq('no session -> baseRev is the revision it just read', puts[0], 5);
  // session: opened on 6, somebody else saves (7), then this designer saves
  puts = []; storedRev = 6; m = mk();
  await m.beginLayoutDesignSession(1);
  storedRev = 7;
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [2] });
  eq('stale designer sends the revision it opened on (server answers 409)', puts[0], 6);
  // its own saves move the pin, so the next autosave is not a false conflict
  puts = []; storedRev = 6; m = mk();
  await m.beginLayoutDesignSession(1);
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [3] });
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [4] });
  eq('own saves advance the pin', puts, [6, 7]);
  // closed designer -> back to the old behaviour
  puts = []; m.endLayoutDesignSession(1); storedRev = 40;
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [5] });
  eq('after the session ends the pin is gone', puts[0], 40);
  // two designers on one table: closing one keeps the other's pin (review note on cef668dc)
  puts = []; storedRev = 8; m = mk();
  await m.beginLayoutDesignSession(1); await m.beginLayoutDesignSession(1);
  m.endLayoutDesignSession(1); storedRev = 9;
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [6] });
  eq('closing one of two designers keeps the pin', puts[0], 8);
  puts = []; m.endLayoutDesignSession(1); storedRev = 20;
  await m.saveRecordLayoutDesign(1, 'L1', { grid: [7] });
  eq('closing the last one removes it', puts[0], 20);
  console.log(`\n=== ${pass} passed, ${fail} failed ===`);
  process.exit(fail ? 1 : 0);
})();
