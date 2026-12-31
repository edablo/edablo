// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/cardActions.js -- T1836: quick actions on a record CARD (swipe on touch,
// buttons on desktop). Pure: no React, no imports, nothing that touches the
// world. Everything a gesture or a button DECIDES lives here, so it can be
// tested by calling it; hooks/useCardActions.js carries the decision out
// (optimistic value, PATCH, undo step, toast) and components/CardQuickActions.jsx
// draws it.
//
// CONFIG (view.typeConfig.cardActions, flattened onto the widget config):
//   { left:  { type:'set'|'postpone', fieldId:'field_X', value?, todayFieldId?, offWhen?, label?, icon? }
//          | { type:'form', tableId, formId, label?, icon? }
//          | { type:'open', recordLayoutId, label?, icon? } | null,
//     right: { ... } | null,
//     buttons: true | false | 'always' }   // true (default) = a mouse gets them on hover; 'always' = they
//                                          // stand on the card, on a phone too (T2663)
// `left` is what a swipe TOWARDS the left does (finger moves left, card slides
// left), the Gmail convention. No table-specific code anywhere: the field and
// the value are the designer's, which is the whole ticket.
//
// `type:'set'` writes `value` into the field. Single select stores the option
// TEXT (PATCH by text, as the Kanban does); checkbox stores true/false; text
// and number store the literal; with `todayFieldId` it writes today's date into that
// field in the same step (T2665: "Not wanted" + the day of the answer). `offWhen` (T2742) lists the values of a
// single select from which the action does nothing: "Start" is off on an order that is already packed. `type:'postpone'` writes a DATE chosen from a
// quick picker (tomorrow / +3 days / +1 week / pick a date).
// T2396: two actions that OPEN something instead of writing. `type:'form'` opens
// a create form (any table) with this card as the parent record, so a link field
// back to the card's table is filled in; `type:'open'` opens THIS card's record
// in a chosen record layout (a "Take back" layout with the return fields only).
//
// All exports are `export function` on purpose: the harness strips `export `
// and evaluates the file, and KL-1119 is what a stray `export const` costs.

// Field types a `set` action may write, and how its value is read in config.
export function setKindOf(field) {
  const u = field && field.uidt;
  if (u === 'SingleSelect') return 'select';
  if (u === 'Checkbox' || u === 'Boolean') return 'bool';
  if (u === 'Number' || u === 'Decimal' || u === 'Rating') return 'number';
  if (u === 'SingleLineText' || u === 'LongText' || u === 'Email' || u === 'URL' || u === 'PhoneNumber') return 'text';
  return null;
}

// Field types a `postpone` action may write. A formula date is computed by the
// server and cannot be written, so it is NOT here -- the designer's picker
// offers only what a PATCH can land.
export function isPostponeField(field) {
  const u = field && field.uidt;
  return u === 'Date' || u === 'DateTime';
}

export function actionFieldOk(action, field) {
  if (!action || !field) return false;
  if (action.type === 'postpone') return isPostponeField(field);
  if (action.type === 'set') return setKindOf(field) != null;
  return false;
}

// The actions that open a form or a record; they write nothing themselves.
export function isOpenAction(action) {
  return !!action && (action.type === 'form' || action.type === 'open');
}

function normalizeOne(a) {
  if (!a || typeof a !== 'object') return null;
  if (isOpenAction(a)) {
    const look = { label: typeof a.label === 'string' ? a.label : '', icon: typeof a.icon === 'string' ? a.icon : '' };
    if (a.type === 'form') return a.tableId && a.formId ? { type: 'form', tableId: String(a.tableId), formId: String(a.formId), ...look,
      ...(Array.isArray(a.roles) && a.roles.length ? { roles: a.roles } : {}) } : null;   // T2699: who may add there
    return a.recordLayoutId ? { type: 'open', recordLayoutId: String(a.recordLayoutId), ...look } : null;
  }
  if (a.type !== 'set' && a.type !== 'postpone') return null;
  if (a.fieldId == null || a.fieldId === '') return null;
  return { type: a.type, fieldId: String(a.fieldId), value: a.value === undefined ? null : a.value, label: typeof a.label === 'string' ? a.label : '',
           icon: typeof a.icon === 'string' ? a.icon : '',   // '' = no icon (there is no default glyph)
           ...(a.type === 'set' && a.todayFieldId ? { todayFieldId: String(a.todayFieldId) } : {}),
           ...(a.type === 'set' && Array.isArray(a.offWhen) && a.offWhen.length ? { offWhen: a.offWhen.map(String) } : {}) };
}

