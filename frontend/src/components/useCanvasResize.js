// SPDX-License-Identifier: AGPL-3.0-or-later
// components/useCanvasResize.js -- T2153: the resize policy of InterfaceCanvas, carved
// out of it (the file sat at 900/900 lines): which edges each widget may be dragged
// from (the `layout` memo's resizeHandles), the ring while a handle is held, and what
// a finished resize persists (heightCap on the shown view, Fixed on an Auto field,
// grid w/h). Moved verbatim; the canvas still owns heightOverrides, selection and
// mergeAndSave and passes them in.
import { useEffect, useMemo, useState } from 'react';
import { COLS, ROW_HEIGHT, MARGIN } from '../constants.js';
import { fieldHeightModePatch } from '../utils/textSizes';
import { activeViewIndex } from '../hooks/useWidgetViews';
import { seedHeight } from './heightFloor';
import { minSizeOf } from '../widgets/minSize';   // T2181: a floor per widget type

export default function useCanvasResize({
  roleVisibleWidgets, heightOverrides, selectedId, editViewId, revertNonce, fullBleed,
  editMode, onSelect, onUpdateWidgetConfig, onUpdateWidgetViewTypeConfig, mergeAndSave,
}) {
  // Ring shown WHILE actively dragging a resize handle -- independent of
  // selectedId/configuring (opening the WCP on grab was tried and reverted:
  // it fired on a bare mousedown before any real drag). Purely local/visual,
  // cleared on release; carries no side effects (no panel, no store write).
  const [resizingId, setResizingId] = useState(null);
  // T2613: a view switched by hand changes what the widget is (handles, double click,
  // the view a column drag writes to), and the switch happens below this canvas.
  const [viewSwitches, setViewSwitches] = useState(0);
  useEffect(() => {
    const bump = () => setViewSwitches(n => n + 1);
    window.addEventListener('edablo:set-widget-view', bump);
    return () => window.removeEventListener('edablo:set-widget-view', bump);
  }, []);
  const layout = useMemo(() =>
    roleVisibleWidgets.map(w => {
      const isSH    = w.type === 'section_header';
      const isTable = w.type === 'table' || w.type === 'data';
      // E7 S3: a FULL-BLEED master_detail is a static item -- always full width,
      // not draggable/resizable (the widget fills the page; click still opens
      // the WCP via dblclick / context menu).
      // T961: embedded in a section it is a normal citizen -- still full width
      // (a narrower split has no useful layout), but movable, and resizable on
      // the SOUTH edge whenever its list view is in Fixed height. Auto sizes
      // itself, so no handle there -- the same rule the data widgets follow.
      const isMD    = w.type === 'master_detail';
      const mdEmbedded = isMD && !fullBleed;
      // Mirror the widget's own resolution (MasterDetail reads
      // envelope.views[0].typeConfig; HeightModeControl defaults to Auto).
      const mdTc = isMD ? (w.config?.envelope?.views?.[0]?.typeConfig ?? {}) : {};
      const mdAuto = mdTc.autoHeight ?? (mdTc.widgetSize === 'XL' || mdTc.maxHeight === 'XL' || true);
      // T80: a data widget resizes on the SOUTH edge only (a vertical drag sets the
      // shown view's heightCap; horizontal is locked) and ONLY in Fixed-height
      // mode. Auto-height views fit their content, so vertical resize is locked
      // there too -> no handles. The shown view comes from the renderer's resolver (T2613).
      let tableHandles = ['s'];
      if (isTable) {
        const hasEnv = Array.isArray(w.views) && w.views.length > 0;
        const shownIdx = activeViewIndex(w, w.id, editMode, selectedId === w.id ? editViewId : null);
        const tc = hasEnv ? (w.views[shownIdx]?.typeConfig ?? {}) : (w.config ?? {});
        const vType = hasEnv ? (w.views[shownIdx]?.type) : 'table';
        // T80 S5: list/gallery default to Auto (fit content) when unset, matching
        // their renderer's defaultAuto; miniatures/table/kanban default to Fixed.
        // T959: record_detail also defaults to Auto (RecordDetailView defaultAuto).
        const autoH = tc.autoHeight ?? (tc.widgetSize === 'XL' || tc.maxHeight === 'XL' || vType === 'list' || vType === 'gallery' || vType === 'record_detail' || vType === 'scheduler');
        // T80 S5: all list-like views (table/kanban/list/gallery/miniatures) now
        // report their content height + honor heightCap -> south handle in Fixed,
        // none in Auto. calendar/timeline/master_detail size themselves -> no
        // handle, so there is no dead grab.
        // T959: record_detail joins -- it reports via the same useHeightCap, so a
        // Fixed record detail is dragged shorter/taller exactly like a list.
        if (['table', 'kanban', 'list', 'gallery', 'miniatures', 'record_detail', 'scheduler'].includes(vType)) tableHandles = autoH ? [] : ['s'];
        else tableHandles = vType === 'route' ? ['s', 'e', 'w'] : [];   // T2025: the map is flex-1 in the tile -> grid h IS its height (onResizeStop persists it)
        // Gallery is a card grid, not column-driven like Table/List (whose
        // width is governed by column widths + horizontal scroll, so a locked
        // width made sense) -- its width genuinely changes the layout (fewer/
        // more cards per row), so it ALSO gets east/west resize, Auto or Fixed
        // height alike. onResizeStop's generic `old.w !== cur.w -> mergeAndSave`
        // branch already persists it (no diagonal handle added, so a pure e/w
        // drag never touches h -> no overlap with the heightCap branch).
        if (vType === 'gallery') tableHandles = [...tableHandles, 'e', 'w'];
      }
      const min = minSizeOf(w.type);   // T2181
      return {
        i: w.id, x: (isSH || isMD) ? 0 : w.x, y: w.y,
        w: (isSH || isMD) ? COLS : w.w, h: heightOverrides[w.id] ?? seedHeight(w.id, w.h),   // T1588
        minW: (isSH || isMD) ? COLS : min.w, maxW: COLS, minH: (isSH || isMD) ? 1 : min.h,
        _rn: revertNonce,   // T50: value-based revert nonce (see state above)
        ...(isMD && !mdEmbedded ? { static: true } : {}),
        // full-bleed master_detail = none (static, fills the page); embedded
        // master_detail = south in Fixed / none in Auto; section_header =
        // south; data = Fixed-only south (see tableHandles above); other
        // (stat/text/image/chart) = free.
        resizeHandles: isMD ? (mdEmbedded && !mdAuto ? ['s'] : []) : isSH ? ['s'] : isTable ? tableHandles : ['s', 'e', 'w', 'se', 'sw'],
      };
    }),
    // viewSwitches: activeViewIndex reads the choice from storage, so the memo needs telling
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [roleVisibleWidgets, heightOverrides, selectedId, editViewId, revertNonce, fullBleed, editMode, viewSwitches]
  );

  const onResizeStart = (rgl, old, cur) => {
    // Select on grab so the widget shows its selection ring for the whole
    // resize (a fixed, left-docked overlay that does NOT reflow the
    // canvas, so RGL's in-drag geometry is unaffected). onSelect is
    // UNWIRED on the standard page canvas though (InterfacePage never
    // passes onSelectWidget to SectionedCanvas), so this is a no-op
    // there today, same as every other widget type -- the ring comes
    // from opening the WCP (double-click; see the Gallery exception
    // below), NOT from grabbing a resize handle. Opening the WCP on
    // grab was tried and reverted: it popped the panel on a bare
    // mousedown, before any actual drag, which read as a bug.
    onSelect?.(cur.i);
    setResizingId(cur.i);
  };
  const onResizeStop = (rgl, old, cur) => {
    setResizingId(null);
    if (old.w === cur.w && old.h === cur.h) return;
    const w = roleVisibleWidgets.find(x => x.id === cur.i);
    const isTblW = !!w && (w.type === 'table' || w.type === 'data'), isRouteV = isTblW && !!w.views?.length && w.views[activeViewIndex(w, cur.i, editMode, selectedId === cur.i ? editViewId : null)]?.type === 'route', isDataW = isTblW && !isRouteV;   // T2025: map view -> grid h
    // A standalone `linked` record widget carries its OWN v2 envelope at
    // config.envelope and renders through ViewRouter exactly like a data
    // widget, so a vertical drag must persist heightCap the SAME way --
    // onto its ACTIVE envelope view's typeConfig (envelope.views matching
    // viewAccess.defaultViewId). Without this the drag was a no-op: the
    // inner view fell back to its default cap and grew past its content.
    // Persisted via onUpdateWidgetConfig (full config); the record designer
    // wires that to patchConfig.
    const isLinkedW = !!w && w.type === 'linked';
    // T80 S5: every data-widget list view (table/kanban/list/gallery/
    // miniatures) now reports its height via onHeightChange, so
    // heightOverrides owns the rendered h and a persisted layout h would
    // get stomped. A vertical drag therefore stores a per-view height CAP
    // (px) + autoHeight:false; the widget renders min(content, cap) ->
    // shrinks below the drag when shorter, scrolls when taller.
    if (isDataW && old.h !== cur.h) {
      const hasEnv = Array.isArray(w.views) && w.views.length > 0;
      // T780: the height cap belongs to the view the user is looking
      // at -- same resolver as the render path (see activeViewIndex).
      const idx = hasEnv
        ? activeViewIndex(w, cur.i, editMode, selectedId === cur.i ? editViewId : null)
        : 0;
      // T80: floor 48px (not 120) so a Fixed list/gallery/miniatures (incl.
      // card display) can be dragged SHORTER than its content -> it caps +
      // scrolls. The old 120 floor was >= a typical compact card, so the cap
      // never clipped and the widget grew back to the full card on reload.
      const px = Math.max(48, Math.round(cur.h * (ROW_HEIGHT + MARGIN[1])));
      if (hasEnv && onUpdateWidgetViewTypeConfig) {
        onUpdateWidgetViewTypeConfig(cur.i, idx, { heightCap: px, autoHeight: false });
      } else if (onUpdateWidgetConfig) {
        onUpdateWidgetConfig(cur.i, { ...(w.config ?? {}), heightCap: px, autoHeight: false });
      }
    } else if (isLinkedW && old.h !== cur.h && onUpdateWidgetConfig) {
      const env = w.config?.envelope;
      if (env && Array.isArray(env.views) && env.views.length) {
        // T80: floor 48px (not 120) -- see the data-widget branch above. A
        // linked card view (e.g. a single contact card) is usually <120px,
        // so the 120 floor meant the cap never clipped and it grew back to
        // the full card after refresh. 48 lets the user genuinely shrink it.
        const px = Math.max(48, Math.round(cur.h * (ROW_HEIGHT + MARGIN[1])));
        const defId = env.viewAccess?.defaultViewId;
        let ai = env.views.findIndex(v => v.viewId === defId);
        if (ai < 0) ai = 0;
        const views = env.views.map((v, i) => i === ai
          ? { ...v, typeConfig: { ...(v.typeConfig || {}), heightCap: px, autoHeight: false } }
          : v);
        onUpdateWidgetConfig(cur.i, { ...(w.config || {}), envelope: { ...env, views } });
      }
    } else if (!!w && w.type === 'master_detail' && old.h !== cur.h && onUpdateWidgetConfig) {
      // T961: persist a height drag on an EMBEDDED master detail.
      // The south handle only exists in Fixed (see the layout memo),
      // so this is normally a no-op re-write of autoHeight:false --
      // kept explicit so a drag can never leave the widget in Auto
      // (the Auto override would stomp the dragged h on the next
      // report, the T267 trap class). mergeAndSave(rgl, cur.i)
      // forces THIS widget's pos.h past the keepH guard; no
      // heightCap -- the MD cell IS the height, there is nothing to
      // shrink to.
      const env = w.config?.envelope;
      if (env && Array.isArray(env.views) && env.views.length) {
        const views = env.views.map((v, i) => i === 0
          ? { ...v, typeConfig: { ...(v.typeConfig || {}), autoHeight: false } }
          : v);
        onUpdateWidgetConfig(cur.i, { ...(w.config || {}), envelope: { ...env, views } });
      }
      mergeAndSave(rgl, cur.i);
      return;
    } else if (!!w && (w.type === 'field' || w.type === 'text') && old.h !== cur.h   // T1330: a record Text in Auto behaves like a field
               && heightOverrides[cur.i] != null && onUpdateWidgetConfig) {
      // T267: a height drag on an AUTO field flips it to Fixed AND persists
      // the dragged h. Before this, the keepH guard silently discarded the
      // drag (the override shadowed it) and the tile snapped back -- the
      // only route to a custom height was Setup -> Height -> Fixed first.
      // Now: write the unified heightMode (clearing the legacy per-type
      // keys), and force mergeAndSave to take pos.h for THIS widget.
      // FieldWidget's !reportContentH effect then nulls the override, so
      // the cell renders the freshly saved grid h. Setup -> Height -> Auto
      // is the way back. Gated on type === 'field' + an active override +
      // a wired onUpdateWidgetConfig, so the data/linked heightCap paths
      // above and the plain page canvas stay byte-identical; a field
      // already in Fixed has no override and falls through to the generic
      // mergeAndSave below exactly as before.
      onUpdateWidgetConfig(cur.i, { ...(w.config ?? {}), ...fieldHeightModePatch('fixed') });
      mergeAndSave(rgl, cur.i);
      return;
    }
    // Width changes: static widgets (free e/w/se/sw) AND Gallery data
    // widgets (e/w only, T80 exception above) both land here via RGL's
    // reported w -- persist their layout. A pure-south drag of a
    // data/linked widget is height-only (cap stored above) -> do NOT
    // also write the grid h (heightOverride owns the rendered height).
    if (old.w !== cur.w) mergeAndSave(rgl);
    else if (!isDataW && !isLinkedW) mergeAndSave(rgl, isRouteV ? cur.i : null);
  };

  return { layout, resizingId, onResizeStart, onResizeStop };
}
