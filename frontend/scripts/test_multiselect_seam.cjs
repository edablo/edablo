#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_multiselect_seam.cjs (T1479 action 5)
 *
 * NAME KEPT although it now covers TWO seams of the record designer -- the
 * multi-selection and the format clipboard. Renaming a guard breaks references
 * that are not visible from the file (KL-750); the header says what it covers.
 *
 * RecordLayoutDesigner is the largest single function in the tree -- 1335 lines,
 * sitting exactly on its own cap, which means nothing can be added to it until
 * something leaves. The multi-selection left first: WHICH widgets are selected
 * together, and the four operations that act on all of them.
 *
 * What this guards is not the split. It is the three things a split of this shape
 * breaks without failing anything else:
 *
 *  1. THE STATE FOLLOWING ITS READERS. `multiSel` was declared 550 lines above
 *     its first use. It belongs to the hook because nothing ABOVE the call site
 *     reads it -- if that stops being true, the hook is the wrong home and the
 *     designer will be reading a selection that is one render behind.
 *  2. A RETURNED KEY NOBODY TAKES. `widgetScope` seeds a fresh selection inside
 *     toggleMultiSelect and has no reader outside; returning it would be a key
 *     nobody reads, which is the debt this ticket keeps removing one boundary at
 *     a time. eslint caught it once, on the day of the move; it will not be
 *     watching the next person.
 *  3. THE CLIPBOARD READER STAYING PUT. `_clipWidgets` sits directly under the
 *     copy operation and looks like part of it. It normalises a clipboard entry
 *     on the way IN, and the paste path uses it with no selection at all. Moving
 *     it would put the reader of a clipboard inside the module about selecting.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const { freeNames, objectReturnKeys, destructuredKeys, stripComments } = require('./lib/freeVars.cjs');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const HOOK = 'components/recordDesigner/useMultiSelect.js';
const OWNER = 'components/RecordLayoutDesigner.jsx';
const hook = read(HOOK);
const owner = read(OWNER);
// Assertions run on CODE. Both files explain themselves at length, and a guard
// that reads its own documentation produces findings nobody can act on -- which
// is how a guard gets ignored. (Measured here: `_clipWidgets` was reported as
// having moved into the hook, because the hook's header says it did not.)
const hookCode = stripComments(hook);
const ownerCode = stripComments(owner);

// ── 1. the seam is closed ───────────────────────────────────────────────────
ok('useMultiSelect reads nothing it is not given', freeNames(hook).length === 0,
   freeNames(hook));

// ── 2. what it promises is what the designer takes ──────────────────────────
{
  const promised = objectReturnKeys(hook, 'useMultiSelect');
  const taken = destructuredKeys(owner, 'useMultiSelect');
  ok('the hook returns a plain object literal', Array.isArray(promised),
     'a spread makes the promise unreadable, and this check with it');
  ok('the designer takes something', taken.length > 3, taken.length);
  ok('every key the designer takes is promised',
     taken.every(k => (promised || []).includes(k)),
     taken.filter(k => !(promised || []).includes(k)));
  ok('and nothing is promised that the designer does not take',
     (promised || []).every(k => taken.includes(k)),
     (promised || []).filter(k => !taken.includes(k)));
}

