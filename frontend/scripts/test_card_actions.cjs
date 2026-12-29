#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_card_actions.cjs (T1836)
 *
 * Card quick actions: a swipe on touch, a button on desktop, both doing ONE
 * configured write. Two kinds of assertion:
 *
 * 1. THE MODEL (utils/cardActions.js), evaluated for real: what a set / a
 *    postpone writes, when it is a no-op, that "tomorrow" survives a DST day,
 *    that a date WITH a time keeps its time, and the gesture arithmetic (edge
 *    guard, axis lock, commit threshold).
 *
 * 2. THE WIRING, read from source, because each of these fails SILENTLY:
 *    - a widget that narrows its row fetch but forgets the action's field plans
 *      every action against an empty value (KL-684) -- so Gallery, Tree and
 *      Kanban must add cardActionFieldIds to wantFieldIds;
 *    - Kanban must pass swipe={false}: dnd-kit owns the finger there;
 *    - the hook must gate on the field's edit roles, or a viewer without write
 *      access gets a gesture the server then refuses;
 *    - every card view's Interactions spec must carry the config block, or the
 *      feature exists with no way to turn it on.
 */
const fs = require('fs');
const path = require('path');
const { requireExport } = require('./src_module.cjs');   // T1655: load the module, never cut its text
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 300))); };

// ── 1. the model, evaluated ──────────────────────────────────────────────────
const names = ['setKindOf', 'isPostponeField', 'actionFieldOk', 'normalizeCardActions', 'cardActionFieldIds',
  'ymdLocal', 'addDaysYmd', 'postponeChoices', 'currentValue', 'planCardAction', 'actionLabel',
  'swipeConsts', 'startsAtEdge', 'lockAxis', 'commitSide', 'dragOffset', 'shownText', 'isOpenAction'];
const M = Object.fromEntries(names.map(n => [n, requireExport(path.join(SRC, 'utils', 'cardActions.js'), n)]));

const status = { id: 'field_1', title: 'Status', uidt: 'SingleSelect', options: [{ title: 'Open' }, { title: 'Done' }] };
const due = { id: 'field_2', title: 'Odlozone do', uidt: 'Date' };
const flag = { id: 'field_3', title: 'Pilne', uidt: 'Checkbox' };
const formula = { id: 'field_4', title: 'F', uidt: 'Formula' };

ok('normalize drops a slot without a field', M.normalizeCardActions({ left: { type: 'set', fieldId: '' } }).left === null);
ok('normalize keeps buttons ON by default', M.normalizeCardActions({}).buttons === true);
ok('normalize honours buttons:false', M.normalizeCardActions({ buttons: false }).buttons === false);
ok("T2663: 'always' is kept, another word is the default", M.normalizeCardActions({ buttons: 'always' }).buttons === 'always' && M.normalizeCardActions({ buttons: 'x' }).buttons === true);
ok('normalize tolerates garbage', M.normalizeCardActions('x').left === null && M.normalizeCardActions(null).right === null);
ok('field ids of configured slots', JSON.stringify(M.cardActionFieldIds({ left: { type: 'postpone', fieldId: 'field_2' }, right: { type: 'set', fieldId: 'field_1', value: 'Done' } })) === '["field_2","field_1"]');

ok('set fits single select', M.actionFieldOk({ type: 'set' }, status));
ok('postpone does not fit a select', !M.actionFieldOk({ type: 'postpone' }, status));
ok('postpone fits a date', M.actionFieldOk({ type: 'postpone' }, due));
ok('a formula is never writable', !M.actionFieldOk({ type: 'set' }, formula) && !M.actionFieldOk({ type: 'postpone' }, formula));

const setDone = { type: 'set', fieldId: 'field_1', value: 'Done' };
let p = M.planCardAction({ action: setDone, field: status, row: { Id: 7, Status: { id: 1, value: 'Open' } } });
ok('set select: PATCH by option TEXT', p && p.payload.Status === 'Done' && p.oldVal === 'Open' && p.newVal === 'Done', JSON.stringify(p));
p = M.planCardAction({ action: setDone, field: status, row: { Id: 7, Status: { id: 2, value: 'Done' } } });
ok('set to the value already there is a no-op (null plan)', p === null, JSON.stringify(p));
p = M.planCardAction({ action: { type: 'set', fieldId: 'field_3', value: true }, field: flag, row: { Id: 1, Pilne: false } });
ok('set checkbox true', p && p.newVal === true && p.oldVal === false, JSON.stringify(p));
p = M.planCardAction({ action: { type: 'set', fieldId: 'field_1', value: null }, field: status, row: { Id: 1, Status: { value: 'Open' } } });
ok('set null clears a select', p && p.newVal === null && p.oldVal === 'Open', JSON.stringify(p));

