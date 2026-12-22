// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/useSectionOps.js -- every operation that changes the
// SHAPE of a record layout's sections (T1179 S5, split out of
// RecordLayoutDesigner.jsx at 1673 lines).
//
// Add, delete, rename, reorder, duplicate, collapse, move a widget between
// sections, drop one into a section: the verbs on one data structure, and the
// only places `sections` is written. Having them in one file is the point --
// "what can change a section?" used to be answered by reading 290 lines
// scattered through a 1673-line component, and every one of them also has to
// remember setTouched, which is exactly the kind of thing forgotten once and
// then behaving like a lost save.
//
// The parameter list is the honest coupling and it was MEASURED (24 names read
// from the component, 0 read from below it) rather than guessed -- the check
// that would have stopped the same move going wrong in S4.
import { readJSON, writeJSON } from '../../utils/storage';
import {
  HEADER_WIDGET_TYPES, RECORD_CLIP, defaultConfig, genId, gridSig,
} from './constants';

export const newRecordSection = () => ({
  id: 'sec_' + Math.random().toString(16).slice(2, 10),
  header: { visible: false, title: '', frameStyle: 'border', bgColor: 'none', buttons: [], print: true },
  body: { kind: 'composer', grid: [] },
});

// T684: a layout can have tabs, and every INDEX a canvas hands over counts the
// sections of the tab on screen, while `sections` holds all of them. `scope` is the
// one translation: inView = the visible subset, stamp = put a new section on this tab.
export const WHOLE_LAYOUT = { inView: (s) => s, stamp: (sec) => sec };

function insertSection(s, sec, atIndex, scope) {
  const vis = scope.inView(s);
  const at = atIndex == null || atIndex >= vis.length
    ? (vis.length ? s.indexOf(vis[vis.length - 1]) + 1 : s.length)
    : s.indexOf(vis[Math.max(0, atIndex)]);
  const next = [...s];
  next.splice(at, 0, scope.stamp(sec));
  return next;
}

