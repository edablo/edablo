#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_use_before_define_gate.cjs (T1612)
 *
 * The gate's own gate. check_use_before_define used to answer an empty file list
 * with "nothing checked" AND exit 0 -- honest in its text, dishonest in its exit
 * code, which is the shape of KL-682 inside the very tool that exists to catch
 * shapes. A caller reading the exit code (edablo-lint, CI) could not tell it
 * apart from a clean run over the whole tree.
 *
 * Two lacks, checked separately, because they are different repairs and a green
 * hides both (the fleet's conclusion of 2026-09-07):
 *   CAN IT REFUSE?  -- a violation must make it exit 1.
 *   CAN IT SEE?     -- a violation NOBODY NAMED must make it exit 1, and the
 *                      count must be more than one file. "Empty list = whole
 *                      tree" is the same bug wearing a fix if the walk finds
 *                      nothing: an empty pass also exits 0 and also prints OK.
 */
'use strict';
const { execFileSync, spawnSync } = require('child_process');
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const GATE = path.join(ROOT, 'frontend/scripts/check_use_before_define.cjs');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

/**
 * How many files the gate says it walked -- as THREE answers, not two (T1632).
 *
 *   a number  the gate printed "OK (N file(s) checked" and N parsed
 *   null      the gate FAILED, so it never printed that line: the count is
 *             UNKNOWN. It is emphatically not zero.
 *   NaN       the line is there and did not parse -- the gate's own output
 *             changed shape, which is worth a failure of its own.
 *
 * The previous reading was `Number(... || 0)`, and `0` is a LEGAL measurement --
 * the most alarming one available, because "walked zero files" is the signature
 * of a blind gate. So a working gate naming a real violation printed
 * "the number is more than one => 0", and on 2026-09-10 two sessions read that
 * as proof the gate was blind; one of them told three others before it was
 * questioned. A fallback may never substitute a value that a real measurement
 * could have produced.
 */
function walkedCount(stdout, failed) {
  const m = /OK \((\d+) file\(s\) checked/.exec(stdout);
  if (m) return Number(m[1]);
  if (failed) return null;                  // no OK line because it FAILED
  return /OK \(/.test(stdout) ? NaN : null;
}

const run = (...args) => spawnSync(process.execPath, [GATE, '--root', ROOT, ...args],
  { encoding: 'utf8', cwd: ROOT });

// A file with a real use-before-define, planted where no baseline entry covers it.
// The probe is written INTO the tree, so its name carries this process's pid:
// two runs of this file at once (a parallel CI step, a session re-running it
// while another finishes) would otherwise delete each other's probe and report a
// failure that belongs to neither. Measured: an overlapping run reported
// "8 passed, 1 failed" once, and the code was fine.
const PROBE = path.join(ROOT, `frontend/src/utils/_t1612_probe_${process.pid}.js`);
const PROBE_REL = path.relative(ROOT, PROBE).split(path.sep).join('/');
const write = () => fs.writeFileSync(PROBE,
  'export function probe() { return [zzz]; }\nconst zzz = 1;\n');
const clean = () => { try { fs.unlinkSync(PROBE); } catch { /* already gone */ } };

try {
  // ── CAN IT SEE? ───────────────────────────────────────────────────────────
  {
    const r = run();
    const clean = ok('a clean tree passes', r.status === 0, r.stdout + r.stderr);
    // The two checks below describe the OUTPUT OF A PASSING RUN. When the run did
    // not pass -- because this repo genuinely has a violation right now, which is
    // a normal state and not this file's business -- they have nothing to read.
    // Cascading them turns ONE true red line into three, two of which describe
    // something never measured. That cascade is what T1632 was opened for.
    if (!clean) {
      R.skip('...and says how many files it looked at, and that it was the tree',
             'the gate did not pass, so it printed no summary line to read');
      R.skip('...and the number is more than one, so the walk is real',
             'file count UNKNOWN (the gate failed) -- unknown is not zero');
    } else {
      ok('...and says how many files it looked at, and that it was the tree',
         /OK \(\d+ file\(s\) checked/.test(r.stdout) && /whole tree/.test(r.stdout), r.stdout);
      const n = walkedCount(r.stdout, r.status !== 0);
      if (n === null) {
        R.skip('...and the number is more than one, so the walk is real',
               'file count UNKNOWN -- unknown is not zero');
      } else {
        ok('...and the number is more than one, so the walk is real',
           Number.isFinite(n) && n > 1, Number.isNaN(n)
             ? 'the OK line is present but its count did not parse -- the gate changed its output shape'
             : n);
      }
    }
  }
  // ── DOES THE READER ITSELF LIE? ───────────────────────────────────────────
  // The bug T1632 fixed lived in the READER, not in the gate, so the reader gets
  // its own checks -- on synthetic output, because reproducing a gate failure
  // here would mean planting a violation the earlier blocks already own.
  {
    ok('a FAILING gate yields an UNKNOWN count, never a substituted zero',
       walkedCount('check_use_before_define: FAIL -- src/x.jsx has 5 (baseline 3)', true) === null);
    ok('a passing gate yields the number it printed',
       walkedCount('check_use_before_define: OK (18 file(s) checked, 18 baselined, whole tree)', false) === 18);
    ok('an OK line whose count will not parse is NaN, not zero and not unknown',
       Number.isNaN(walkedCount('check_use_before_define: OK (lots file(s) checked)', false)));
  }
  {
    write();
    const r = run();                      // NOBODY names the probe
    ok('a violation nobody named still fails the run', r.status === 1, r.stdout + r.stderr);
    ok('...and the failing file is named in the output', r.stdout.includes('_t1612_probe'), r.stdout);
    clean();
  }
  // ── CAN IT REFUSE? ────────────────────────────────────────────────────────
  {
    write();
    const r = run(PROBE_REL);
    ok('a violation in a NAMED file fails too', r.status === 1, r.stdout + r.stderr);
    clean();
  }
  {
    // The caller asked the wrong gate. A silent 0 taught them nothing.
    const r = run('backend/scripts/check_zindex.py');
    ok('naming only non-frontend paths REFUSES rather than passing', r.status === 2, r.status + ' ' + r.stdout);
    ok('...and says how many paths it was given', /1 path\(s\) given/.test(r.stdout), r.stdout);
  }
  {
    // The refusal must be about the ARGUMENTS, not about the tree being clean --
    // otherwise this file measures the state of the repo, not the gate.
    const r = run('backend/scripts/check_zindex.py', 'README.md');
    ok('...for two wrong paths as well, with the count moving', r.status === 2 &&
       /2 path\(s\) given/.test(r.stdout), r.status + ' ' + r.stdout);
  }
} finally {
  clean();
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
