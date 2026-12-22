#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_popovers.cjs (T1479 action 4)
 *
 * `CalendarWidget` is 1079 lines in one function, on its own cap. The toolbar's
 * three popovers left first: the scale menu with its two draft inputs, the
 * weekend menu, and the jump-to-date picker. The day popover ("+N more")
 * followed as its own hook, and section 5 guards it HERE rather than in a file
 * of its own, because the point of it is the CONTRAST: the three toolbar menus
 * flip on a fixed size they know in advance, and the day popover cannot -- it
 * has to measure. Split across two files, that reads as inconsistency.
 *
 * What this guards is the three things that were TRUE of all of them and
 * invisible while they sat 400 lines apart:
 *
 *  1. ANCHORING IS THE SAME ARITHMETIC. Measure the button, clamp to the
 *     viewport, and flip ABOVE it when the menu would not fit below. Only the
 *     constants differ. A menu that loses the flip opens off the bottom of the
 *     screen on a short window -- visible to a user, invisible to every gate.
 *  2. ESCAPE GOES THROUGH THE SHARED STACK, not a local key handler, so the
 *     topmost surface wins. A local handler would close the calendar's menu
 *     while a modal above it stayed open.
 *  3. THE WEEKEND MENU CLOSES ON A REPAINT AND THE OTHER TWO DO NOT, which reads
 *     like an omission and is not: a repaint moves the BUTTON, so an anchored
 *     menu would sit next to nothing -- but changing the scale is exactly what a
 *     person does WHILE the scale menu is open, so closing it there would fight
 *     the user. The asymmetry is pinned so it cannot be "tidied" either way.
 *
 * And the drafts: `customDraft` / `customWDraft` hold what has been TYPED and not
 * applied, and are cleared when the menu OPENS -- otherwise a half-typed value
 * from last time applies on the next open.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
const { freeNames, objectReturnKeys, destructuredKeys, stripComments } = require('./lib/freeVars.cjs');
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

const HOOK = 'widgets/Calendar/useToolbarPopovers.js';
const hook = read(HOOK);
const code = stripComments(hook);
const widget = stripComments(read('widgets/Calendar/index.jsx'));

ok('useToolbarPopovers reads nothing it is not given', freeNames(hook).length === 0, freeNames(hook));

{
  const promised = objectReturnKeys(hook, 'useToolbarPopovers');
  const taken = destructuredKeys(widget, 'useToolbarPopovers');
  ok('the hook returns a plain object literal', Array.isArray(promised), 'a spread hides the promise');
  ok('the widget takes only what is promised',
     taken.length > 5 && taken.every(k => (promised || []).includes(k)),
     taken.filter(k => !(promised || []).includes(k)));
  ok('and nothing is promised that the widget does not take',
     (promised || []).every(k => taken.includes(k)),
     (promised || []).filter(k => !taken.includes(k)));
}