// ── 3. the state lives with its readers ─────────────────────────────────────
{
  ok('the hook owns the selection state', /useState\(\{ scope: null, ids: new Set\(\) \}\)/.test(hookCode),
     'multiSel is no longer declared here');
  ok('...and the designer does not declare it again',
     !/const \[multiSel/.test(ownerCode), 'the designer declares its own -- two selections, one screen');
  // NOT asserted here: "nothing above the call reads multiSel". `openSetup` is
  // defined 200 lines above and reads it -- inside a function BODY, so the read
  // happens at click time and is safe. Separating that from a read during scope
  // initialisation needs the scope analysis that check_use_before_define already
  // does tree-wide, and a weaker copy of an existing gate is worse than none: it
  // fails on correct code and teaches people to skip it.
  ok('the designer still passes the hook everything it needs',
     /useMultiSelect\(\{[\s\S]{0,400}?_geomById,/.test(ownerCode),
     'the argument object lost a member -- a batch operation would act on the wrong set');
}

// ── 4. the clipboard reader stayed behind ───────────────────────────────────
ok('_clipWidgets is still in the designer, not in the hook',
   /_clipWidgets/.test(ownerCode) && !/_clipWidgets/.test(hookCode),
   'the paste path uses it with no selection at all');

// ── 5. the four batch operations are all there ──────────────────────────────
for (const fn of ['clearMultiSel', 'toggleMultiSelect', 'handleMultiDuplicate',
                  'handleMultiDelete', 'handleMultiCopyToClipboard']) {
  ok('the hook defines ' + fn, new RegExp('const ' + fn + '\\s*=').test(hookCode), 'missing');
}
ok('a batch delete still takes ONE undo snapshot for the whole set, not one each',
   /snapshot\('discrete'[\s\S]{0,200}?ids\.forEach\(id => removeWidget\(id, \{ skipSnapshot: true \}\)\)/.test(hookCode),
   'skipSnapshot is gone: Ctrl+Z would undo the deletions one by one');
ok('...and so does a batch duplicate',
   /snapshot\('discrete'[\s\S]{0,200}?ids\.forEach\(id => duplicateWidget\(id, \{ skipSnapshot: true \}\)\)/.test(hookCode),
   'skipSnapshot is gone on duplicate');

// ── the SECOND seam: the format clipboard ───────────────────────────────────
{
  const FMT = 'components/recordDesigner/useFormatClipboard.js';
  const fmt = read(FMT);
  const fmtCode = stripComments(fmt);

  ok('useFormatClipboard reads nothing it is not given', freeNames(fmt).length === 0, freeNames(fmt));

  const promised = objectReturnKeys(fmt, 'useFormatClipboard');
  const taken = destructuredKeys(ownerCode, 'useFormatClipboard');
  ok('the format hook returns a plain object literal', Array.isArray(promised), 'a spread hides the promise');
  ok('the designer takes what it promises, and only that',
     Array.isArray(promised) && taken.length > 0 &&
     taken.every(k => promised.includes(k)) && promised.every(k => taken.includes(k)),
     'promised ' + JSON.stringify(promised) + ' taken ' + JSON.stringify(taken));
  ok('the hook owns the clipboard state', /useState\(null\)/.test(fmtCode) && !/const \[fmtClip/.test(ownerCode),
     'fmtClip is declared in the designer again');

  // The two properties that read as details and are not.
  // COMPUTED, STORED and READ -- three separate steps, and my first version of
  // this assertion checked only the first and the third. The mutation that
  // dropped `size` from the clipboard object passed it: the value was still
  // measured and still read, just never put anywhere in between.
  ok('the SIZE travels with the format',
     /\{ w: g\.w, h: g\.h \}/.test(fmtCode) &&
     /setFmtClip\(\{[\s\S]{0,200}?\bsize\b/.test(fmtCode) &&
     /fmtClip\.size/.test(fmtCode),
     'copying a format no longer carries the grid box -- a paste stops resizing the target');
  ok('...and the resize is folded into the SAME undo step as the config write',
     /patchConfig\([\s\S]{0,300}?_resizeById\(/.test(fmtCode),
     'the resize left the config write: one paste, two undo steps');
  ok('a paste inside a 2+ multi-selection applies to the whole selection',
     /multiSel\.ids\.has\(id\) && multiSel\.ids\.size >= 2/.test(fmtCode),
     'the two clipboards stopped meeting: a paste onto a selected widget hits only that one');
  ok('...which is why the format hook is given the selection',
     /multiSel/.test(fmtCode) && /multiSel,/.test(ownerCode),
     'multiSel is no longer passed -- the line above cannot work');
  ok('the type gate survives: format pastes only onto the SAME widget type',
     /w\.type !== fmtClip\.widgetType/.test(fmtCode),
     'a number format could now be pasted onto an attachment widget');
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
