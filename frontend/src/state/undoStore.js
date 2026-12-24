// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect } from 'react';
import { patchBrRecord, bulkPatchBrRows } from '../api/baserow';
import { invalidateRecord } from '../api/recordCache';
import { notifyRowsStale } from './rowRefresh';
import { getPagePath } from './pageActions';
import { showToast } from '../utils/toast';

// Session-wide undo/redo for ALL data changes made through the panel (F10).
// Not tied to any widget: cell edits, fills AND row deletes (anywhere) record here,
// and the Topbar shows a single global Undo/Redo. Operations apply straight to the
// server (the source of truth); the visible grid refreshes via the existing SSE
// pipeline. Ephemeral: the stacks live only for this browser session.
//
// Stacks hold actions: { undo: () => Promise|void, redo: () => Promise|void }.
// recordAction() takes a custom action (row delete: undo = restore, redo = delete).
// record() is a convenience for cell/fill edits (array of {tableId,rowId,ft,oldVal,newVal}).

let undoStack = [];
let redoStack = [];
// Override stack: each active editor registers an override
// { canUndo, canRedo, undo, redo, history?, jumpTo? }. Higher = opened later (a
// designer opens ON TOP of a page editor), so among editors holding history the
// top one wins. Pop by reference (not "top") since mount/unmount order can
// interleave. Empty stack => the native data stack below is used.
let overrideStack = [];
let shimSlot = null; // back-compat: the single override set via setOverride/clearOverride
// T862: an override used to win OUTRIGHT over the data stack whenever it held
// anything, so an action recorded WHILE a page editor had history was
// unreachable from Ctrl+Z AND from the Topbar button. The sidebar's in-place nav
// edits (T849) record here, so "Ctrl+Z restores it" was simply false for anyone
// who had touched the page first: a deleted subsection stayed deleted while the
// key silently replayed an unrelated page-layout step. Route by RECENCY instead
// -- the newest step wins, whichever stack it landed on.
// activeOverride() scans top-down for the first override that HAS something, so
// an open-but-empty editor no longer masks the one underneath it either; a
// designer with real history still outranks the page editor below it (pushed
// later = higher), which is the precedence both key handlers assume.
const activeOverride = (want) => {
  for (let i = overrideStack.length - 1; i >= 0; i--) {
    const o = overrideStack[i];
    const has = want === 'undo' ? o.canUndo : want === 'redo' ? o.canRedo : (o.canUndo || o.canRedo);
    if (has) return o;
  }
  return null;
};
// Newest undoable step of an override as epoch ms. An override that cannot
// timestamp its steps (no history()) keeps the old outright precedence via
// Infinity -- this stays backward compatible with any future editor.
const overrideUndoTs = (ov) => {
  if (!ov) return null;
  if (typeof ov.history !== 'function') return Infinity;
  const applied = ov.history().filter(e => e.dir === 'undo');
  const ts = applied.length ? applied[applied.length - 1].ts : null;
  return typeof ts === 'number' ? ts : Infinity;
};
const nativeUndoTs = () => (undoStack.length ? (undoStack[undoStack.length - 1].ts ?? Infinity) : null);
// Does the active override own the newest UNDOABLE step? Ties go to the editor.
const undoUsesOverride = () => {
  const ts = overrideUndoTs(activeOverride('undo'));
  if (ts === null) return false;
  const n = nativeUndoTs();
  return n === null || ts >= n;
};
// Which stack the history panel describes: the one undo() would act on -- except
// when the data stack is empty entirely, where an editor holding only UNDONE
// steps still owns the list.
const panelOverride = () => {
  const any = activeOverride('any');
  if (!any) return null;
  if (!undoStack.length && !redoStack.length) return any;
  return undoUsesOverride() ? activeOverride('undo') : null;
};
// Rewind tape: which stack served each undo (newest last), so redo retraces the
// exact reverse order across both. Entries whose editor has unmounted, or whose
// stack has nothing left to redo, are dropped on the way -- the tape is a hint,
// never a requirement.
const TAPE_MAX = 200;
let redoTape = [];
const tapePush = (side) => { redoTape.push(side); if (redoTape.length > TAPE_MAX) redoTape.shift(); };
const listeners = new Set();
const emit = () => { listeners.forEach(l => { try { l(); } catch { /* noop */ } }); };
// T136 S6: leak guard -- data actions are small closures, but an all-day session
// should not grow the stack unbounded (designer/page stacks cap at 50).
const HIST_MAX = 200;
// T1279: every step also carries `op` (which glyph the history menu draws) and
// `sub` (WHERE it happened -- the breadcrumb of the page that was on screen).
// `sub` is stamped here rather than at each call site: the answer is the same
// for all of them, and a caller that forgets it would silently lose the line.
const pushAction = (a) => { undoStack.push({ ...a, sub: a.sub || getPagePath() }); if (undoStack.length > HIST_MAX) undoStack.shift(); redoStack = []; emit(); };
// One awaitable step against the native data stack (shared by undo/redo and jumpTo).
async function _undoOne() {
  const a = undoStack.pop();
  if (!a) return false;
  const at = undoStack.length;
  try { const r = a.undo && a.undo(); if (r && typeof r.then === 'function') await r; }
  catch (e) {
    showToast(e?.undoMessage || 'Undo failed - change not saved.', 'error', e?.undoAction);
    // A final step has no Redo to come back through. T2576: it stays where it was only
    // when the failure can pass (`undoRetry`: no answer, 5xx). One refused for good moves
    // away, or every further Ctrl+Z would hit it and the older edits were out of reach.
    // false = not taken back, so a jump over several steps stops here either way.
    if (a.final && !e?.undoRetry && !e?.undoDone) { emit(); return false; }
    if (a.final && e?.undoRetry) { undoStack.splice(Math.min(at, undoStack.length), 0, a); emit(); return false; }
  }
  if (!a.final) redoStack.push(a);   // T2574: an AI proposal taken back is closed; it is applied again from a new one
  emit(); return true;
}
async function _redoOne() {
  const a = redoStack.pop();
  if (!a) return false;
  try { const r = a.redo && a.redo(); if (r && typeof r.then === 'function') await r; }
  catch { showToast('Redo failed - change not saved.'); }
  undoStack.push(a); emit(); return true;
}
// Native data-stack history, oldest -> newest; the undo/redo boundary marks the cursor.
function _nativeHistory() {
  const m = (dir) => (a) => ({ label: a.label || 'Change', op: a.op || null, sub: a.sub || '', full: a.full || null, kind: a.kind || 'data', ts: a.ts, dir });
  return [...undoStack.map(m('undo')), ...redoStack.slice().reverse().map(m('redo'))];
}
// Jump so that history()[index] and everything before it stays applied (index = chronological).
async function _nativeJumpTo(index) {
  if (typeof index !== 'number' || index < 0) return;
  // Directional: clicking an APPLIED step (index < applied count) reverts to BEFORE it;
  // clicking an UNDONE step (index >= applied count) re-applies THROUGH it. Makes every
  // state reachable, including the pristine state (clicking the oldest applied step).
  const U = undoStack.length;
  const want = index < U ? index : index + 1;
  let guard = 0;
  while (undoStack.length > want && guard++ < 10000) { if (!(await _undoOne())) break; }
  while (undoStack.length < want && guard++ < 10000) { if (!(await _redoOne())) break; }
}