export function normalizeCardActions(cfg) {
  const c = cfg && typeof cfg === 'object' ? cfg : {};
  return { left: normalizeOne(c.left), right: normalizeOne(c.right), buttons: c.buttons === 'always' ? 'always' : c.buttons !== false };
}

// The columns an action READS (current value for Undo / no-op detection). A
// widget that narrows its row fetch (useSchemaThenRows wantFieldIds) must add
// these, or the field never arrives and every action plans against an empty
// value -- the silent KL-684 shape.
export function cardActionFieldIds(cfg) {
  const n = normalizeCardActions(cfg);
  return [n.left, n.right].filter((a) => a && a.fieldId).flatMap((a) => (a.todayFieldId ? [a.fieldId, a.todayFieldId] : [a.fieldId]));
}

// ── dates ────────────────────────────────────────────────────────────────────
function pad2(n) { return (n < 10 ? '0' : '') + n; }
export function ymdLocal(d) { return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()); }
// Day arithmetic through the Date constructor, never by adding 86400000 ms: a
// DST change day is 23 or 25 hours long, and "tomorrow" must still be tomorrow.
export function addDaysYmd(today, n) {
  const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() + n);
  return ymdLocal(d);
}

// The quick picker. `days` relative to TODAY, not to the field's current value:
// "postpone to tomorrow" on a task already postponed to next month means
// tomorrow, the way the user reads the button.
export function postponeChoices() {
  return [
    { key: 'tomorrow', label: 'Tomorrow', days: 1 },
    { key: '3d', label: 'In 3 days', days: 3 },
    { key: '1w', label: 'In a week', days: 7 },
  ];
}

// The value a row currently holds for a field, in the shape a PATCH would send
// (so it can be written back verbatim by Undo).
export function currentValue(field, row) {
  if (!field || !row) return null;
  const v = row[field.title];
  if (v == null || v === '') return null;
  if (field.uidt === 'SingleSelect') return typeof v === 'object' ? (v.value ?? null) : String(v);
  if (field.uidt === 'Checkbox' || field.uidt === 'Boolean') return !!v;
  return v;
}

function setValueOf(field, raw) {
  const k = setKindOf(field);
  if (k === 'bool') return raw === true || raw === 'true';
  if (k === 'number') { if (raw == null || raw === '') return null; const n = Number(raw); return Number.isFinite(n) ? n : null; }
  if (k === 'select' || k === 'text') return raw == null || raw === '' ? null : String(raw);
  return null;
}

// A date WITH a time keeps its time-of-day when only the day moves -- the same
// prefix rule the Calendar's drag uses. Read off the VALUE, not the uidt: a
// Baserow date field with "include time" arrives as uidt 'Date' plus a flag
// (router_baserow_schema), so the uidt cannot tell the two apart. An empty
// value has no time to keep, so the bare day is written.
function postponeValueOf(field, row, ymd) {
  const cur = row ? row[field.title] : null;
  const m = typeof cur === 'string' ? cur.match(/^\d{4}-\d{2}-\d{2}(.*)$/) : null;
  return m && m[1] ? ymd + m[1] : ymd;
}

// What a choice means for this row. Returns null when nothing would change (the
// card should simply settle back, no request, no undo step).
//   choice: for postpone either { days } or { date: 'YYYY-MM-DD' }; ignored for set.
//   todayField: the date field a `set` also writes, or null (none, or not the viewer's to write).
// `payload` is the whole write, `before` the same fields as they were (Undo).
export function planCardAction({ action, field, row, choice = null, today = new Date(), todayField = null }) {
  if (!actionFieldOk(action, field) || !row) return null;
  let newVal;
  if (action.type === 'set') {
    newVal = setValueOf(field, action.value);
  } else {
    let ymd = null;
    if (choice && typeof choice.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(choice.date)) ymd = choice.date;
    else if (choice && Number.isFinite(choice.days)) ymd = addDaysYmd(today, choice.days);
    if (!ymd) return null;
    newVal = postponeValueOf(field, row, ymd);
  }
  const oldVal = currentValue(field, row);
  if (oldVal === newVal) return null;
  if (action.type === 'set' && (action.offWhen || []).includes(String(oldVal))) return null;   // T2742
  const payload = { [field.title]: newVal }, before = { [field.title]: oldVal };
  if (action.type === 'set' && isPostponeField(todayField)) {
    payload[todayField.title] = ymdLocal(today);
    before[todayField.title] = currentValue(todayField, row);
  }
  return { ft: field.title, oldVal, newVal, payload, before };
}