// ── 1. the anchoring arithmetic, per menu ───────────────────────────────────
for (const [name, opener] of [['scale', 'openScaleMenu'], ['weekend', 'openWkndMenu']]) {
  const i = code.indexOf('const ' + opener);
  const body = i < 0 ? '' : code.slice(i, i + 500);
  ok(`the ${name} menu measures its own button`, /getBoundingClientRect\(\)/.test(body), opener + ' not found or not measuring');
  ok(`...clamps to the viewport`, /Math\.max\(8, Math\.min\(/.test(body), 'the clamp is gone: the menu can open off the right edge');
  ok(`...and flips ABOVE the button when it would not fit below`,
     /window\.innerHeight\)\s*\?\s*Math\.max\(8, r\.top - H\)/.test(body),
     'the flip is gone: on a short window the menu opens off the bottom');
}

// ── 2. escape through the shared stack ──────────────────────────────────────
ok('all three popovers close on Escape', (code.match(/useEscapeKey\(/g) || []).length >= 3,
   (code.match(/useEscapeKey\(/g) || []).length + ' escape wirings for three popovers');
ok('...through the shared stack, not a local key handler',
   !/addEventListener\(\s*['"]keydown/.test(code),
   'a local keydown listener would close this menu while a modal above it stays open');

// ── 3. the repaint rule, and its deliberate asymmetry ───────────────────────
ok('the weekend menu closes on a repaint',
   /useEffect\(\(\) => \{ setWkndMenu\(null\); \}, \[cursor, size, scale, customDays, customWeeks\]\)/.test(code),
   'a repaint moves its button and the menu would sit next to nothing');
ok('...and the scale menu deliberately does NOT',
   !/setScaleMenu\(null\); \}, \[cursor/.test(code),
   'the scale menu now closes on a repaint -- it would shut itself the moment the user changes the scale in it');

// ── 4. the drafts are cleared on OPEN, not only on apply ────────────────────
{
  const i = code.indexOf('const openScaleMenu');
  const body = code.slice(i, i + 500);
  ok('opening the scale menu clears both drafts',
     /setCustomDraft\(null\)/.test(body) && /setCustomWDraft\(null\)/.test(body),
     'a half-typed value from last time would apply on the next open');
}
ok('applying a custom scale clears its own draft',
   /applyCustom[\s\S]{0,200}?setCustomDraft\(null\)/.test(code) &&
   /applyCustomWeeks[\s\S]{0,200}?setCustomWDraft\(null\)/.test(code),
   'the draft outlives the value it wrote');


// ── 5. the day popover: same family, deliberately different arithmetic ───────
// It is portalled because every day cell is overflow-hidden -- an inline popover
// would be clipped by the very cell that could not fit the events it exists to
// show -- and portalled means bounded by the VIEWPORT, so its geometry has to be
// measured rather than assumed.
{
  const DAY = 'widgets/Calendar/useDayPopover.js';
  const dayRaw = read(DAY);
  const day = stripComments(dayRaw);

  ok('useDayPopover reads nothing it is not given', freeNames(dayRaw).length === 0, freeNames(dayRaw));
  {
    const promised = objectReturnKeys(dayRaw, 'useDayPopover');
    const taken = destructuredKeys(widget, 'useDayPopover');
    ok('the day popover returns a plain object literal', Array.isArray(promised), 'a spread hides the promise');
    ok('the widget takes exactly what it promises',
       taken.length === 3 && taken.every(k => (promised || []).includes(k)) &&
       (promised || []).every(k => taken.includes(k)),
       'promised ' + (promised || []).join(',') + ' / taken ' + taken.join(','));
  }

  const i = day.indexOf('const openDayPop');
  const body = i < 0 ? '' : day.slice(i, day.indexOf('}, [i18n.language]);', i));
  ok('openDayPop measures the button that opened it', /getBoundingClientRect\(\)/.test(body), 'no rect measured');

  // The first cut guessed a fixed height while the box could grow to 60vh, so it
  // decided "fits below", anchored there, and ran off the screen.
  ok('the height cap comes from the VIEWPORT, not a constant',
     /window\.innerHeight \* 0\.6/.test(body), 'a fixed pixel guess is back');
  ok('...and the room below/above is measured from the rect',
     /window\.innerHeight - r\.bottom/.test(body) && /r\.top - M/.test(body),
     'the free space is assumed rather than measured');
  ok('...so the popover can never exceed the room it measured',
     /Math\.min\(cap, flip \? above : below\)/.test(body),
     'maxHeight no longer clamps to the measured side -- the inner scroller stops engaging');

  // THIS is where it differs from the three toolbar menus, which flip on a size
  // they know in advance.
  ok('the flip happens only when ABOVE genuinely offers more',
     /below < Math\.min\(cap, above\)/.test(body),
     'flipping on `below < cap` moves the popover into a space just as cramped');

  ok('width follows the trigger with a readable floor',
     /Math\.max\(r\.width, 260\)/.test(body),
     'a popover narrower than the cell that opened it reads as a different control');
  ok('...and is clamped to the viewport', /window\.innerWidth - 2 \* M/.test(body), body.slice(0, 80));

  // The KL-757 inverse. Nulling the whole object is correct HERE precisely
  // because every field is rebuilt on open; a guard that only checked "close
  // nulls the state" would pass on the broken shape too, so check the REBUILD.
  for (const k of ['key', 'label', 'x', 'y', 'w', 'maxH']) {
    ok(`opening rebuilds ${k}`, new RegExp('setDayPop\\(\\{[\\s\\S]{0,200}?\\b' + k + '\\b').test(body),
       `${k} survives from the previous open -- closing may not null the object then (KL-757)`);
  }
  ok('closing is a plain reset of the whole object',
     /const closeDayPop = useCallback\(\(\) => setDayPop\(null\), \[\]\)/.test(day),
     'closing keeps part of the anchor: either rebuild it all on open, or keep it all');

  ok('a repaint closes it -- its anchor cell has moved',
     /useEffect\(\(\) => \{ setDayPop\(null\); \}, \[cursor, weekendMode, size, scale, customDays, customWeeks\]\)/.test(day),
     'the popover stays open next to a cell that is no longer there');
  ok('Escape closes it through the shared stack',
     /useEscapeKey\(/.test(day) && !/addEventListener\(\s*['"]keydown/.test(day),
     'a local keydown listener would close this while a modal above it stays open');

  // The widget must close it through the hook, not by reaching for a setter.
  ok('the widget closes it through closeDayPop only',
     /onMouseDown=\{closeDayPop\}/.test(widget) && /onClick=\{closeDayPop\}/.test(widget) &&
     !/setDayPop/.test(widget),
     'index.jsx still drives the popover state directly');
}


// ── 6. the chip menu: one rule, not four copies of it ───────────────────────
// The fourth surface is the right-click menu on an event chip and the delete
// confirmation behind it. Its seam is the only one here that did not just move
// lines: four handlers each read the row, closed the surface, and then acted --
// and written in the obvious order instead (close, then act on ctxMenu.row)
// they still WORK, purely because ctxMenu is captured in the closure. They stop
// working the moment the row is read from a ref, or from state after an await.
// `takeMenuRow()` / `takeConfirmRow()` make the wrong order unwritable.
{
  const MENU = 'widgets/Calendar/useChipMenu.js';
  const menuRaw = read(MENU);
  const menu = stripComments(menuRaw);

  ok('useChipMenu reads nothing it is not given', freeNames(menuRaw).length === 0, freeNames(menuRaw));
  {
    const promised = objectReturnKeys(menuRaw, 'useChipMenu');
    const taken = destructuredKeys(widget, 'useChipMenu');
    ok('the chip menu returns a plain object literal', Array.isArray(promised), 'a spread hides the promise');
    ok('the widget takes exactly what it promises',
       taken.length === 8 && taken.every(k => (promised || []).includes(k)) &&
       (promised || []).every(k => taken.includes(k)),
       'promised ' + (promised || []).join(',') + ' / taken ' + taken.join(','));
  }

  // THE RULE, read as an order rather than as the presence of lines.
  for (const [name, src, close] of [['takeMenuRow', 'ctxMenu?.row', 'setCtxMenu(null)'],
                                    ['takeConfirmRow', 'const row = confirmDel', 'setConfirmDel(null)']]) {
    const i = menu.indexOf('const ' + name);
    const body = i < 0 ? '' : menu.slice(i, menu.indexOf('}, [', i));
    ok(name + ' exists', i >= 0 && body.length > 20, name + ' not found');
    ok('...it takes the row BEFORE closing',
       body.indexOf(src) >= 0 && body.indexOf(close) >= 0 && body.indexOf(src) < body.indexOf(close),
       'closing first leaves the caller reaching for a row that is already gone');
    ok('...and hands it back', /return row;/.test(body), name + ' closes but returns nothing');
  }

  // No call site may keep its own copy of the order.
  ok('the widget cannot close either surface out of band',
     !/setCtxMenu|setConfirmDel/.test(widget),
     'index.jsx still drives the menu state directly, so the order can be written the wrong way again');
  for (const call of ['openRecord(takeMenuRow())', 'duplicateEvent(takeMenuRow())',
                      'askDelete(takeMenuRow())', 'deleteEvent(takeConfirmRow())']) {
    ok('the call site goes through the rule: ' + call,
       widget.includes(call), call + ' is not how the widget calls it');
  }

  // Opening is gated on the WRITE ops: Open already lives on a plain click, so
  // with neither copy nor delete the menu would be a menu about nothing.
  ok('the menu does not open without a write op',
     /if \(!allowCopy && !allowDelete\) return;/.test(menu),
     'a one-item context menu appears for users who can only look');
  ok('...and it suppresses the browser menu when it does',
     /e\.preventDefault\(\); e\.stopPropagation\(\);/.test(menu), 'the native menu opens on top');

  ok('both surfaces close on Escape through the shared stack',
     (menu.match(/useEscapeKey\(/g) || []).length === 2 &&
     !/addEventListener\(\s*['"]keydown/.test(menu),
     'a surface without the shared stack closes while a modal above it stays open');
}

// ── the cross-cutting result of all four seams ──────────────────────────────
// Every floating surface in this widget now owns its own Escape wiring, so the
// widget itself has none left. That is the cheapest possible check that a
// future surface was not bolted back onto the render.
ok('index.jsx wires no Escape handler of its own any more',
   !/useEscapeKey/.test(widget),
   'a floating surface grew back inside the widget instead of beside its state');

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