// T136 S2b: after a data replay lands, open record surfaces (useRecordLiveSync)
// must refetch authoritatively, punching through the 5s own-patch optimistic
// keep that would otherwise swallow the replay's SSE echo (see the T136 fix note
// above patchItems' return).
//
// T983: that is the general "this row is stale, refetch it" announcement, not
// something specific to undo -- it now goes through state/rowRefresh, which link
// writes use as well. The record-cache drop stays here rather than moving into
// the notifier: api/recordCache imports api/baserow, so a notifier that touched
// the cache would close an import cycle with the API layer that emits from it
// (T791: a cycle is only ever one module-level eager read away from a blank page).
function _announceStale(touched) {
  try {
    (touched || []).forEach(({ tableId, rowId }) => invalidateRecord(tableId, rowId));
    if (touched && touched.length) notifyRowsStale(touched);
  } catch (_e) { /* best-effort; the writes already landed */ }
}

// T1269: `ctx` is the ORIGIN of the action being replayed -- the widget whose
// fill/paste created this entry. Undo is not a privileged channel: it replays
// a user operation, so it must present the same identity the original write
// did, or a multi-row replay walks past the per-widget bulk-edit gate that
// the forward write obeyed. Deliberately NOT a sentinel like Raw Data's
// '__raw': that one is safe because the server re-checks owner, while an
// '__undo' pass would be a bypass anybody could type.
function patchItems(items, useNew, ctx) {
  // Group by table, then by row. A single-row group replays through the normal
  // per-row PATCH (keeps the audit old-vs-new diff + T49 assignee-notify
  // semantics of a manual edit); multi-row groups (fill/paste undo-redo) go as
  // ONE bulk-patch request per table -- same reason the fill itself is batched:
  // the old per-row loop was slow and died with the page.
  const byTable = new Map();
  items.forEach(it => {
    if (!byTable.has(it.tableId)) byTable.set(it.tableId, new Map());
    const rows = byTable.get(it.tableId);
    if (!rows.has(it.rowId)) rows.set(it.rowId, {});
    rows.get(it.rowId)[it.ft] = useNew ? it.newVal : it.oldVal;
  });
  const ps = [];
  byTable.forEach((rows, tableId) => {
    if (rows.size === 1) {
      const [rowId, payload] = rows.entries().next().value;
      // T1367: pass the SAME context the multi-row branch below already passes.
      // Undoing one row dropped it while undoing several kept it, so a replayed
      // single-cell edit reached the server with no widget named -- invisible
      // until a per-widget rule needs to know which placement the write speaks
      // for (and bulk undo was already being judged by one, via allowBulkEdit).
      ps.push(patchBrRecord(tableId, rowId, payload, ctx?.pageId ?? null, ctx?.widgetId ?? null, ctx?.recordTableId ?? null));   // T1958
    } else {
      const batch = [...rows.entries()].map(([rowId, payload]) => ({ id: rowId, ...payload }));
      ps.push(bulkPatchBrRows(tableId, batch, ctx?.pageId ?? null, ctx?.widgetId ?? null));
    }
  });
  // T136 fix (the maintainer 2026-07-10): replayed values must reach any OPEN record
  // view. The SSE echo of an undo PATCH can be swallowed by the view's 5s
  // own-patch optimistic keep (useRecordLiveSync) -- and it is the LAST event,
  // so the view froze on the pre-undo value until a manual page refresh.
  // After the PATCHes land: drop the record cache for every touched row and
  // broadcast the pairs; record surfaces listen and refetch authoritatively.
  return Promise.all(ps).then(res => {
    const touched = [];
    byTable.forEach((rows, tableId) => {
      rows.forEach((_payload, rowId) => { touched.push({ tableId, rowId }); });
    });
    _announceStale(touched);
    return res;
  });
}