// The words on a button / under the swipe. The designer's label wins; otherwise
// it is derived, so an unlabelled action still says what it does.
export function actionLabel(action, field) {
  if (!action) return '';
  if (action.label && action.label.trim()) return action.label.trim();
  if (action.type === 'postpone') return 'Postpone';
  if (action.type === 'form') return 'Open form';
  if (action.type === 'open') return 'Open record';
  const k = setKindOf(field);
  if (k === 'bool') return (action.value === true || action.value === 'true') ? 'Mark ' + (field?.title || '') : 'Unmark ' + (field?.title || '');
  return action.value == null || action.value === '' ? 'Clear ' + (field?.title || '') : String(action.value);
}

// What the BUTTON / swipe reveal shows as text, the badges rule (the maintainer 2026-10-09):
// the designer's label when set; with an icon and no label, nothing (icon only);
// with neither, the derived label -- so a button is never empty.
export function shownText(action, field) {
  if (!action) return '';
  if (action.label && action.label.trim()) return action.label.trim();
  return action.icon ? '' : actionLabel(action, field);
}

// T2742: is this press the tail of the last one? A pressed card may leave its list, and the
// next card then stands under the pointer with the same button. `last` = { x, y, at, row }.
export function isTailPress(last, e, rowId, now = Date.now()) {
  if (!last || !(e && (e.clientX || e.clientY))) return false;      // the keyboard has no spot
  return last.row !== rowId && now - last.at < 500
    && Math.abs(e.clientX - last.x) <= 12 && Math.abs(e.clientY - last.y) <= 12;
}

// ── the gesture ──────────────────────────────────────────────────────────────
// Numbers, not taste: SLOP is the 8 px every other touch gesture here uses
// (utils/longPress MOVE_PX, useDndSensors touchHold), so a long-press and a
// swipe never both claim the same finger -- once a finger travels 8 px it is a
// swipe or a scroll and the long-press is already cancelled.
export function swipeConsts() {
  return { SLOP: 8, EDGE: 24, COMMIT_RATIO: 0.35, COMMIT_MIN: 72 };
}

// A finger that lands this close to the screen edge belongs to the system (iOS
// back, Android back gesture), not to the card.
export function startsAtEdge(x, viewportW, edge) {
  const e = edge == null ? swipeConsts().EDGE : edge;
  return x < e || x > viewportW - e;
}

// Direction lock: decided ONCE, at the first movement past SLOP. A vertical
// lock hands the finger back to the list's scroll for the rest of the gesture;
// 'x' needs a clearly horizontal start (|dx| > |dy|) so a slightly diagonal
// scroll never turns into an action.
export function lockAxis(dx, dy, slop) {
  const s = slop == null ? swipeConsts().SLOP : slop;
  if (Math.abs(dx) < s && Math.abs(dy) < s) return null;
  return Math.abs(dx) > Math.abs(dy) ? 'x' : 'y';
}

// Which action a release commits, if any. dx < 0 = finger moved left.
export function commitSide(dx, width, has) {
  const { COMMIT_RATIO, COMMIT_MIN } = swipeConsts();
  const need = Math.max(COMMIT_MIN, (width || 0) * COMMIT_RATIO);
  if (dx <= -need && has.left) return 'left';
  if (dx >= need && has.right) return 'right';
  return null;
}

// How far the card follows the finger: freely towards a side that has an
// action, with heavy resistance towards one that does not (it says "nothing
// here" without the card refusing to move at all).
export function dragOffset(dx, has) {
  if (dx < 0 && !has.left) return dx / 6;
  if (dx > 0 && !has.right) return dx / 6;
  return dx;
}