export function useSectionOps({
  _clipWidgets,
  addAtY,
  fields,
  grid,
  headerGrid,
  headerWidgets,
  recordRegistry,
  scope = WHOLE_LAYOUT,
  sections,
  sectionsRef,
  setGrid,
  setHeaderGrid,
  setHeaderPickerY,
  setHeaderWidgets,
  setJustCopied,
  setPickerTarget,
  setPickerY,
  setSections,
  setSelectedId,
  setSetupId,
  setSetupSectionId,
  setTouched,
  setWidgets,
  snapshot,
  widgets,
}) {
  // ── T44 S6d: section operations (sections mode only) ───────────────────────
  const addSection = (atIndex = null) => {
    snapshot('discrete', 'Add section');
    setSections(s => insertSection(s, newRecordSection(), atIndex, scope));
    setTouched(true);
  };
  // T50 (S4): cross-section drag primitives — same contract SectionedCanvas
  // uses on pages (usePageEditor), mapped onto the designer's per-section
  // grids ({i,x,y,w,h}) + flat widgets map. Record sections are composer-only
  // (no full-bleed guard needed); RGL compacts any residual overlap on render
  // and the next intra-section drag persists the compacted grid.
  const moveWidgetBetweenSections = (fromSecId, wid, toSecId, at = null) => {
    if (!fromSecId || !toSecId || fromSecId === toSecId) return;
    const src = sectionsRef.current.find(s => s.id === fromSecId);
    const g = (src?.body?.grid ?? []).find(x => x.i === wid);
    if (!g) return;
    snapshot('discrete', 'Move widget');
    setSections(s => s.map(sec => {
      if (sec.id === fromSecId) return { ...sec, body: { ...sec.body, grid: (sec.body?.grid ?? []).filter(x => x.i !== wid) } };
      if (sec.id === toSecId) {
        const grid = sec.body?.grid ?? [];
        const w = Math.max(1, g.w ?? 12), h = Math.max(1, g.h ?? 2);
        const x = at ? Math.min(Math.max(at.x ?? 0, 0), Math.max(0, 24 - w)) : 0;
        const y = at ? Math.max(0, at.y ?? 0) : grid.reduce((m, it) => Math.max(m, (it.y ?? 0) + (it.h ?? 2)), 0);
        const shifted = at ? grid.map(it => ((it.y ?? 0) >= y ? { ...it, y: (it.y ?? 0) + h } : it)) : grid;
        return { ...sec, body: { ...sec.body, kind: 'composer', grid: [...shifted, { ...g, x, y }] } };
      }
      return sec;
    }));
    setTouched(true);
  };
  const createSectionFromWidget = (fromSecId, wid, atIndex = null) => {
    const src = sectionsRef.current.find(s => s.id === fromSecId);
    const g = (src?.body?.grid ?? []).find(x => x.i === wid);
    if (!g) return;
    snapshot('discrete', 'Move to new section');
    setSections(s => {
      const stripped = s.map(sec => sec.id === fromSecId
        ? { ...sec, body: { ...sec.body, grid: (sec.body?.grid ?? []).filter(x => x.i !== wid) } }
        : sec);
      const sec = newRecordSection();
      sec.body.grid = [{ ...g, x: Math.min(Math.max(g.x ?? 0, 0), Math.max(0, 24 - Math.max(1, g.w ?? 12))), y: 0 }];
      return insertSection(stripped, sec, atIndex, scope);
    });
    setTouched(true);
  };
  // T50 multi: the batch halves of the same contract. Without these the cross-section
  // hook has no commit path for a 2+ selection and silently cancels the drop (the
  // chip + marker still paint, so it looks like the drag "did nothing").
  // Relative layout is preserved: `at` is where the dragged ANCHOR lands, every other
  // widget keeps its offset from it (x clamped to the grid, the group lifted back down
  // if an offset would put a row above 0). Target rows at/under the group shift by the
  // group's height; RGL compacts the rest on render, as with the single-widget move.
  const moveWidgetsBetweenSections = (fromSecId, ids, toSecId, at = null, anchorId = null) => {
    if (!fromSecId || !toSecId || fromSecId === toSecId || !ids?.length) return;
    const idSet = new Set(ids);
    const src = sectionsRef.current.find(s => s.id === fromSecId);
    const moving = (src?.body?.grid ?? []).filter(x => idSet.has(x.i));
    if (!moving.length) return;
    snapshot('discrete', 'Move ' + moving.length + ' widgets');
    setSections(s => s.map(sec => {
      if (sec.id === fromSecId) return { ...sec, body: { ...sec.body, grid: (sec.body?.grid ?? []).filter(x => !idSet.has(x.i)) } };
      if (sec.id === toSecId) {
        const grid = sec.body?.grid ?? [];
        const anchor = (anchorId && moving.find(x => x.i === anchorId))
          || moving.slice().sort((a, b) => ((a.y ?? 0) - (b.y ?? 0)) || ((a.x ?? 0) - (b.x ?? 0)))[0];
        const baseX = (at && typeof at.x === 'number') ? at.x : 0;
        const baseY = (at && typeof at.y === 'number') ? at.y
          : grid.reduce((m, it) => Math.max(m, (it.y ?? 0) + (it.h ?? 2)), 0);
        let placed = moving.map(g => {
          const w = Math.max(1, g.w ?? 12);
          return {
            ...g,
            x: Math.min(Math.max(baseX + ((g.x ?? 0) - (anchor.x ?? 0)), 0), Math.max(0, 24 - w)),
            y: baseY + ((g.y ?? 0) - (anchor.y ?? 0)),
          };
        });
        const lift = Math.min(...placed.map(p => p.y));
        if (lift < 0) placed = placed.map(p => ({ ...p, y: p.y - lift }));
        const top = Math.min(...placed.map(p => p.y));
        const span = Math.max(...placed.map(p => p.y + Math.max(1, p.h ?? 2))) - top;
        const shifted = at ? grid.map(it => ((it.y ?? 0) >= top ? { ...it, y: (it.y ?? 0) + span } : it)) : grid;
        return { ...sec, body: { ...sec.body, kind: 'composer', grid: [...shifted, ...placed] } };
      }
      return sec;
    }));
    setTouched(true);
  };
  const createSectionFromWidgets = (fromSecId, ids, atIndex = null) => {
    if (!ids?.length) return;
    const idSet = new Set(ids);
    const src = sectionsRef.current.find(s => s.id === fromSecId);
    const moving = (src?.body?.grid ?? []).filter(x => idSet.has(x.i));
    if (!moving.length) return;
    snapshot('discrete', 'Move ' + moving.length + ' widgets to new section');
    setSections(s => {
      const stripped = s.map(sec => sec.id === fromSecId
        ? { ...sec, body: { ...sec.body, grid: (sec.body?.grid ?? []).filter(x => !idSet.has(x.i)) } }
        : sec);
      const minY = Math.min(...moving.map(g => g.y ?? 0));
      const sec = newRecordSection();
      sec.body.grid = moving.map(g => ({
        ...g,
        x: Math.min(Math.max(g.x ?? 0, 0), Math.max(0, 24 - Math.max(1, g.w ?? 12))),
        y: Math.max(0, (g.y ?? 0) - minY),
      }));
      return insertSection(stripped, sec, atIndex, scope);
    });
    setTouched(true);
  };
  const moveSection = (secId, dir) => {
    snapshot('discrete', 'Move section');
    setSections(s => {
      const vis = scope.inView(s);
      const v = vis.findIndex(x => x.id === secId);
      if (v < 0 || !vis[v + dir]) return s;
      const i = s.indexOf(vis[v]), j = s.indexOf(vis[v + dir]);
      const ns = [...s]; [ns[i], ns[j]] = [ns[j], ns[i]]; return ns;
    });
    setTouched(true);
  };
  // Arbitrary reorder for drag-and-drop in the section nav: move `activeId` to
  // where `overId` sits, against the FULL section list (untitled sections that
  // never appear as nav tabs shift along correctly).
  const reorderSection = (activeId, overId) => {
    if (activeId === overId) return;
    snapshot('discrete', 'Reorder section');
    setSections(s => {
      const from = s.findIndex(x => x.id === activeId);
      const to = s.findIndex(x => x.id === overId);
      if (from < 0 || to < 0 || from === to) return s;
      const ns = [...s];
      ns.splice(to, 0, ns.splice(from, 1)[0]);
      return ns;
    });
    setTouched(true);
  };
  const removeSection = (secId) => {
    if (scope.inView(sectionsRef.current).length <= 1) return;   // a layout (and each of its tabs) keeps one section
    snapshot('discrete', 'Remove section');
    const sec = sectionsRef.current.find(x => x.id === secId);
    const ids = (sec?.body?.grid ?? []).map(g => g.i);
    setSections(s => s.filter(x => x.id !== secId));
    if (ids.length) setWidgets(w => { const n = { ...w }; ids.forEach(i => delete n[i]); return n; });
    setSetupSectionId(p => (p === secId ? null : p));
    setTouched(true);
  };
  const saveSectionLayout = (secId, flat) => {
    const next = flat.map(w => ({ i: w.id, x: w.x, y: w.y, w: w.w, h: w.h }));
    // T136 S3: intra-section drag/resize was the only designer mutation without
    // a history step (audit 2026-07-10). Snapshot BEFORE applying; the gridSig
    // guard skips the no-op layout echoes InterfaceCanvas emits on mount /
    // height-observer, so Ctrl+Z never lands on a phantom step.
    const cur = (sectionsRef.current ?? []).find(s => s.id === secId)?.body?.grid ?? [];
    if (gridSig(next) !== gridSig(cur)) snapshot('discrete', 'Move/resize');
    setSections(s => s.map(sec => sec.id === secId
      ? { ...sec, body: { ...sec.body, kind: 'composer', grid: next } }
      : sec));
    setTouched(true);
  };
  const patchSectionHeader = (secId, partial) => {
    snapshot('config', 'Edit section');
    setSections(s => s.map(sec => sec.id === secId ? { ...sec, header: { ...sec.header, ...partial } } : sec));
    setTouched(true);
  };
  // Add a field/special widget into a specific section at a gap Y (mirrors addAtY).
  const addToSection = (secId, key, atY) => {
    const meta = recordRegistry[key]; if (!meta) return;
    snapshot('discrete', key.startsWith('f:') ? 'Add field' : 'Add widget');
    const isField = key.startsWith('f:');
    const type = isField ? 'field' : key;
    const sz = meta.defaultSize ?? { w: 12, h: 2 };
    const id = genId();
    const cfg = isField
      ? { fieldId: key.slice(2), size: 'default', titleMode: 'visible', descriptionMode: 'off' }   // no baked title -> inherits the live field name
      : defaultConfig(type);
    setSections(s => s.map(sec => {
      if (sec.id !== secId) return sec;
      const g = sec.body?.grid ?? [];
      const y = atY != null ? atY : g.reduce((m, x) => Math.max(m, (x.y ?? 0) + (x.h ?? 2)), 0);
      const shifted = atY != null ? g.map(x => ((x.y ?? 0) >= atY ? { ...x, y: (x.y ?? 0) + sz.h } : x)) : g;
      return { ...sec, body: { ...sec.body, kind: 'composer', grid: [...shifted, { i: id, x: 0, y, w: sz.w, h: sz.h }] } };
    }));
    setWidgets(w => ({ ...w, [id]: { type, config: cfg } }));
    setSelectedId(id);
    setSetupId(id);
    setSetupSectionId(null);
    setPickerTarget(null);
    setTouched(true);
  };
  // T44: copy a section widget to clipboard, paste at the bottom of any section
  // (record-detail + forms parity with pages). Separate key from page widgets so
  // dashboard widgets and record field widgets never cross-paste.
  // T44: copy ANY record widget (section body, flat grid, or header field) to
  // clipboard, paste from any "+" picker (record-detail + forms parity with
  // pages). Separate key from page widgets so dashboard widgets and record field
  // widgets never cross-paste.
  const copyWidget = (id) => {
    const srcW = widgets[id] ?? headerWidgets[id]; if (!srcW) return;
    const srcG = sectionsRef.current.flatMap(s => s.body?.grid ?? []).find(g => g.i === id)
      ?? grid.find(g => g.i === id)
      ?? headerGrid.find(g => g.i === id);
    writeJSON(RECORD_CLIP, { type: srcW.type, config: srcW.config ?? {}, w: srcG?.w ?? 12, h: srcG?.h ?? 2 });
    setJustCopied(id);
    setTimeout(() => setJustCopied(c => (c === id ? null : c)), 1400);
  };
  const pasteToSection = (secId) => {
    const items = _clipWidgets(readJSON(RECORD_CLIP, null));
    if (!items.length) return;
    snapshot('discrete', items.length > 1 ? ('Paste ' + items.length + ' widgets') : 'Paste');
    const placed = items.map(it => ({ id: genId(), w: it.w ?? 12, h: it.h ?? 2, type: it.type, config: it.config ?? {} }));
    setSections(s => s.map(sec => {
      if (sec.id !== secId) return sec;
      const g = sec.body?.grid ?? [];
      let y = g.reduce((m, x) => Math.max(m, (x.y ?? 0) + (x.h ?? 2)), 0);   // stack at the bottom
      const added = placed.map(p => { const box = { i: p.id, x: 0, y, w: p.w, h: p.h }; y += p.h; return box; });
      return { ...sec, body: { ...sec.body, kind: 'composer', grid: [...g, ...added] } };
    }));
    setWidgets(prev => { const n = { ...prev }; placed.forEach(p => { n[p.id] = { type: p.type, config: { ...p.config } }; }); return n; });
    const last = placed[placed.length - 1];
    setSelectedId(last.id);
    setSetupId(last.id);
    setSetupSectionId(null);
    setPickerTarget(null);
    setTouched(true);
  };
  // Paste the clipboard widget into the flat (non-sections) layout body.
  const pasteFlat = () => {
    const items = _clipWidgets(readJSON(RECORD_CLIP, null));
    if (!items.length) return;
    snapshot('discrete', items.length > 1 ? ('Paste ' + items.length + ' widgets') : 'Paste');
    const placed = items.map(it => ({ id: genId(), w: it.w ?? 12, h: it.h ?? 2, type: it.type, config: it.config ?? {} }));
    setGrid(g => {
      let y = g.reduce((m, x) => Math.max(m, (x.y ?? 0) + (x.h ?? 2)), 0);
      const added = placed.map(p => { const box = { i: p.id, x: 0, y, w: p.w, h: p.h }; y += p.h; return box; });
      return [...g, ...added];
    });
    setWidgets(prev => { const n = { ...prev }; placed.forEach(p => { n[p.id] = { type: p.type, config: { ...p.config } }; }); return n; });
    const last = placed[placed.length - 1];
    setSelectedId(last.id);
    setSetupId(last.id);
    setPickerY(null);
    setTouched(true);
  };
  // Paste the clipboard widget into the always-on-top header canvas. The header
  // takes fields + HEADER_WIDGET_TYPES, so anything else in the clipboard is
  // dropped here (callers gate the Paste row on the same predicate).
  const pasteToHeader = () => {
    const items = _clipWidgets(readJSON(RECORD_CLIP, null))
      .filter(it => it.type === 'field' || HEADER_WIDGET_TYPES.includes(it.type));
    if (!items.length) return;
    snapshot('discrete', items.length > 1 ? ('Paste ' + items.length + ' widgets') : 'Paste');
    // Compute placements against the current headerGrid OUTSIDE the state updater --
    // React 18 may defer the updater fn, so a value built inside it is unsafe to read
    // back afterwards. Fold each new box in left-to-right, wrapping to a new row.
    let cur = [...headerGrid];
    const placed = [];
    for (const it of items) {
      const hid = 'h_' + Math.random().toString(16).slice(2, 10);
      const w = it.w ?? 6, h = it.h ?? 2;
      const usedRight = cur.reduce((m, g) => Math.max(m, (g.x ?? 0) + (g.w ?? 6)), 0);
      const x = usedRight + w <= 24 ? usedRight : 0;
      const y = usedRight + w <= 24 ? 0 : cur.reduce((m, g) => Math.max(m, (g.y ?? 0) + (g.h ?? 2)), 0);
      cur = [...cur, { i: hid, x, y, w, h }];
      placed.push({ id: hid, type: it.type, config: it.config ?? {} });
    }
    setHeaderGrid(cur);
    setHeaderWidgets(wm => { const n = { ...wm }; placed.forEach(p => { n[p.id] = { type: p.type, config: { ...p.config } }; }); return n; });
    const last = placed[placed.length - 1];
    setSelectedId(last.id);
    setSetupId(last.id);
    setHeaderPickerY(null);
    setTouched(true);
  };

  return {
    addSection,
    addToSection,
    copyWidget,
    createSectionFromWidget,
    createSectionFromWidgets,
    moveSection,
    moveWidgetBetweenSections,
    moveWidgetsBetweenSections,
    pasteFlat,
    pasteToHeader,
    pasteToSection,
    patchSectionHeader,
    removeSection,
    reorderSection,
    saveSectionLayout,
  };
}