export const undoStore = {
  // generic action: { label?, op?, sub?, full?, kind?, final?, undo, redo }
  // final (T2574) = no Redo after its Undo. An undo may throw an error with
  // `undoMessage`: that sentence is shown instead of the general one
  // (`undoDone`: only a note, the change IS taken back; `undoRetry`: the step stays on the
  // stack to be tried again; `undoAction`: a button in the toast, see utils/toast).
  // op = icon key for the history menu, full = the untruncated object list for
  // its tooltip (a batch names two widgets/rows and counts the rest).
  recordAction(action) {
    if (action && (action.undo || action.redo)) {
      pushAction({ undo: action.undo, redo: action.redo, label: action.label || 'Change', op: action.op || null, sub: action.sub, full: action.full || null, kind: action.kind || 'data', final: !!action.final, ts: Date.now() });
    }
  },
  // convenience for cell / fill / paste edits
  record(items, label, meta = null) {
    if (!items || !items.length) return;
    const ctx = meta?.ctx || null;
    pushAction({ undo: () => patchItems(items, false, ctx), redo: () => patchItems(items, true, ctx), label: label || 'Edit cells', op: meta?.op || 'cell', sub: meta?.sub, full: meta?.full || null, kind: 'data', ts: Date.now() });
  },
  undo() {
    // T862: newest step wins -- the active editor override or the data stack.
    if (undoUsesOverride()) {
      const ov = activeOverride('undo');
      tapePush(ov);
      try { ov.undo(); } catch (e) {}
      return;
    }
    if (!undoStack.length) return;
    tapePush(null);                       // null = the native data stack
    return _undoOne();
  },
  redo() {
    // Retrace the tape: re-apply whatever was undone LAST, whichever stack it
    // came from. A dangling entry (editor unmounted, stack already re-applied)
    // is dropped rather than trusted.
    while (redoTape.length) {
      const side = redoTape[redoTape.length - 1];
      if (side === null) {
        if (redoStack.length) { redoTape.pop(); return _redoOne(); }
      } else if (overrideStack.includes(side) && side.canRedo) {
        redoTape.pop();
        try { side.redo(); } catch (e) {}
        return;
      }
      redoTape.pop();
    }
    const ov = activeOverride('redo');
    if (ov) { try { ov.redo(); } catch (e) {} return; }
    return _redoOne();
  },
  canUndo: () => !!activeOverride('undo') || undoStack.length > 0,
  canRedo: () => !!activeOverride('redo') || redoStack.length > 0,
  // History of the ACTIVE context (the same stack undo() would act on -- see
  // panelOverride -- else the native data stack): ordered oldest -> newest, each
  // { label, kind, ts, dir:'undo'|'redo' }. The boundary
  // between dir:'undo' (applied) and dir:'redo' (undone) entries is the current position.
  history() {
    // Use the active editor's history only when it actually HAS content. An editor
    // registers its override even before any edit, so an empty one must fall through
    // to the native data stack -- matching undo()/canUndo(), which already do. Without
    // this, a routine data edit (e.g. a kanban move) lit the button but showed an
    // empty history because an empty page-editor override was on top.
    // T862: the panel follows the SAME choice as undo(), so key, Topbar button
    // and this list can never describe different stacks again (the divergence
    // T78 fixed once). jumpTo stays INSIDE one stack on purpose -- it replays a
    // whole RUN of steps, which has no meaning across two independent ones.
    const ov = panelOverride();
    if (ov) return typeof ov.history === 'function' ? ov.history() : [];
    return _nativeHistory();
  },
  // Jump to a step from history() by its index; undo/redo as far as needed.
  jumpTo(index) {
    const ov = panelOverride();
    if (ov) return typeof ov.jumpTo === 'function' ? ov.jumpTo(index) : undefined;
    return _nativeJumpTo(index);
  },
  // Active editors register an override so the single Topbar control reflects their stack.
  // pushOverride/popOverride keep a stack (designer on top of page editor); pop by reference.
  pushOverride(o) { if (o) { overrideStack.push(o); emit(); } },
  popOverride(o) { const n = overrideStack.length; overrideStack = overrideStack.filter(x => x !== o); if (overrideStack.length !== n) emit(); },
  // Back-compat shims (single slot) for callers not yet migrated / parallel sessions.
  setOverride(o) {
    if (shimSlot) overrideStack = overrideStack.filter(x => x !== shimSlot);
    shimSlot = o || null;
    if (o) overrideStack.push(o);
    emit();
  },
  clearOverride() {
    if (shimSlot) overrideStack = overrideStack.filter(x => x !== shimSlot);
    shimSlot = null;
    emit();
  },
  ping() { emit(); }, // called by an editor after snapshot/undo/redo to refresh the icon
  subscribe(fn) { listeners.add(fn); return () => { listeners.delete(fn); }; },
};

