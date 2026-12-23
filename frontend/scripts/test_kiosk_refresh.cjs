#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_kiosk_refresh.cjs (T1534 S3)
 *
 * The kiosk reload rule, lifted from source and executed. This is the half of S3
 * that can be asserted without a browser -- the timer, the Wake Lock and the
 * banner are DOM, but WHETHER to reload is a decision, and it carries the maintainer's
 * answer of 2026-09-12 rather than a preference:
 *
 *   HOLD the refresh while a form is dirty, AND SAY SO.
 *   rejected: hold silently  -- a held kiosk looks exactly like a broken one.
 *   rejected: refresh anyway -- deletes work with no warning.
 *
 * ⚠ The rejected options settle something the question never asked, and it is
 * pinned here because the next reader will have good reasons to assume the
 * opposite: A KIOSK IS EDITABLE. Read-only would have made the second question
 * meaningless. A test that only checked "dirty blocks refresh" would not stop
 * somebody from making kiosk pages read-only and calling it a simplification --
 * so the FIRST assertion below is about the premise, not the rule.
 */
'use strict';
const path = require('path');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;
const SRC = path.join(__dirname, '..', 'src');

// Lift the real functions rather than restating them: a copy would agree with
// itself forever. This used to read the file and rewrite `export const` to
// `const` before handing it to `new Function`, which worked only for as long as
// kioskRefresh.js stayed a module with no imports -- the first `import` line it
// ever gains turns that lift into a SyntaxError about the source file, and
// `export { X }` would slip past the two regexes and take the symbol with it.
// loadModule follows imports and both export forms, so the harness survives the
// module being split or re-exported (T1661; the shape check_harness_anchor
// exists to stop).
const MODULE = path.join(SRC, 'utils', 'kioskRefresh.js');
const { refreshDecision, normaliseKiosk, switchKiosk, HELD_DIRTY, HELD_HIDDEN, HELD_EARLY, HELD_OFF,
        MIN_INTERVAL_S, MAX_INTERVAL_S, DEFAULT_INTERVAL_S } =
  require('./src_module.cjs').loadModule(MODULE);

// The parse is proved before it is used, and that assertion did not survive the
// change for free: the old one counted characters, but a destructure of a module
// that came back half-loaded yields `undefined` SILENTLY, and every `dec(...)`
// below would then throw a TypeError that reads like the kiosk rule is broken
// rather than like the lift is (KL-894 -- vacuous truth, one layer further in).
// So name what has to be there.
ok('kioskRefresh.js loaded through src_module (functions and constants, not text)',
   typeof refreshDecision === 'function' && typeof normaliseKiosk === 'function'
     && HELD_DIRTY === 'dirty' && HELD_HIDDEN === 'hidden'
     && HELD_EARLY === 'early' && HELD_OFF === 'off'
     && MIN_INTERVAL_S > 0 && MAX_INTERVAL_S > MIN_INTERVAL_S
     && DEFAULT_INTERVAL_S >= MIN_INTERVAL_S && DEFAULT_INTERVAL_S <= MAX_INTERVAL_S,
   'the module was renamed, reshaped, or no longer exports one of these names');

const base = { enabled: true, dirty: false, hidden: false, lastMs: 0, nowMs: 1e6, intervalMs: 60000 };
const dec = (over) => refreshDecision({ ...base, ...over });

// --- 0. THE PREMISE, before the rule ---------------------------------------
ok('a kiosk page with a dirty form is HELD, not refreshed -- i.e. editing on a '
   + 'kiosk is a real case, not an impossible one',
   dec({ dirty: true }).refresh === false && dec({ dirty: true }).held === HELD_DIRTY,
   'if this ever becomes "read-only, so the question is moot", read the header');

// --- 1. the hold that must be SAID -----------------------------------------
ok('...and it is ANNOUNCED, because a silent hold is indistinguishable from broken',
   dec({ dirty: true }).announce === true);
ok('dirty wins over the clock: the banner appears when typing starts, not one '
   + 'interval later when the loss would have happened',
   dec({ dirty: true, lastMs: 999999, nowMs: 1e6 }).held === HELD_DIRTY);

// --- 2. the holds that must stay QUIET -------------------------------------
ok('a background tab is held but NOT announced (nobody is there to read it)',
   dec({ hidden: true }).refresh === false && dec({ hidden: true }).held === HELD_HIDDEN
     && dec({ hidden: true }).announce === false);