const post = { type: 'postpone', fieldId: 'field_2' };
const today = new Date(2026, 9, 9);   // 2026-10-09

// T2665: a set may write today's date in the same step, and Undo takes both back
const setDay = { ...setDone, todayFieldId: 'field_2' };
const J = JSON.stringify;
ok('normalize keeps the date field of a set, and only of a set', M.normalizeCardActions({ left: setDay, right: { type: 'postpone', fieldId: 'field_2', todayFieldId: 'field_2' } }).left.todayFieldId === 'field_2'
  && !('todayFieldId' in M.normalizeCardActions({ right: { type: 'postpone', fieldId: 'field_2', todayFieldId: 'field_2' } }).right) && !('todayFieldId' in M.normalizeCardActions({ left: setDone }).left));
ok('the date field is read with the row', M.cardActionFieldIds({ left: setDay }).join() === 'field_1,field_2');
p = M.planCardAction({ action: setDay, field: status, todayField: due, today, row: { Id: 7, Status: { value: 'Open' }, 'Odlozone do': '2026-01-02' } });
ok('value and day go in ONE write; Undo has both old values', p && J(p.payload) === J({ Status: 'Done', 'Odlozone do': '2026-10-09' }) && J(p.before) === J({ Status: 'Open', 'Odlozone do': '2026-01-02' }), J(p));
p = M.planCardAction({ action: setDay, field: status, todayField: due, today, row: { Id: 7, Status: { value: 'Done' }, 'Odlozone do': null } });
ok('a record already in that state keeps its day', p === null, J(p));
p = M.planCardAction({ action: setDay, field: status, todayField: null, today, row: { Id: 7, Status: { value: 'Open' } } });
ok('without a date field to write, the value alone', p && J(p.payload) === J({ Status: 'Done' }), J(p));
p = M.planCardAction({ action: setDay, field: status, todayField: status, today, row: { Id: 7, Status: { value: 'Open' } } });
ok('a field that is no date is never given one', p && J(p.payload) === J({ Status: 'Done' }), J(p));
p = M.planCardAction({ action: post, field: due, row: { Id: 1, 'Odlozone do': null }, choice: { days: 1 }, today });
ok('postpone tomorrow = today + 1, date-only', p && p.newVal === '2026-10-10' && p.oldVal === null, JSON.stringify(p));
p = M.planCardAction({ action: post, field: due, row: { Id: 1, 'Odlozone do': '2026-12-01' }, choice: { days: 7 }, today });
ok('postpone counts from TODAY, not from the stored date', p && p.newVal === '2026-10-16', JSON.stringify(p));
p = M.planCardAction({ action: post, field: due, row: { Id: 1 }, choice: { date: '2027-01-15' }, today });
ok('postpone to a picked date', p && p.newVal === '2027-01-15', JSON.stringify(p));
p = M.planCardAction({ action: post, field: due, row: { Id: 1 }, choice: { date: '15.01.2027' }, today });
ok('a malformed picked date plans nothing', p === null, JSON.stringify(p));
p = M.planCardAction({ action: post, field: due, row: { Id: 1, 'Odlozone do': '2026-10-09T14:30:00Z' }, choice: { days: 1 }, today });
ok('a date WITH a time keeps its time-of-day', p && p.newVal === '2026-10-10T14:30:00Z', JSON.stringify(p));
ok('tomorrow across the EU DST change is the next calendar day', M.addDaysYmd(new Date(2026, 9, 24), 1) === '2026-10-25' && M.addDaysYmd(new Date(2026, 9, 25), 1) === '2026-10-26');
ok('quick picker offers tomorrow / 3 days / a week', M.postponeChoices().map(c => c.days).join(',') === '1,3,7');

ok('label: designer text wins', M.actionLabel({ type: 'set', value: 'Done', label: 'Zrobione' }, status) === 'Zrobione');
ok('label: falls back to the value', M.actionLabel({ type: 'set', value: 'Done', label: '' }, status) === 'Done');
ok('label: postpone default', M.actionLabel({ type: 'postpone', label: '' }, due) === 'Postpone');

