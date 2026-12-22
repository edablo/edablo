// SPDX-License-Identifier: AGPL-3.0-or-later
// components/crossSectionDrag.jsx
// T50 — cross-section widget drag&drop (Airtable model; PROMPT_T50).
//
// The native RGL drag LIVES IN THE SOURCE SECTION for the whole gesture (RGL
// has no cross-grid drag — each section is its own GridLayout — so we never
// hand the drag to another grid). On top we paint a light overlay driven by a
// global pointermove that is active only while dragging:
//   - over the HOME section  -> nothing (native RGL placeholder + live reflow)
//   - over ANOTHER section   -> hide the real tile + its placeholder (opacity
//     only — display:none/unmount would break RGL's drag tracking), show a
//     cursor chip (portal to body, escapes section overflow) + a ghost marker
//     at the computed drop cell; the target does NOT reflow (marker only —
//     it compacts once, on drop)
//   - over a GAP between/above/below sections -> chip + a "New section" band
//   - drop commits through the surface's primitives (onMoveWidgetToSection /
//     onCreateSectionFromWidget); anywhere non-droppable -> cancel and the
//     source grid re-syncs from props (InterfaceCanvas revert nonce)
//
// The hook owns zone state + the overlay; InterfaceCanvas only signals drag
// start/stop through the per-section `crossDrag` contract and keeps all grid
// mechanics. Shared by pages (usePageEditor) and record-detail/forms
// (RecordLayoutDesigner) since both render through SectionedCanvas.

import { useRef, useState, useCallback } from 'react';
import { Z } from '../constants';   // T1600: the layer scale
import portal from '../utils/portal';
import { Move, Plus } from 'lucide-react';
import { COLS, ROW_HEIGHT, MARGIN } from '../constants.js';
import useEscapeKey from '../hooks/useEscapeKey';

// Composer-grid horizontal containerPadding (SectionedCanvas sidePad for
// non-full-bleed sections). Full-bleed sections are never drop targets.
const SIDE_PAD = 5;
const PITCH = ROW_HEIGHT + MARGIN[1];

// Single source for the header/collapse rules SectionedCanvas renders with —
// the drag hook needs the SAME answer for droppability, so both import this
// instead of keeping two copies. (T44: the header strip shows when it has
// content; only headered sections are collapsible.)
export function sectionHeaderState(sec, collapsedMap) {
  const header = sec?.header ?? {};
  const showHeader = !!(
    ((header.title || '').trim() && (header.titleMode ?? 'visible') !== 'off') ||
    ((header.description || '').trim() && (header.descriptionMode ?? 'visible') !== 'off') ||
    // T1142: the section's runtime filter controls are the shared curated layer
    // now (tabs + dropdowns), so "has content" asks about both.
    (header.userDropdowns?.length) ||
    (header.userTabs?.length) ||
    (header.buttons?.length) ||
    (header.pdf?.enabled)          // T741 S3/S4: the export icon is header content too
  );
  const isCollapsed = showHeader && (collapsedMap?.[sec?.id] !== undefined ? collapsedMap[sec?.id] : !!header.defaultCollapsed);
  return { showHeader, isCollapsed };
}