ok('"not due yet" is not a hold worth saying either',
   dec({ lastMs: 990000, nowMs: 1e6 }).held === HELD_EARLY
     && dec({ lastMs: 990000, nowMs: 1e6 }).announce === false);
ok('a page that is not a kiosk never refreshes and never announces',
   dec({ enabled: false }).refresh === false && dec({ enabled: false }).held === HELD_OFF
     && dec({ enabled: false }).announce === false);

// --- 3. the ordinary case ---------------------------------------------------
ok('a clean, visible, due kiosk DOES refresh',
   dec({ lastMs: 0, nowMs: 60000 }).refresh === true && dec({ lastMs: 0, nowMs: 60000 }).held === null);
ok('exactly at the interval counts as due (>=, not >)',
   dec({ lastMs: 1000, nowMs: 61000 }).refresh === true);
ok('an interval of zero never fires rather than firing every tick',
   dec({ intervalMs: 0 }).refresh === false);

// --- 4. the stored flag -----------------------------------------------------
const N = normaliseKiosk;
ok('absent, junk and enabled:false are the SAME answer -- an ordinary page',
   [N(undefined), N(null), N('yes'), N({}), N({ enabled: 'true' }), N({ enabled: false })]
     .every(k => k.enabled === false),
   'a page whose kiosk block is malformed must not render as a kiosk with guessed numbers');
ok('a real flag survives with its interval', N({ enabled: true, intervalS: 300 }).intervalS === 300);
ok('an absurd interval is CLAMPED, not rejected -- a typo must not silently turn '
   + 'the page ordinary',
   N({ enabled: true, intervalS: 1 }).intervalS === MIN_INTERVAL_S
     && N({ enabled: true, intervalS: 99999 }).intervalS === MAX_INTERVAL_S
     && N({ enabled: true, intervalS: 1 }).enabled === true);
ok('a missing or unparsable interval falls back to the default',
   N({ enabled: true }).intervalS === DEFAULT_INTERVAL_S
     && N({ enabled: true, intervalS: 'soon' }).intervalS === DEFAULT_INTERVAL_S);
ok('keepAwake defaults ON (a wallboard that sleeps shows nothing) but can be turned off',
   N({ enabled: true }).keepAwake === true && N({ enabled: true, keepAwake: false }).keepAwake === false);

// -- T1693: WHICH unsaved state holds the kiosk --------------------------------
// the maintainer chose variant (c): the CHANGED CONTENT of an open editor, never the open
// editor itself. (b) was rejected because a click into a field and a walk away
// would freeze a hall screen, on the one surface where nobody clicks it back.
const V = require('./src_module.cjs').loadModule(
  require('path').join(__dirname, '..', 'src', 'utils', 'kioskDirtyValue.js'));

ok('typing something different is dirty', V.changedValue('Ala', null) === true);
ok('...and so is changing an existing value', V.changedValue('Ala', 'Ola') === true);
ok('an untouched field is NOT dirty', V.changedValue('Ala', 'Ala') === false);
// ⚠ The CLOSED-editor case is a property of the HOOK, not of changedValue: a null
// draft against a committed value IS a difference, and the hook must reject it
// before comparing. Asserted on the hook's own rule, restated here, because my
// first attempt wrote it as a malformed expression that passed over the defect --
// every record-detail field would have held the kiosk permanently.
const openEditorDirty = (a, b) => a !== null && V.changedValue(a, b);
ok('a CLOSED editor is not dirty even over a filled field (null = no editor)',
   openEditorDirty(null, 'Ala') === false);
ok('...and changedValue ALONE would have called that a change',
   V.changedValue(null, 'Ala') === true);
ok('an OPEN editor with nothing typed yet is not dirty either',
   openEditorDirty(null, null) === false);

// ⚠ THE REVERSE CONTROL, and it is the one that finds the defect: typing and then
// UNDOING must END the hold. "Typing raises the banner" passes over a broken
// comparison just as happily as over a correct one (KL-971, second floor).
ok('REVERSE: typed then cleared, against an ABSENT value -> hold ENDS',
   V.changedValue('', null) === false);
ok('REVERSE: typed then cleared, against an EMPTY value -> hold ENDS',
   V.changedValue('', '') === false);