// icon + label, the badges rule (T1836 follow-up, the maintainer 2026-10-09)
ok('normalize keeps the chosen icon', M.normalizeCardActions({ right: { type: 'set', fieldId: 'f', value: 'Done', icon: 'Check' } }).right.icon === 'Check');
ok('normalize: no icon means NO icon (no default glyph)', M.normalizeCardActions({ right: { type: 'set', fieldId: 'f', value: 'Done' } }).right.icon === '');
ok('shown: label wins', M.shownText({ type: 'set', value: 'Done', label: 'Zrobione', icon: 'Check' }, status) === 'Zrobione');
ok('shown: icon and no label = icon only (empty text)', M.shownText({ type: 'set', value: 'Done', label: '', icon: 'Check' }, status) === '');
ok('shown: neither = derived label, never empty', M.shownText({ type: 'set', value: 'Done', label: '', icon: '' }, status) === 'Done');
ok('card renders no glyph without an icon', !/<Check\b|<CalendarClock\b/.test(read('components/CardQuickActions.jsx')));

// T2396: actions that open a form / this record
const frm = { type: 'form', tableId: 77, formId: 'fm_a' }, opn = { type: 'open', recordLayoutId: 'rl_b', label: 'Take back' };
const nOpen = M.normalizeCardActions({ left: frm, right: opn });
ok('form action keeps its table (as text) and form', nOpen.left.tableId === '77' && nOpen.left.formId === 'fm_a', JSON.stringify(nOpen));
ok('open action keeps its layout', nOpen.right.recordLayoutId === 'rl_b' && nOpen.right.label === 'Take back');
ok('a half-configured form / open action is no action', M.normalizeCardActions({ left: { type: 'form', tableId: '7' }, right: { type: 'open' } }).left === null
  && M.normalizeCardActions({ right: { type: 'open' } }).right === null);
