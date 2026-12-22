#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_pivot_truncation_notice.cjs
 * Regression guard for the pivot's truncation notice (T1086 S3 + verify fix).
 * Run: node frontend/scripts/test_pivot_truncation_notice.cjs   (plain node, no framework)
 *
 * Why this test is about WORDING, not shapes. `meta.truncated` is raised by two
 * unrelated events: the month axis losing its oldest buckets (_MAX_BUCKETS) and
 * the group budget cutting groups (_MAX_ROWS). The notice read only that flag
 * and always printed the group sentence, so an axis trim announced
 * "Showing 90 of 90 groups - narrow the filter to see the rest" -- a count that
 * contradicts itself next to an instruction that cannot work. Measured live on
 * sandbox: ONE row dated outside a 240-month window is enough to trigger it.
 * Every layer underneath was correct, which is exactly why no data test caught it.
 *
 * Extracts the REAL function from source so it tracks the actual code.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

// T1654: read the widget's DIRECTORY. Measured: moving the marker this file
// looks for into a sibling -- behaviour identical, and what the function-size
// ratchet pushes a growing widget to do -- turned this red. The extraction below
// searches for a marker, so extra files are harmless; only the block it finds is
// ever evaluated.
const _pivotDir = path.join(SRC, 'widgets/Pivot');
const _pivotSrc = fs.readdirSync(_pivotDir).filter(f => /\.(js|jsx)$/.test(f)).sort()
  .map(f => fs.readFileSync(path.join(_pivotDir, f), 'utf8')).join(String.fromCharCode(10));
const lines = _pivotSrc.split(NL);
const i = lines.findIndex(l => l.startsWith('export function truncationNotice'));
if (i < 0) throw new Error('truncationNotice not found in widgets/Pivot/index.jsx');
let j = i;
while (j < lines.length && lines[j] !== '}') j++;
if (j >= lines.length) throw new Error('end of truncationNotice not found');
const src = lines.slice(i, j + 1).join(NL).replace(/^export /, '');
const truncationNotice = new Function(src + NL + '; return truncationNotice;')();

let failed = 0;
function check(name, got, pred) {
  const ok = pred(got);
  if (!ok) { failed++; console.error('FAIL ' + name + NL + '     got: ' + JSON.stringify(got)); }
  else console.log('pass ' + name);
}

// 1. Groups genuinely cut -> the group sentence, with the real numbers.
check('groups cut: names both counts',
  truncationNotice({ truncated: true, groupsShown: 87, groupsTotal: 90 }, 229),
  s => s.includes('87') && s.includes('90') && /groups/.test(s));

// 2. THE BUG: axis trimmed, every group shown. Must NOT claim "N of N groups",
//    and must NOT tell the reader to filter -- filtering cannot lengthen an axis.
const axisMsg = truncationNotice({ truncated: true, groupsShown: 90, groupsTotal: 90, axisTrimmed: true }, 240);
check('axis trim: does not print the self-contradicting "90 of 90 groups"',
  axisMsg, s => !/90 of 90/.test(s));
check('axis trim: does not say "groups" at all', axisMsg, s => !/groups/.test(s));
check('axis trim: does not ask for a filter', axisMsg, s => !/filter/i.test(s));
check('axis trim: names how many periods survived', axisMsg, s => s.includes('240'));

// 3. Truncated with no cause resolvable (older payload, no axisTrimmed flag and
//    nothing cut) -> a generic line, still never a false count.
const generic = truncationNotice({ truncated: true, groupsShown: 5, groupsTotal: 5 }, 12);
check('unknown cause: no false "5 of 5 groups"', generic, s => !/5 of 5/.test(s));

// 4. Backward compatibility: a pre-fix payload that really did cut groups still
//    reads correctly even though it carries no axisTrimmed key.
check('legacy payload with a real cut still reports it',
  truncationNotice({ truncated: true, groupsShown: 29, groupsTotal: 1090 }, 240),
  s => s.includes('29') && s.includes('1090'));

// 5. A missing axis length must not print "undefined".
check('no axis length: no "undefined" in the text',
  truncationNotice({ truncated: true, groupsShown: 3, groupsTotal: 3, axisTrimmed: true }, null),
  s => !/undefined|NaN|null/.test(s));

if (failed) { console.error(NL + failed + ' assertion(s) failed'); process.exit(1); }
console.log(NL + 'test_pivot_truncation_notice: all assertions passed');
