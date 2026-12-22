// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/usePageHistory.js
//
// The page editor's undo/redo subsystem, lifted whole out of usePageEditor.js
// (T1678). Not moved because it looked tidy: usePageEditor.js stood at 1021/1021
// with no room for one more function, and a window scan of the file -- the T1670
// method, measure candidate windows instead of picking by theme -- found this
// block has ZERO references to anything defined below it and exactly ONE name
// used outside it.
//
// That one public name is `pushHistory`, and WHY the surface is so small is worth
// keeping in view: `undo`, `redo`, `history` and `jumpTo` are NOT returned by
// usePageEditor. They leave only through undoStore.pushOverride below. Put any of
// them in a return block and this seam stops existing.
//
// ⚠ `pushHistory` MUST keep a stable identity. It sits in two dependency arrays
// (onLayoutSave, onSectionLayoutSave) among eight call sites, so a function with a
// fresh identity per render would invalidate both every render and re-render
// whatever is memoised on them. Nothing would throw and no gate would notice -- it
// would show up as the grid feeling heavy. Its `useCallback(..., [])` is carried
// across verbatim for that reason; the object this hook returns is new each render,
// which is harmless, but the function inside it must not be.
//
// Everything the block needs from the editor is passed in; nothing is read back.
import { useCallback, useEffect, useRef } from 'react';
import { stepMeta } from '../utils/undoLabels';
import { undoStore } from '../state/undoStore';

// T2155: parked page stacks for the browser session, keyed by pageId. T862 made
// the stacks per page by RESETTING them on every page change, so editing page A,
// visiting page B and coming back to A left A with an empty history (reported by
// a tester: undo and the history panel were useless across page switches). The
// outgoing page's stacks are parked here (effect cleanup, also on unmount) and
// the incoming page's are restored. Module scope = survives InterfacePage
// unmounting; a reload still starts fresh, like the data stack. LRU-capped so an
// all-day session stays bounded (each page keeps its own HIST_MAX steps).
const PARKED_MAX = 30;
const parkedHistory = new Map();   // pageId -> { undo: [], redo: [] }
const parkHistory = (pageId, undo, redo) => {
  if (pageId == null) return;
  parkedHistory.delete(pageId);
  if (!undo.length && !redo.length) return;
  parkedHistory.set(pageId, { undo, redo });
  while (parkedHistory.size > PARKED_MAX) parkedHistory.delete(parkedHistory.keys().next().value);
};
const takeParkedHistory = (pageId) => {
  const p = pageId == null ? null : parkedHistory.get(pageId);
  if (p) parkedHistory.delete(pageId);
  return p || { undo: [], redo: [] };
};