// React hook: re-renders the subscriber whenever the stacks change.
export function useUndoState() {
  const [, force] = useState(0);
  useEffect(() => undoStore.subscribe(() => force(n => n + 1)), []);
  return { canUndo: undoStore.canUndo(), canRedo: undoStore.canRedo() };
}

// Global keyboard shortcuts (Ctrl/Cmd+Z = undo, Ctrl+Shift+Z or Ctrl+Y = redo).
// Skipped while typing in an editable field so native text-undo still works.
if (typeof window !== 'undefined' && !window.__edabloUndoKbd) {
  window.__edabloUndoKbd = true;
  document.addEventListener('keydown', e => {
    if (!(e.ctrlKey || e.metaKey)) return;
    const el = document.activeElement;
    const tag = el && el.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
    const k = (e.key || '').toLowerCase();
    // T136 S6: gate on canUndo()/canRedo() (override-aware) instead of the raw
    // native stack -- a future editor override without its own key handler still
    // gets Ctrl+Z. Editors WITH capture handlers (designer window-capture, page
    // editor document-capture) consumed the event earlier, so nothing changes there.
    if (k === 'z' && !e.shiftKey) {
      if (undoStore.canUndo()) { e.preventDefault(); e.stopImmediatePropagation(); undoStore.undo(); }
    } else if ((k === 'z' && e.shiftKey) || k === 'y') {
      if (undoStore.canRedo()) { e.preventDefault(); e.stopImmediatePropagation(); undoStore.redo(); }
    }
  });
}