ok('REVERSE: typed then restored to the original -> hold ENDS',
   V.changedValue('Ala', 'Ala') === false);
ok('an emptied list is not a change against an absent value',
   V.changedValue([], null) === false);

// MUTATION CONTROL: the naive comparison this rule exists to forbid would call
// "typed then cleared" a change, and the hold would never end.
const naive = (a, b) => a !== b;
ok('MUTATION: a plain !== WOULD hold forever after clearing a field',
   naive('', null) === true && V.changedValue('', null) === false);

// --- T1695: the TABLE CELL editor ------------------------------------------
//
// Same decision (c), a different surface, and a DIFFERENT predicate -- which is
// the whole reason this block exists rather than reusing the one above.
// `openEditorDirty` reads `a === null` as "no editor is open". A table cell is
// the one place that reading is wrong: clearing a cell that held text is the most
// deliberate edit on the surface, and it produces exactly that null. So the cell
// takes its open-ness as a FACT (`isEditing`, which TableBody.jsx:554 derives from
// editingCell matching this row and column) instead of inferring it.
// LOADED, not restated: `editorDirty` is the real exported predicate, so reverting
// the source makes every assertion below go red instead of quietly agreeing with a
// copy of itself. Proved by reverting it once and watching 8 assertions fail.
const cellDirty = V.editorDirty;
ok('T1695: editorDirty was loaded from source, not defined in this file',
   typeof V.editorDirty === 'function',
   'kioskDirtyValue.js no longer exports editorDirty -- every T1695 assertion below '
   + 'would throw rather than fail, which reads like a broken rule, not a broken lift');

ok('T1695: a cell nobody opened is not dirty, whatever the row holds',
   cellDirty(false, 'MINE-control-3754', 'MINE-control-3754') === false);
ok('T1695: opening a cell WITHOUT typing does not hold -- this is (c), not (b)',
   cellDirty(true, 'MINE-control-3754', 'MINE-control-3754') === false);
ok('T1695: the first different character holds',
   cellDirty(true, 'MINE-control-3754x', 'MINE-control-3754') === true);
ok('T1695: REVERSE -- typed then restored to the original, the hold ENDS',
   cellDirty(true, 'MINE-control-3754', 'MINE-control-3754') === false);

// ⚠ THE CASE THAT FORCED A SECOND HOOK. Under openEditorDirty this reads as "no
// editor is open" and the kiosk reloads over a cell the person just emptied on
// purpose. Under cellDirty it holds, because open-ness was asked, not inferred.
ok('T1695: CLEARING a cell that held text HOLDS -- a null value is not a closed editor',
   cellDirty(true, null, 'MINE-control-3754') === true);
ok('T1695: CONTROL -- the record-detail predicate gets that same case WRONG, which '
   + 'is why the cell does not use it',
   openEditorDirty(null, 'MINE-control-3754') === false);

// Emptying a cell that was ALREADY empty is not an edit (KL-971, both surfaces).
ok('T1695: an empty cell left empty does not hold',
   cellDirty(true, '', null) === false);

// MUTATION CONTROL: variant (b) -- "an open editor is dirty" -- was rejected
// because a warehouse click and a walk away would freeze a hall screen for good.
// Restore it here and the second assertion above goes red.
const variantB = (open) => !!open;
ok('T1695: MUTATION -- variant (b) WOULD hold on a mere click, with nothing typed',
   variantB(true) === true
     && cellDirty(true, 'MINE-control-3754', 'MINE-control-3754') === false);

// T2523: what the switch in Page settings stores, read back as the page reads it.
const off = normaliseKiosk(null);
ok('T2523: a page switched to kiosk keeps the screen awake', normaliseKiosk(switchKiosk(off, true)).keepAwake === true);
ok('T2523: MUTATION -- the old patch {...k, enabled: true} did not', normaliseKiosk({ ...off, enabled: true }).keepAwake === false);
const mine = { enabled: true, intervalS: 300, keepAwake: false };
ok('T2523: switched off by hand it stays off', normaliseKiosk(mine).keepAwake === false && normaliseKiosk(mine).intervalS === 300);
ok('T2523: switching kiosk off is no kiosk', normaliseKiosk(switchKiosk(mine, false)).enabled === false);

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