ok('opening actions read no columns', M.cardActionFieldIds({ left: frm, right: opn }).length === 0 && M.cardActionFieldIds({ left: frm, right: setDone }).join() === 'field_1');
ok('opening actions are never blank on the button', M.shownText(frm, null) === 'Open form' && M.shownText({ type: 'open', recordLayoutId: 'x' }, null) === 'Open record');
ok('set / postpone are not opening actions', !M.isOpenAction(setDone) && !M.isOpenAction(null) && M.isOpenAction(opn));
ok('form action passes the card as the parent record + the widget identity', /edablo:open-record-form'[\s\S]{0,200}pageId, widgetId,[\s\S]{0,80}parentCtx: \{ tableId: String\(tableId\), rowId: rid\(row\) \}/.test(read('hooks/useCardActions.js')));

// gesture
ok('edge guard: 10 px from the left edge is the system\'s', M.startsAtEdge(10, 400) && M.startsAtEdge(395, 400) && !M.startsAtEdge(200, 400));
ok('axis lock waits for the slop', M.lockAxis(5, 3) === null);
ok('axis lock: mostly vertical = scroll', M.lockAxis(6, 12) === 'y');
ok('axis lock: mostly horizontal = swipe', M.lockAxis(12, 6) === 'x');
ok('axis lock: an exact diagonal stays a scroll', M.lockAxis(10, 10) === 'y');
const both = { left: true, right: true };
ok('commit needs a third of the card', M.commitSide(-100, 400, both) === null && M.commitSide(-150, 400, both) === 'left');
ok('commit has a floor on a narrow card', M.commitSide(60, 100, both) === null && M.commitSide(80, 100, both) === 'right');
ok('no commit towards a side without an action', M.commitSide(-300, 400, { left: false, right: true }) === null);
ok('drag resists towards an empty side', M.dragOffset(-60, { left: false, right: true }) === -10 && M.dragOffset(-60, both) === -60);
ok('the slop is the long-press slop (8 px)', M.swipeConsts().SLOP === 8 && /MOVE_PX = 8\b/.test(read('utils/longPress.js')));

// ── 1b. sortBySetup: the setup sort Gallery and Kanban shared (folded by T1836) ──
const S = { sortBySetup: requireExport(path.join(SRC, 'utils', 'sortingFns.js'), 'sortBySetup') };
const sm = { field_9: { title: 'N' }, field_8: { title: 'S' } };
const rows0 = [{ N: '10', S: { value: 'b' } }, { N: null, S: { value: 'a' } }, { N: '9', S: { value: 'c' } }];
ok('sortBySetup: numbers numerically, empties last', S.sortBySetup(rows0, [{ id: 'field_9' }], sm).map(r => r.N).join(',') === '9,10,');
ok('sortBySetup: desc keeps empties last', S.sortBySetup(rows0, [{ id: 'field_9', desc: true }], sm).map(r => r.N).join(',') === '10,9,');
ok('sortBySetup: select objects compare by label', S.sortBySetup(rows0, [{ id: 'field_8' }], sm).map(r => r.S.value).join('') === 'abc');
ok('sortBySetup: no usable sort returns the SAME array', S.sortBySetup(rows0, [{ id: 'field_gone' }], sm) === rows0);
for (const w of ['widgets/Gallery/index.jsx', 'widgets/Kanban/index.jsx']) {
  ok(w + ': no private copy of the setup sort', /sortBySetup\(/.test(read(w)) && !/const norm = \(v\) =>/.test(read(w)));
}

// ── 2. the wiring, read ──────────────────────────────────────────────────────
for (const w of ['widgets/Gallery/index.jsx', 'widgets/Tree/index.jsx', 'widgets/Kanban/index.jsx']) {
  const s = read(w);
  ok(w + ': action fields are in wantFieldIds', /cardActionFieldIds\(cardActions\)/.test(s) && /wantFieldIds[\s\S]{0,900}cardActionFieldIds/.test(s));
}
for (const w of ['widgets/ListView/index.jsx', 'widgets/Gallery/index.jsx', 'widgets/Tree/index.jsx', 'widgets/Kanban/index.jsx']) {
  const s = read(w);
  ok(w + ': card wrapped in CardQuickActions', /<CardQuickActions\b/.test(s) && /useCardActions\(/.test(s));
}
ok('T2663: the strip of buttons does not ask for a mouse', /const strip = always && !buttonsClass;/.test(read('components/CardQuickActions.jsx')) && /\{strip && \(/.test(read('components/CardQuickActions.jsx')));
ok('Kanban offers buttons only (swipe={false})', /<CardQuickActions[^>]*swipe=\{false\}/.test(read('widgets/Kanban/index.jsx')));
const hook = read('hooks/useCardActions.js');
ok('hook gates on the field edit roles', /canEditByRoles\(field\.editRoles, user\)/.test(hook));
ok('T2665: the day needs its own right to write', /day && canEditByRoles\(day\.editRoles, user\)/.test(hook));
ok('T2665: write, undo and redo carry the whole plan', (hook.match(/write\(plan\.payload\)/g) || []).length === 2 && /write\(plan\.before\)/.test(hook));
ok('hook records one undo step', /undoStore\.recordAction\(/.test(hook));
ok('hook writes with the widget identity', /patchBrRecord\(tableId, rowId, [^)]*pageId, widgetId\)/.test(hook));
ok('T2699: a form action with roles is offered to those roles only', /isOpenAction\(a\) && !canPressButton\(a, user\)\) return null/.test(hook));
const comp = read('components/CardQuickActions.jsx');
ok('gesture handles pointercancel (KL-655)', /onPointerCancel=\{onPointerCancel\}/.test(comp));
ok('gesture is touch-only', /e\.pointerType !== 'touch'/.test(comp));
ok('a finger on a (possibly invisible) desktop button still reaches the swipe', /if \(!\(swipe && e\.pointerType === 'touch'\)\) e\.stopPropagation\(\)/.test(comp));
ok('vertical scroll stays with the browser (pan-y)', /touchAction: 'pan-y'/.test(comp));
const spec = read('components/widgetConfig/interactions/index.jsx');
for (const vt of ['list', 'kanban', 'tree', 'gallery']) {
  const m = spec.match(new RegExp('\\n  ' + vt + ': \\[([\\s\\S]*?)\\n  \\],'));
  ok('Interactions(' + vt + ') carries the quick-actions block', !!m && /QUICK_ACTIONS/.test(m[1]), m ? m[1].slice(-200) : 'no entry');
}

console.log(`\n=== ${pass} passed, ${fail} failed ===`);
process.exit(fail ? 1 : 0);
