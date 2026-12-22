// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/useDesignerHistory.js
// T81 S7 (AUD-13 finish): in-memory undo/redo for the record-layout designer,
// relocated 1:1 from RecordLayoutDesigner.jsx. Owns the undo/redo stacks, the
// Ctrl+Z / Ctrl+Shift+Z / Ctrl+Y window-capture handler and the undoStore
// override registration (Topbar buttons + history list + jumpTo). The designer
// consumes only `snapshot`; undo/redo/history/jumpTo are driven through the
// undoStore override, exactly as before the split.
import { useRef, useCallback, useEffect } from 'react';
import { undoStore } from '../../state/undoStore';

export default function useDesignerHistory({
  gridRef, widgetsRef, headerGridRef, headerWidgetsRef, sectionsRef, viewsRef,
  setGrid, setWidgets, setHeaderGrid, setHeaderWidgets, setSections, setViews, setTouched,
}) {
  // F11: in-memory undo/redo for layout+config edits. Autosave is UNCHANGED --
  // undo/redo just set state + flip touched, and the existing debounced save
  // persists the result. snapshot() captures {grid,widgets} BEFORE each mutating
  // action; restore sets state directly (never via a mutator) so it can never
  // re-enter history (no feedback loop). Config keystroke-bursts coalesce into a
  // single step so Ctrl+Z does not undo character-by-character.
  const HIST_MAX = 50;
  const undoRef = useRef([]);
  const redoRef = useRef([]);
  const lastSnapRef = useRef({ t: 0, kind: '' });
  const _clone = () => ({
    grid:          JSON.parse(JSON.stringify(gridRef.current)),
    widgets:       JSON.parse(JSON.stringify(widgetsRef.current)),
    headerGrid:    JSON.parse(JSON.stringify(headerGridRef.current)),
    headerWidgets: JSON.parse(JSON.stringify(headerWidgetsRef.current)),
    sections:      JSON.parse(JSON.stringify(sectionsRef.current)),
    views:         viewsRef.current,      // T684: replaced, never mutated
  });
  const snapshot = useCallback((kind = 'discrete', label) => {
    const now = Date.now();
    const last = lastSnapRef.current;
    if (kind === 'config' && last.kind === 'config' && (now - last.t) < 600 && undoRef.current.length) {
      lastSnapRef.current = { t: now, kind };
      redoRef.current = [];
      return;   // coalesced into the open burst; its first label represents the step
    }
    lastSnapRef.current = { t: now, kind };
    undoRef.current.push({ s: _clone(), label: label || 'Edit', ts: now });
    if (undoRef.current.length > HIST_MAX) undoRef.current.shift();
    redoRef.current = [];
    undoStore.ping(); // refresh Topbar icon
  }, []);
  const applySnapshot = useCallback((snap) => {
    if (!snap) return;
    setGrid(snap.grid);
    setWidgets(snap.widgets);
    if (snap.headerGrid)    setHeaderGrid(snap.headerGrid);
    if (snap.headerWidgets) setHeaderWidgets(snap.headerWidgets);
    if (snap.sections)      setSections(snap.sections);
    if (snap.views)         setViews(snap.views);
    setTouched(true);
  }, []);
  const undo = useCallback(() => {
    if (!undoRef.current.length) return;
    const entry = undoRef.current.pop();
    redoRef.current.push({ s: _clone(), label: entry.label, ts: entry.ts });
    applySnapshot(entry.s);
    undoStore.ping();
  }, [applySnapshot]);
  const redo = useCallback(() => {
    if (!redoRef.current.length) return;
    const entry = redoRef.current.pop();
    undoRef.current.push({ s: _clone(), label: entry.label, ts: entry.ts });
    applySnapshot(entry.s);
    undoStore.ping();
  }, [applySnapshot]);
  // T78: mini-history over the designer stack. history() lists every step
  // oldest->newest with the undo/redo cursor at the boundary; jumpTo(i) lands on
  // the state after action i in a SINGLE state swap (never N sequential undos).
  const history = useCallback(() => {
    const u = undoRef.current.map(e => ({ label: e.label || 'Edit', kind: 'layout', ts: e.ts, dir: 'undo' }));
    const r = redoRef.current.slice().reverse().map(e => ({ label: e.label || 'Edit', kind: 'layout', ts: e.ts, dir: 'redo' }));
    return [...u, ...r];
  }, []);
  const jumpTo = useCallback((i) => {
    const U = undoRef.current.length;
    const R = redoRef.current.length;
    const total = U + R;
    if (i < 0 || i >= total) return;
    // Directional (convention B): clicking an applied step reverts to BEFORE it;
    // clicking an undone step re-applies THROUGH it. target = new applied count.
    const target = (i < U) ? i : i + 1;
    if (target === U) return;       // no-op (cannot happen for a valid index)
    const liveState = _clone();
    const redoChrono = redoRef.current.slice().reverse(); // closest-future -> furthest
    const states = [...undoRef.current.map(e => e.s), liveState, ...redoChrono.map(e => e.s)];
    const labels = [...undoRef.current.map(e => e.label), ...redoChrono.map(e => e.label)];
    const tss    = [...undoRef.current.map(e => e.ts),    ...redoChrono.map(e => e.ts)];
    const newUndo = [];
    for (let j = 0; j < target; j++) newUndo.push({ s: states[j], label: labels[j], ts: tss[j] });
    const newRedo = [];
    for (let k = total - 1; k >= target; k--) newRedo.push({ s: states[k + 1], label: labels[k], ts: tss[k] });
    undoRef.current = newUndo;
    redoRef.current = newRedo;
    applySnapshot(states[target]);
    undoStore.ping();
  }, [applySnapshot]);
  useEffect(() => {
    const onKey = (e) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      const k = (e.key || '').toLowerCase();
      if (k === 'z' && !e.shiftKey) {
        // Only own Ctrl+Z while WE have something to undo; otherwise let the key
        // fall through to the global data-undo (undoStore) document handler.
        if (!undoRef.current.length) return;
        e.preventDefault(); e.stopImmediatePropagation(); undo();
      } else if ((k === 'z' && e.shiftKey) || k === 'y') {
        if (!redoRef.current.length) return;
        e.preventDefault(); e.stopImmediatePropagation(); redo();
      }
    };
    // Window-capture = highest priority: fires before the page-editor handler
    // (document-capture) and the global data-undo (undoStore, document-bubble), so
    // the cascade is designer -> page editor -> data, each yielding when empty.
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  }, [undo, redo]);

  // Register as undoStore override: Topbar icon lights up + button click works
  // even when no data edit was made. Stable refs hold latest callbacks.
  const undoCbRef = useRef(undo);
  const redoCbRef = useRef(redo);
  const historyCbRef = useRef(history);
  const jumpToCbRef = useRef(jumpTo);
  useEffect(() => { undoCbRef.current = undo; }, [undo]);
  useEffect(() => { redoCbRef.current = redo; }, [redo]);
  useEffect(() => { historyCbRef.current = history; }, [history]);
  useEffect(() => { jumpToCbRef.current = jumpTo; }, [jumpTo]);
  useEffect(() => {
    // Build the override ONCE so push/pop share identity (popOverride filters by
    // reference). Stacked: a designer opened over the page editor wins because the
    // last pushed override is the top of the stack.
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
  }, []);

  return { snapshot };
}