export function useCrossSectionDrag({
  enabled, sections, secEls, rootRef, collapsedMap,
  onMoveWidgetToSection, onCreateSectionFromWidget,
  onMoveWidgetsToSection, onCreateSectionFromWidgets,   // T50 multi: batch commit primitives
}) {
  // Everything the stable handlers need, refreshed every render (the document
  // listeners must keep ONE identity for add/removeEventListener symmetry).
  const latest = useRef({});
  latest.current = { enabled, sections, collapsedMap, onMoveWidgetToSection, onCreateSectionFromWidget, onMoveWidgetsToSection, onCreateSectionFromWidgets };

  const dragRef = useRef(null);   // gesture state (rects, zone, cursor) — no re-renders per mousemove
  const chipRef = useRef(null);   // cursor chip element (moved via style.transform, not state)
  const [ui, setUi] = useState(null); // renderable snapshot { away, label, x, y, marker, band, srcSecId }

  const measure = useCallback(() => {
    const d = dragRef.current; if (!d) return;
    const rootEl = rootRef.current; if (!rootEl) return;
    const L = latest.current;
    d.rootRect = rootEl.getBoundingClientRect();
    d.secs = (L.sections ?? []).map(sec => {
      const el = sec?.id ? secEls.current?.[sec.id] : null;
      if (!el) return null;
      const rect = el.getBoundingClientRect();
      const { isCollapsed } = sectionHeaderState(sec, L.collapsedMap);
      const composer = (sec.body?.kind ?? 'composer') === 'composer';
      let grid = null;
      if (composer && !isCollapsed) {
        const gridEl = el.querySelector('.edablo-cross-grid');
        if (gridEl) {
          const gr = gridEl.getBoundingClientRect();
          const padTop = parseFloat(getComputedStyle(gridEl).paddingTop) || 0;
          const colW = (gr.width - SIDE_PAD * 2 - MARGIN[0] * (COLS - 1)) / COLS;
          grid = { rect: gr, padTop, colW };
        }
      }
      return { id: sec.id, rect, droppable: !!grid, grid };
    }).filter(Boolean);
  }, []);   // reads only refs — rootRef/secEls are stable ref objects

  const buildUi = useCallback((d) => {
    const z = d.zone;
    const away = z.kind !== 'home';
    let marker = null, band = null;
    if (z.kind === 'section') {
      const s = d.secs.find(x => x.id === z.secId);
      if (s?.grid) {
        const g = s.grid;
        // T50 multi: marker spans the whole group's bounding box (in grid units,
        // relative to the anchor's drop cell); single-widget = 1×(w,h) box.
        const gb = d.groupBox ?? { minDX: 0, minDY: 0, cols: d.w, rows: d.h };
        const mLeft = z.cx + gb.minDX, mTop = z.cy + gb.minDY;
        marker = {
          left: g.rect.left + SIDE_PAD + mLeft * (g.colW + MARGIN[0]),
          top: g.rect.top + g.padTop + mTop * PITCH,
          width: Math.max(24, gb.cols * g.colW + (gb.cols - 1) * MARGIN[0]),
          height: Math.max(20, gb.rows * ROW_HEIGHT + (gb.rows - 1) * MARGIN[1]),
        };
      }
    } else if (z.kind === 'gap' && d.rootRect) {
      const secs = d.secs;
      let cy;
      if (!secs.length) cy = d.rootRect.top + 20;
      else if (z.gapIndex <= 0) cy = secs[0].rect.top - 8;
      else if (z.gapIndex >= secs.length) cy = secs[secs.length - 1].rect.bottom + 8;
      else cy = (secs[z.gapIndex - 1].rect.bottom + secs[z.gapIndex].rect.top) / 2;
      band = { left: d.rootRect.left + 2, width: d.rootRect.width - 4, top: cy - 15, height: 30 };
    }
    return { srcSecId: d.srcSecId, away, label: d.label, count: d.ids?.length ?? 1, x: d.px, y: d.py, marker, band };
  }, []);

  const resolveZone = useCallback(() => {
    const d = dragRef.current; if (!d) return;
    const { px, py, rootRect } = d;
    const secs = d.secs ?? [];
    let zone = { kind: 'outside' };
    const SLACK = 28;
    if (rootRect && px >= rootRect.left - SLACK && px <= rootRect.right + SLACK) {
      const hit = secs.find(s => py >= s.rect.top && py <= s.rect.bottom && px >= s.rect.left && px <= s.rect.right);
      if (hit) {
        if (hit.id === d.srcSecId) zone = { kind: 'home' };
        else if (hit.droppable) {
          const g = hit.grid;
          const unitX = g.colW + MARGIN[0];
          const cx = Math.min(Math.max(Math.round((px - g.rect.left - SIDE_PAD) / unitX - d.w / 2), 0), Math.max(0, COLS - d.w));
          const cy = Math.max(0, Math.round((py - g.rect.top - g.padTop) / PITCH - d.h / 2));
          zone = { kind: 'section', secId: hit.id, cx, cy };
        } else zone = { kind: 'dead', secId: hit.id };   // full-bleed / collapsed target -> not droppable
      } else if (secs.length && py >= rootRect.top - SLACK && py <= rootRect.bottom + SLACK) {
        let gi = secs.length;
        for (let i = 0; i < secs.length; i++) { if (py < secs[i].rect.top) { gi = i; break; } }
        zone = { kind: 'gap', gapIndex: gi };
      }
    }
    d.zone = zone;
    const key = zone.kind + '|' + (zone.secId ?? '') + '|' + (zone.gapIndex ?? '') + '|' + (zone.cx ?? '') + '|' + (zone.cy ?? '');
    if (key === d.zoneKey) return;
    d.zoneKey = key;
    setUi(buildUi(d));
  }, [buildUi]);

  const onPointerMove = useCallback((e) => {
    const d = dragRef.current; if (!d) return;
    d.px = e.clientX; d.py = e.clientY;
    if (chipRef.current) chipRef.current.style.transform = `translate(${e.clientX + 14}px, ${e.clientY + 12}px)`;
    // Re-measure EVERY move: during a drag the source section grows (RGL
    // reserves the placeholder row) which pushes every section below it down by
    // tens of px. Measuring only at drag-start left the hit-test comparing the
    // cursor against stale (too-high) rects → the cursor fell into the gap
    // between old rects instead of the section that had slid down → zone never
    // resolved to 'section' → no drop marker, drop cancelled. getBoundingClientRect
    // on a handful of sections is cheap; the ResizeObserver alone was async and
    // lagged fast pointer motion.
    measure();
    resolveZone();
  }, [measure, resolveZone]);

  const onRelayout = useCallback(() => { measure(); resolveZone(); }, [measure, resolveZone]);

  const cleanup = useCallback(() => {
    const d = dragRef.current;
    if (d?.ro) { try { d.ro.disconnect(); } catch { /* already gone */ } }
    document.removeEventListener('pointermove', onPointerMove, true);
    window.removeEventListener('scroll', onRelayout, true);
    window.removeEventListener('resize', onRelayout);
    dragRef.current = null;
    setUi(null);
  }, [onPointerMove, onRelayout]);

  const begin = useCallback((secId, widgetId, item, groupIds = null) => {
    const L = latest.current;
    if (!L.enabled || !secId || !widgetId) return;
    if (dragRef.current) cleanup();   // stray previous gesture
    const secObj = (L.sections ?? []).find(s => s?.id === secId);
    const layout = secObj?.body?.layout ?? [];
    const w = layout.find(x => x.id === widgetId);
    // T50 multi: a 2+ selection drags as a group. The dragged tile (widgetId) is
    // the anchor; groupBox is the selection's bounding box in grid units RELATIVE
    // to the anchor's top-left, so the drop marker + commit keep the layout.
    const isMulti = Array.isArray(groupIds) && groupIds.length >= 2 && groupIds.includes(widgetId);
    const ids = isMulti ? groupIds : [widgetId];
    let groupBox = null;
    if (isMulti) {
      const sel = layout.filter(x => ids.includes(x.id));
      if (sel.length) {
        const ax = w?.x ?? 0, ay = w?.y ?? 0;
        const minDX = Math.min(...sel.map(x => (x.x ?? 0) - ax));
        const minDY = Math.min(...sel.map(x => (x.y ?? 0) - ay));
        const maxR  = Math.max(...sel.map(x => (x.x ?? 0) - ax + Math.max(1, x.w ?? 1)));
        const maxB  = Math.max(...sel.map(x => (x.y ?? 0) - ay + Math.max(1, x.h ?? 1)));
        groupBox = { minDX, minDY, cols: maxR - minDX, rows: maxB - minDY };
      }
    }
    const label = isMulti ? `${ids.length} widgets` : (w?.config?.label || w?.config?.title || w?.type || 'Widget');
    dragRef.current = {
      srcSecId: secId, widgetId, ids, groupBox,
      w: Math.max(1, item?.w ?? w?.w ?? 4),
      h: Math.max(1, item?.h ?? w?.h ?? 4),
      label, zone: { kind: 'home' }, zoneKey: 'home||||',
      cancelled: false, px: -9999, py: -9999,
    };
    measure();
    document.addEventListener('pointermove', onPointerMove, true);
    window.addEventListener('scroll', onRelayout, true);   // capture: inner scrollers too
    window.addEventListener('resize', onRelayout);
    // Home reflow during the drag changes section heights — keep rects live.
    const ro = new ResizeObserver(onRelayout);
    Object.values(secEls.current ?? {}).forEach(el => { if (el) ro.observe(el); });
    dragRef.current.ro = ro;
    setUi(buildUi(dragRef.current));
  }, [buildUi, cleanup, measure, onPointerMove, onRelayout]);

  // Drop verdict for InterfaceCanvas's onDragStop:
  //   'home'   -> let the native intra-section move commit as today
  //   'commit' -> the widget already moved (source layout prop will change)
  //   'cancel' -> nothing committed; the source grid must re-sync from props
  const finish = useCallback((secId, widgetId) => {
    const d = dragRef.current;
    if (!d || d.widgetId !== widgetId || d.srcSecId !== secId) { cleanup(); return 'home'; }
    const z = d.zone;
    const cancelled = d.cancelled;
    const ids = d.ids ?? [widgetId];
    const isMulti = ids.length >= 2;
    const L = latest.current;
    cleanup();
    if (cancelled) return 'cancel';
    if (z.kind === 'home') return 'home';
    if (z.kind === 'section' && typeof z.cx === 'number') {
      if (isMulti && L.onMoveWidgetsToSection) {
        L.onMoveWidgetsToSection(secId, ids, z.secId, { x: z.cx, y: z.cy }, widgetId);
        return 'commit';
      }
      if (!isMulti && L.onMoveWidgetToSection) {
        L.onMoveWidgetToSection(secId, widgetId, z.secId, { x: z.cx, y: z.cy });
        return 'commit';
      }
    }
    if (z.kind === 'gap') {
      if (isMulti && L.onCreateSectionFromWidgets) {
        L.onCreateSectionFromWidgets(secId, ids, z.gapIndex);
        return 'commit';
      }
      if (!isMulti && L.onCreateSectionFromWidget) {
        L.onCreateSectionFromWidget(secId, widgetId, z.gapIndex);
        return 'commit';
      }
    }
    return 'cancel';   // dead / outside / missing handler
  }, [cleanup]);

  // Escape cancels the gesture (S5): flag it, then end the RGL drag NOW with a
  // synthetic mouseup (react-draggable listens on the document) so onDragStop
  // fires -> finish() sees `cancelled` -> the source grid reverts.
  const onEscape = useCallback(() => {
    const d = dragRef.current; if (!d) return;
    d.cancelled = true;
    // End the gesture over two channels so it dies regardless of how RGL is
    // driven: mouseup on document ends a LIVE react-draggable (mouse) drag ->
    // onDragStop -> finish('cancel') -> source reverts via the nonce; pointerup
    // on window drives InterfaceCanvas's leak watchdog, which finalizes AND
    // clears this overlay even when RGL's stop never fires (dragged tile
    // re-render/unmount mid-gesture, pointer released off-window, touch drag).
    const pos = { bubbles: true, cancelable: true, clientX: d.px, clientY: d.py, view: window };
    document.dispatchEvent(new MouseEvent('mouseup', pos));
    try { window.dispatchEvent(new PointerEvent('pointerup', pos)); } catch { /* no PointerEvent ctor */ }
    // Last-resort overlay safety, deferred two frames so the watchdog wins
    // first: if nothing tore the gesture down, clear it here so it never hangs.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (dragRef.current) cleanup();
    }));
  }, [cleanup]);
  useEscapeKey(onEscape, !!ui);

  const forSection = useCallback((secId) => ({
    onStart: (widgetId, item, groupIds) => begin(secId, widgetId, item, groupIds),
    onStop: (widgetId) => finish(secId, widgetId),
  }), [begin, finish]);

  const overlay = ui ? portal(
    <>
      <style>{`
        .edablo-cross-away .react-grid-item.react-draggable-dragging{opacity:0!important;}
        .edablo-cross-away .react-grid-item.react-grid-placeholder{opacity:0!important;}
      `}</style>
      {ui.away && (
        <div ref={chipRef} style={{ position: 'fixed', left: 0, top: 0, zIndex: Z.drag, pointerEvents: 'none', willChange: 'transform', transform: `translate(${ui.x + 14}px, ${ui.y + 12}px)` }}>
          <div className="text-xs text-fg-2" style={{ display: 'flex', alignItems: 'center', gap: 6, padding: '4px 10px', borderRadius: 999, background: 'var(--popover)', border: '1px solid var(--line)', boxShadow: 'var(--shadow-menu)', whiteSpace: 'nowrap' }}>
            <Move size={12} className="text-accent shrink-0" />
            <span style={{ maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis' }}>{ui.label}</span>
          </div>
        </div>
      )}
      {ui.marker && (
        <div style={{ position: 'fixed', left: ui.marker.left, top: ui.marker.top, width: ui.marker.width, height: ui.marker.height, zIndex: Z.dropTarget, pointerEvents: 'none', borderRadius: 'calc(0.75rem * var(--radius-factor, 1))', border: '2px dashed var(--accent)', background: 'rgb(var(--accent-tint-rgb) / 0.08)' }} />
      )}
      {ui.band && (
        <div className="text-accent" style={{ position: 'fixed', left: ui.band.left, top: ui.band.top, width: ui.band.width, height: ui.band.height, zIndex: Z.dropTarget, pointerEvents: 'none', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: '2px dashed var(--accent)', background: 'rgb(var(--accent-tint-rgb) / 0.08)', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6 }}>
          <Plus size={14} />
          <span className="text-xs" style={{ fontWeight: 500 }}>New section</span>
        </div>
      )}
    </>,
    document.body
  ) : null;

  return {
    enabled: !!enabled,
    active: !!ui,
    awaySecId: ui?.away ? ui.srcSecId : null,
    forSection,
    overlay,
  };
}
