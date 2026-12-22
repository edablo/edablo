#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_seam_scan.cjs (T1691) -- the seam scanner, on cases whose answer is known
 * because a human already made the cut and the result is on `dev`.
 *
 * ⚠ The point is NOT that the tool ranks the right window first. It does not,
 * and that is the tool's own stated property (a filter, not a ranking). What is
 * asserted is that the seam a person chose and shipped IS IN THE SET the tool
 * returns, with the same boundaries and the same coupling counts -- and that a
 * window the tool scores BETTER is the one T1678 rejected by hand. A harness
 * that demanded first place would be asserting something the tool disclaims.
 */
'use strict';
const { execFileSync } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const SCAN = path.join(__dirname, 'seam_scan.cjs');
const REPO = path.join(__dirname, '..', '..');

const run = (args) => {
  try {
    return execFileSync(process.execPath, [SCAN].concat(args), { encoding: 'utf8', cwd: REPO });
  } catch (e) { return (e.stdout || '') + (e.stderr || ''); }
};

// --- the T1678 file, as it stood BEFORE the cut ---------------------------
// Taken from git rather than kept as a fixture: a copy would drift, and the
// commit is the thing the assertion is about.
let pre = '';
try {
  pre = execFileSync('git', ['show', 'dd15bbd9^:frontend/src/hooks/usePageEditor.js'],
    { encoding: 'utf8', cwd: REPO, maxBuffer: 8 << 20 });
} catch (e) { pre = ''; }
// ⚠ A SKIP, not a failure, and not silence either. The case this harness is
// built on lives in git history, so a shallow clone or a rewritten history would
// make every assertion below VACUOUS -- and a harness that went green on that
// would be asserting nothing while looking identical to one that passed. Failing
// instead would redden CI for the whole fleet over something no commit caused.
// So: say it out loud, count it apart, and let the run stay green while the
// count of skips is visible. (CI checks out with fetch-depth: 0, so this is the
// unlikely branch, which is exactly why it is worth stating rather than assuming.)
const HAVE_PRE = pre.split('\n').length > 1000;
if (!HAVE_PRE) {
  R.skip('the pre-T1678 usePageEditor.js could not be read from git',
    'every assertion about the known case is SKIPPED -- shallow clone or rewritten history');
} else {
  ok('the pre-T1678 usePageEditor.js is reachable from git (1021 lines)',
     true, '');
}

if (HAVE_PRE) {
  const tmp = path.join(os.tmpdir(), 'seamscan_pre1678_' + process.pid + '.js');
  fs.writeFileSync(tmp, pre);
  const out = run([tmp, '--min', '100', '--max', '175', '--top', '600']);

  ok('it parses a real 1021-line hook and finds windows',
     /window\(s\) with ZERO downward references/.test(out), out.slice(0, 200));

  // The cut that was actually shipped, to the line.
  ok('the seam a human chose and shipped (281-437) is in the set, with ONE name out',
     /lines 281-437 {2}\(157 lines\) {2}in=9 out=1/.test(out),
     'not found; rows: ' + (out.match(/lines \d+-\d+[^\n]*/g) || []).slice(0, 3).join(' | '));

  // Leading comments belong with the statement under them. Without that the
  // window starts at 289 and the subsystem's own explanation stays behind.
  ok('the window starts at the COMMENT (281), not at the first statement (289)',
     /lines 281-437/.test(out) && !/lines 289-437 {2}\(149/.test(out),
     'a 289-starting row is still present, so leading comments are not being taken');

  // The trap the tool exists to survive being read as a ranking.
  const rows = (out.match(/lines (\d+)-(\d+) {2}\((\d+) lines\) {2}in=(\d+) out=(\d+)/g) || []);
  const first = rows[0] || '';
  ok('a window OTHER than the shipped one scores better -- i.e. the order is not the answer',
     first && !/lines 281-437/.test(first),
     'the shipped seam ranked first, which would make the "filter, not ranking" warning untestable');

  // ⚠ A SEPARATE, SMALL RUN for the warnings, and the reason is a failure this
  // harness had in CI (021a9722): these two assertions went red there while the
  // row assertions above passed on the SAME captured output -- i.e. the rows
  // arrived and the tail did not. The rest of this harness needs `--top 600`
  // (600 rows, ~260 KB) to find a window deep in the list; the warnings need
  // none of it. Asserting them against the big run made them depend on the
  // whole output surviving, which is a property of the run, not of the tool.
  const small = run([tmp, '--min', '100', '--max', '175', '--top', '3']);
  ok('the output says so itself, in the tool rather than the ticket',
     /FILTER FOR CANDIDATES, NOT A RANKING/.test(small), 'warning missing from output');
  ok('and it names what it cannot answer (coupling is not cohesion)',
     /coupling, and coupling is not cohesion/.test(small), 'limits missing from output');


  fs.unlinkSync(tmp);
}

// --- refusals: a gate that cannot answer must not answer 0 ----------------
const missing = run([path.join(os.tmpdir(), 'seam_scan_no_such_file_' + process.pid + '.js')]);
ok('an unreadable file is a refusal, not "no seams"',
   /cannot read/.test(missing), missing.slice(0, 160));

const bad = path.join(os.tmpdir(), 'seamscan_bad_' + process.pid + '.js');
fs.writeFileSync(bad, 'function broken( {\n  const = ;\n');
const badOut = run([bad]);
ok('a parse error says it is a parse error, naming the line',
   /cannot parse/.test(badOut) && /line \d+/.test(badOut), badOut.slice(0, 160));
fs.unlinkSync(bad);

const tiny = path.join(os.tmpdir(), 'seamscan_tiny_' + process.pid + '.js');
fs.writeFileSync(tiny, 'export function f() {\n  const a = 1;\n  return a;\n}\n');
const tinyOut = run([tiny]);
ok('a function too small to slide a window over says THAT, rather than "no seams found"',
   /nothing to slide a window over/.test(tinyOut), tinyOut.slice(0, 160));
fs.unlinkSync(tiny);

console.log('\n' + R.pass + ' passed, ' + R.fail + ' failed'
  + (R.skipped ? ', ' + R.skipped + ' SKIPPED (nothing was checked there)' : ''));
process.exit(R.fail ? 1 : 0);
