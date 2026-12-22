#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_pointer_gesture_cleanup.cjs (T1462)
 *
 * A drag loop that listens for `pointermove` on window/document must also listen
 * for `pointercancel`, because that is the ending a phone actually produces: the
 * system takes the pointer away for a notification, an edge swipe, or a second
 * finger arriving for a pinch. Without it the drag state and both listeners
 * survive the gesture and the thing being dragged stays glued to the finger
 * until some unrelated pointerup. KL-655 names this trap; T1462 closed the last
 * open instance (FilePreviewModal's image pan).
 *
 * WHY A GATE AND NOT A LINE IN A TICKET: the audit found this one by grepping
 * for the word, which is why the fix has to be checked the same way -- the next
 * drag loop someone writes will be correct on the day it is written and will
 * grow a `pointerup` twin six months later. The list below is every file that
 * attaches a MOVE listener to window or document; each must attach a cancel too.
 *
 * EXEMPT, and each for a measured reason rather than a hunch -- these attach a
 * move listener to a shared target but do NOT end their gesture on pointerup, so
 * a missing pointercancel leaks nothing. They are listed by name so that a file
 * which stops qualifying fails this gate instead of quietly joining them.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
// T1606: one reporter, and one rule -- truncate the ENTRY, never the COUNT.
// The copy that stood here cut `extra` at 240 characters, and `extra` is where a
// rule puts its LIST of violations: fourteen findings printed as four and a half,
// with nothing to say the rest existed.
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const EXEMPT = {
  // The listener's life is the dnd-kit drag itself (`active`), not a pointerup:
  // when the gesture is cancelled dnd-kit flips active and the effect cleans up.
  'components/pointerDrag.jsx': 'listener scoped to the dnd-kit `active` flag, not to pointerup',
  // Ends through its own cleanup(), which the escape handler and a two-frame
  // watchdog both call -- a cancelled gesture is torn down by those, not by an
  // event listener.
  'components/crossSectionDrag.jsx': 'gesture ends through cleanup() + escape watchdog',
};

const walk = (dir, out = []) => {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.(js|jsx)$/.test(e.name)) out.push(p);
  }
  return out;
};

const offenders = [];
for (const file of walk(SRC)) {
  const src = fs.readFileSync(file, 'utf8');
  // Only listeners on a SHARED target: an element-scoped listener dies with its
  // element, so it cannot outlive the gesture the way these can.
  const shared = /(window|document)\.addEventListener\(\s*['"]pointermove['"]/.test(src);
  if (!shared) continue;
  const rel = path.relative(SRC, file).split(path.sep).join('/');
  if (EXEMPT[rel]) continue;
  if (!/pointercancel/.test(src)) offenders.push(rel);
}
ok('every window/document pointermove loop also handles pointercancel',
   offenders.length === 0, offenders.join(', '));

// The exemptions may only ever SHRINK by a file being fixed, never by a file
// being added: an entry that no longer matches its reason is an error, so the
// next author cannot quietly park a new loop here.
for (const [rel, why] of Object.entries(EXEMPT)) {
  const p = path.join(SRC, rel);
  ok('exempt file still exists: ' + rel, fs.existsSync(p), 'delete the entry too');
  if (!fs.existsSync(p)) continue;
  const src = fs.readFileSync(p, 'utf8');
  ok('...and still lacks pointercancel (else the exemption is dead): ' + rel,
     !/pointercancel/.test(src), 'it handles pointercancel now -- remove it from EXEMPT (' + why + ')');
}

// The instance T1462 fixed, named so a revert is unambiguous rather than merely
// counted by the sweep above.
const fp = fs.readFileSync(path.join(SRC, 'components/FilePreviewModal.jsx'), 'utf8');
ok('FilePreviewModal arms pointercancel with pointerup',
   /addEventListener\('pointercancel', handlePointerUp\)/.test(fp), 'not armed');
ok('...and disarms it in the same handler',
   /removeEventListener\('pointercancel', handlePointerUp\)/.test(fp), 'armed but never removed');

console.log('\n=== ' + R.pass + ' passed, ' + R.fail + ' failed ===');
process.exit(R.fail ? 1 : 0);