export function usePageHistory({
  pageId, editMode, configRef, save, setConfig,
  setSaveError, saveErrorRef, lastSaveToastRef, reportSaveFailure,
}) {
  // F11 (page canvas): in-memory undo/redo over the whole page `config`. Snapshot
  // the config BEFORE each mutating action; undo/redo swap config + persist via
  // save() and never push history (no feedback loop). Rapid 'config' edits
  // (sliders/toggles/typing) coalesce into one step. The keydown handler is gated
  // to edit mode and registered in document-CAPTURE: it yields to the open record
  // layout designer (window-capture, higher priority) and takes precedence over
  // the global data-undo (undoStore, document-bubble). Conditional swallow -> when
  // our stack is empty the key cascades down so data-undo still works.
  const HIST_MAX = 50;
  const undoRef = useRef([]);
  const redoRef = useRef([]);
  const lastSnapRef = useRef({ t: 0, kind: '' });
  // T862: the page undo/redo stacks are PER PAGE. InterfacePage is mounted once
  // on the '*' route and only its pageId changes, so these refs used to carry
  // page A's snapshots into page B. Ctrl+Z there restored a foreign config into
  // state and POSTed it to B's URL (409 from the T830 guard) -- and the stale
  // stack ALSO made the key handler below swallow the shortcut instead of
  // letting it reach undoStore, so the nav edit the user had JUST made (T849
  // sidebar delete) could not be undone at all. Sibling of the [pageId] cleanup
  // above, which drops the pending debounced save for the same reason. Runs in
  // the effect BODY, not a cleanup: user events cannot interleave between the
  // render that changed pageId and this, and it avoids a setState on unmount.
  // T2155: "reset" now means "switch to THIS page's own stacks": restore what was
  // parked for it (empty for a page never edited this session) and park the
  // outgoing page's stacks in the cleanup, which still sees the old pageId. The
  // cleanup only touches the module map -- no setState, so unmount stays clean.
  useEffect(() => {
    const parked = takeParkedHistory(pageId);
    undoRef.current = parked.undo;
    redoRef.current = parked.redo;
    lastSnapRef.current = { t: 0, kind: '' };
    // A failed save belongs to the page it happened on: the banner would
    // otherwise describe a draft the designer is no longer looking at, and its
    // Retry would re-POST the previous page's body -- a guaranteed second 409.
    setSaveError(null);
    saveErrorRef.current = null;
    lastSaveToastRef.current = { key: '', t: 0 };
    undoStore.ping();
    return () => { parkHistory(pageId, undoRef.current, redoRef.current); };
    // Props are stable (refs and setState setters), so naming them changes
    // nothing at runtime -- it only lets the linter see what the block reads
    // now that these arrive from outside instead of being declared here.
  }, [pageId, setSaveError, saveErrorRef, lastSaveToastRef]);
  const pushHistory = useCallback((before, kind = 'discrete', label) => {
    if (before == null) return;
    const now = Date.now();
    const last = lastSnapRef.current;
    if (kind === 'config' && last.kind === 'config' && (now - last.t) < 500 && undoRef.current.length) {
      lastSnapRef.current = { t: now, kind };
      redoRef.current = [];
      return;   // coalesced into the open burst; its first label represents the step
    }
    lastSnapRef.current = { t: now, kind };
    // T1279: label arrives resolved -- "Columns — Zlecenia" plus the menu's glyph.
    undoRef.current.push({ s: JSON.parse(JSON.stringify(before)), ...stepMeta(label), full: label?.full ?? null, ts: now });
    if (undoRef.current.length > HIST_MAX) undoRef.current.shift();
    redoRef.current = [];
    undoStore.ping();
  }, []);
  const restoreConfig = useCallback((cfg) => {
    if (cfg == null) return;
    // Belt and braces to the [pageId] reset above: a snapshot from another page
    // must not reach state either, or the canvas paints a foreign page under this
    // URL while the write is being refused (T862).
    if (cfg.pageId && cfg.pageId !== pageId) { reportSaveFailure({ status: 'stale' }); return; }
    setConfig(cfg);
    save(cfg);
  }, [pageId, reportSaveFailure, save, setConfig]);
  const undo = useCallback(() => {
    if (!undoRef.current.length) return;
    const entry = undoRef.current.pop();
    if (configRef.current != null) redoRef.current.push({ ...entry, s: JSON.parse(JSON.stringify(configRef.current)) });
    restoreConfig(entry.s);
    undoStore.ping();
  }, [restoreConfig, configRef]);
  const redo = useCallback(() => {
    if (!redoRef.current.length) return;
    const entry = redoRef.current.pop();
    if (configRef.current != null) undoRef.current.push({ ...entry, s: JSON.parse(JSON.stringify(configRef.current)) });
    restoreConfig(entry.s);
    undoStore.ping();
  }, [restoreConfig, configRef]);
  // T78: mini-history over the page stack. history() lists every step oldest->newest
  // with the undo/redo cursor at the boundary; jumpTo(i) lands on the state after
  // action i in a SINGLE config swap (never N sequential undos).
  const history = useCallback(() => {
    const m = (dir) => (e) => ({ label: e.label || 'Edit', op: e.op || null, full: e.full || null, kind: 'page', ts: e.ts, dir });
    return [...undoRef.current.map(m('undo')), ...redoRef.current.slice().reverse().map(m('redo'))];
  }, []);
  const jumpTo = useCallback((i) => {
    if (configRef.current == null) return;
    const U = undoRef.current.length;
    const Rn = redoRef.current.length;
    const total = U + Rn;
    if (i < 0 || i >= total) return;
    // Directional (convention B): clicking an applied step reverts to BEFORE it;
    // clicking an undone step re-applies THROUGH it. target = new applied count.
    const target = (i < U) ? i : i + 1;
    if (target === U) return;       // no-op (cannot happen for a valid index)
    const liveState = JSON.parse(JSON.stringify(configRef.current));
    const redoChrono = redoRef.current.slice().reverse(); // closest-future -> furthest
    const states = [...undoRef.current.map(e => e.s), liveState, ...redoChrono.map(e => e.s)];
    const meta   = [...undoRef.current, ...redoChrono].map(e => ({ label: e.label, op: e.op, full: e.full, ts: e.ts }));
    const newUndo = [];
    for (let j = 0; j < target; j++) newUndo.push({ s: states[j], ...meta[j] });
    const newRedo = [];
    for (let k = total - 1; k >= target; k--) newRedo.push({ s: states[k + 1], ...meta[k] });
    undoRef.current = newUndo;
    redoRef.current = newRedo;
    restoreConfig(states[target]);
    undoStore.ping();
  }, [restoreConfig, configRef]);
  useEffect(() => {
    if (!editMode) return;
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      const k = (e.key || '').toLowerCase();
      // T862: this handler no longer decides WHICH stack answers. It used to
      // claim the key whenever the PAGE stack was non-empty, which made every
      // data and nav action recorded meanwhile unreachable (a sidebar delete
      // could not be undone by the person who had just touched the page). Ask
      // undoStore instead -- it owns the routing (newest step wins) and our own
      // override is registered there, so a page step still comes straight back
      // to undo()/redo() above. Capture phase is kept: it survives children that
      // stop propagation, and it still yields to the record-layout designer,
      // whose handler sits on window-capture, one phase earlier.
      if (k === 'z' && !e.shiftKey) {
        if (!undoStore.canUndo()) return;
        e.preventDefault(); e.stopImmediatePropagation(); undoStore.undo();
      } else if ((k === 'z' && e.shiftKey) || k === 'y') {
        if (!undoStore.canRedo()) return;
        e.preventDefault(); e.stopImmediatePropagation(); undoStore.redo();
      }
    };
    document.addEventListener('keydown', onKey, true);
    return () => document.removeEventListener('keydown', onKey, true);
  }, [editMode]);

  // T78: drive the SAME page-editor undo from the Topbar button (and expose the
  // mini-history) by registering an undoStore override while editing. Before this,
  // the button hit the data stack while Ctrl+Z hit the page stack -- they diverged.
  // Stacked under a record-layout designer: the designer pushes later, so it wins.
  const undoCbRef = useRef(undo);
  const redoCbRef = useRef(redo);
  const historyCbRef = useRef(history);
  const jumpToCbRef = useRef(jumpTo);
  useEffect(() => { undoCbRef.current = undo; }, [undo]);
  useEffect(() => { redoCbRef.current = redo; }, [redo]);
  useEffect(() => { historyCbRef.current = history; }, [history]);
  useEffect(() => { jumpToCbRef.current = jumpTo; }, [jumpTo]);
  useEffect(() => {
    if (!editMode) return undefined;
    const ov = {
      get canUndo() { return undoRef.current.length > 0; },
      get canRedo() { return redoRef.current.length > 0; },
      undo: () => undoCbRef.current(),
      redo: () => redoCbRef.current(),
      history: () => historyCbRef.current(),
      jumpTo: (i) => jumpToCbRef.current(i),
    };
    undoStore.pushOverride(ov);
    return () => undoStore.popOverride(ov);
  }, [editMode]);

  return { pushHistory };
}
