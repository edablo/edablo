// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/checklist.js -- T701: the ONE parser of a Checklist field's value.
//
// A Checklist is a VIRTUAL EDABLO type on a Baserow long_text column
// (field_meta.checklist = true), the same arrangement as Location. One cell holds
// one plain string: [{"id":"c1a2b3","text":"Order the glass","done":false}, ...].
// Order in the array = order on screen; `id` is only a stable key for reordering.
// An empty list is stored as '' so "is empty" filters and Required keep working.
//
// SAFE ON PURPOSE. A text that is not a checklist parses to null and the caller
// shows it as it is; nothing here ever drops content it did not understand.
// The export/PDF twin is backend/checklist_value.py -- the rule lives in two
// languages, so change both (test_checklist_value.py reads the same cases file).

const KEYS = new Set(['id', 'text', 'done']);

export const isChecklistField = (field) => field?.checklist === true && field?.uidt === 'LongText';

export function newItemId(taken = new Set()) {
  let id;
  do { id = 'c' + Math.random().toString(36).slice(2, 8); } while (taken.has(id));
  return id;
}

/** Stored string -> items ([] for an empty cell), or null when it is some other text. */
export function parseChecklist(raw) {
  if (raw == null) return [];
  if (typeof raw !== 'string') return null;
  const s = raw.trim();
  if (!s) return [];
  if (s[0] !== '[') return null;
  let list;
  try { list = JSON.parse(s); } catch { return null; }
  if (!Array.isArray(list)) return null;
  const seen = new Set();
  const out = [];
  for (const it of list) {
    // Strict: an unknown key would be lost on the next save, so it is not ours to edit.
    if (!it || typeof it !== 'object' || Array.isArray(it)) return null;
    if (typeof it.text !== 'string' || typeof it.done !== 'boolean') return null;
    if (Object.keys(it).some(k => !KEYS.has(k))) return null;
    let id = typeof it.id === 'string' && it.id ? it.id : null;
    if (!id || seen.has(id)) id = newItemId(seen);   // a missing or doubled id gets a fresh one
    seen.add(id);
    out.push({ id, text: it.text, done: it.done });
  }
  return out;
}

/** Items -> stored string. Items without a text are not kept; no items = ''. */
export function serializeChecklist(items) {
  const list = (items ?? [])
    .map(i => ({ id: i.id, text: String(i.text ?? '').trim(), done: i.done === true }))
    .filter(i => i.text);
  return list.length ? JSON.stringify(list) : '';
}

export function checklistStats(items) {
  const total = items?.length ?? 0;
  const done = (items ?? []).filter(i => i.done).length;
  return { total, done, label: total ? `${done}/${total}` : '' };
}

// "☑ a", "[x] a", "- [ ] a", "- a", "1. a": what people paste, and what our own export writes.
const LINE = /^\s*(?:[-*•]\s+|\d+[.)]\s+)?(?:(☑|\[[xX]\])|(☐|\[ ?\]))?\s*(.*?)\s*$/;

/** Plain text -> items, one per non-empty line (paste, and "Turn lines into items"). */
export function linesToItems(text, existing = []) {
  const taken = new Set(existing.map(i => i.id));
  const out = [];
  for (const line of String(text ?? '').split(/\r?\n/)) {
    const [, on, , body] = LINE.exec(line) ?? [];
    if (!body) continue;
    const id = newItemId(taken);
    taken.add(id);
    out.push({ id, text: body, done: !!on });
  }
  return out;
}

/** Items -> readable text, one line each. Same signs as the PDF and the exports. */
export const checklistText = (items) => (items ?? []).map(i => `${i.done ? '☑' : '☐'} ${i.text}`).join('\n');

/** Text of a value whose FIELD is not at hand: only a non-empty, exact checklist counts, else null. */
export function strictChecklist(raw) {
  if (typeof raw !== 'string' || raw.trimStart()[0] !== '[') return null;
  const items = parseChecklist(raw);
  return items?.length ? items : null;
}
