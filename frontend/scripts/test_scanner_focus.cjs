// SPDX-License-Identifier: AGPL-3.0-or-later
// test_scanner_focus.cjs — T1470
//
// The claim under test: a USB scanner works without a mouse. It IS a keyboard —
// it types the code and sends Enter — so the code field must already hold focus,
// or the scan lands nowhere and nothing on screen says so. The widget built an
// inputRef and attached it, then never called .focus() once: the ref looked like
// the feature and was only half of it.
//
// Focus rules this pins, each of which was a decision, not an accident:
//   * taken on mount only when the camera is NOT the declared way in;
//   * taken back at every point a scan cycle ENDS (lookup, append, dismiss);
//   * NEVER taken when the cycle ended by opening a record — the record modal is
//     where the viewer is looking;
//   * never stolen from whatever already holds it, unless this widget's own
//     cycle just ended (the `force` argument);
//   * without scrolling the page, so a Scanner below the fold stays below it.
//
// Run: node frontend/scripts/test_scanner_focus.cjs
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src', 'widgets', 'Scanner', 'index.jsx');
const s = fs.readFileSync(SRC, 'utf8');

let pass = 0;
const fails = [];
const ok = (cond, what) => { if (cond) pass++; else fails.push(what); };

// the body of a named function/const, from its declaration to the line that closes it
function block(from, to) {
  const a = s.indexOf(from);
  if (a < 0) return '';
  const b = s.indexOf(to, a);
  return b < 0 ? s.slice(a) : s.slice(a, b);
}

// ── 1. the helper exists and is the ONLY thing that focuses
ok(/const focusInput = useCallback\(/.test(s), 'focusInput() exists');
const focusCalls = (s.match(/\.focus\(/g) || []).length;
const inHelper = (block('const focusInput = useCallback(', '\n  const remember').match(/\.focus\(/g) || []).length;
// Counting `.focus(` is not enough: the helper itself contains one, so a widget
// that DEFINES focusInput and never calls it would pass. The defect T1470 fixes
// is exactly that shape — an inputRef built, attached, and never used — so the
// assertion counts CALL SITES of the helper instead.
// The declaration reads `const focusInput = useCallback(`, so it does NOT match
// `focusInput(` -- every match here is a real call. (The first draft subtracted
// one for the declaration and reported 3 where there are 4: an off-by-one that
// would have hidden a missing call site rather than a spurious one.)
const callSites = (s.match(/focusInput\(/g) || []).length;
ok(callSites >= 4, `focusInput() is actually called (found ${callSites} call site(s); mount, lookup, append, dismiss)`);
ok(focusCalls === inHelper,
   `every .focus() goes through focusInput() — found ${focusCalls - inHelper} loose call(s)`);

// ── 2. it does not scroll the page, and does not steal a live caret
const helper = block('const focusInput = useCallback(', '\n  const remember');
ok(/preventScroll:\s*true/.test(helper), 'focus is taken with preventScroll (a Scanner below the fold must not scroll the page)');
ok(/document\.activeElement/.test(helper), 'focusInput checks who holds focus before taking it');
ok(/if \(!force &&/.test(helper), 'the check is skipped only for a forced call (this widget just finished a scan)');

// ── 3. on mount: focus when the camera is NOT the way in — and only then
const mount = block('if (!startOnLoad && !setupIssue) focusInput()', ';');
ok(mount.length > 0, 'mount focuses the field when startOnLoad is off');
ok(!/if \(startOnLoad[^)]*\) focusInput/.test(s), 'mount does NOT focus the field when the camera auto-starts');

// ── 4. every ending of a scan cycle pulls focus back, except the one that must not
const lookup = block('const lookup = useCallback(', 'handleRef.current = lookup');
ok(/openedRecord = true/.test(lookup), 'lookup marks the ending that opened a record');
ok(/if \(!openedRecord\) focusInput\(true\)/.test(lookup), 'lookup returns focus unless it opened a record');
const append = block('const append = async ()', '// ── Camera');
ok(/if \(!openedRecord\) focusInput\(true\)/.test(append), 'append returns focus unless it opened a record');
ok(/setHit\(null\); focusInput\(true\)/.test(s), 'dismissing the hit card returns focus');
// The rule that is easy to "fix" wrongly: opening a record must NOT pull focus
// back out of the modal the viewer is now looking at.
ok(!/openRecord\([^)]*\);\s*focusInput/.test(s), 'opening a record does not yank focus back into the scanner');

// ── 5. the toolbar leads with what the device actually scans with
ok(/const usbFirst = !isTouchUI\(\)/.test(s), 'usbFirst is decided by isTouchUI(), not by a host or a width');
ok(/order-first/.test(s) && /order-last/.test(s), 'the toolbar reorders instead of duplicating the markup');
ok(/camOn \|\| usbFirst \? 'border border-line/.test(s), 'the camera button steps back to secondary when USB leads');
ok(/import \{ isTouchUI \}/.test(s), 'isTouchUI is imported from the shared helper, not re-derived');

console.log(fails.length ? `FAIL ${fails.length}/${pass + fails.length}` : `PASS ${pass}/${pass}`);
for (const f of fails) console.log('  ✗ ' + f);
process.exit(fails.length ? 1 : 0);
