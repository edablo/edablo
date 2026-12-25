// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordLayoutModal.jsx
// E1 -- right-side modal CHROME for a designed record layout: title/close bar,
// prev/next record nav, left-edge resize handle, backdrop, depth cascade
// (8px/level), Escape. The actual record render lives in the shared
// RecordDetailBody (pinned header canvas + section nav + scrolling layout, dev
// live-designer), reused identically by the master-detail right pane.
//
// Positioned BELOW the global topbar (top: 52px) so the dev/live / view-as
// controls stay visible and the backdrop never greys them.

import { useState, useEffect, useRef } from 'react';
import { X, ChevronUp, ChevronDown, FoldHorizontal, ChevronRight, ArrowLeft } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { useTranslation } from 'react-i18next';
import useOverlayWidth, { cardWidthKey } from '../hooks/useOverlayWidth';
import RecordDetailBody from './RecordDetailBody';
import CopyLinkButton from './CopyLinkButton';
import PdfButton from './PdfButton';
import RecordLastChange from './RecordLastChange';
import RecordToolbarSettingsPopover from './OverlayToolbarSettings';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface, canSeeByPerms } from '../utils/roles';
import { saveRecordLayoutDesign } from '../api/builder';
import { pdfFromToolbar } from '../utils/pdfConfig';

// T1201 S1: a deep path must stay ONE line -- past a handful of levels the middle
// is the least useful part (you came from the root and you are at the leaf), so it
// collapses to an ellipsis while the full path stays in the band's tooltip. The
// ellipsis is inert on purpose: it is a truncation mark, and making it clickable
// would invent a destination the user never chose.
const CRUMB_HEAD = 1;    // always keep the root
const CRUMB_TAIL = 3;    // ...and the last few, current one included

function renderCrumbs(crumbs) {
  const parts = crumbs.length <= CRUMB_HEAD + CRUMB_TAIL + 1
    ? crumbs.map((c, i) => ({ c, i }))
    : [
        ...crumbs.slice(0, CRUMB_HEAD).map((c, i) => ({ c, i })),
        { gap: true },
        ...crumbs.slice(-CRUMB_TAIL).map((c, k) => ({ c, i: crumbs.length - CRUMB_TAIL + k })),
      ];
  return parts.map((p, n) => (
    <span key={p.gap ? 'gap' : p.i} className="flex items-center gap-0.5 shrink-0">
      {n > 0 && <ChevronRight size={12} className="text-fg-faint shrink-0" />}
      {p.gap ? (
        <span className="text-2xs text-fg-faint px-0.5 select-none">...</span>
      ) : p.i === crumbs.length - 1 ? (
        // The record you are looking at: named, never a link to itself.
        <span className="text-2xs text-fg-2 truncate max-w-[14rem]">{p.c.label}</span>
      ) : (
        <button onClick={p.c.onClick}
          className="text-2xs text-fg-faint hover:text-accent truncate max-w-[10rem]"
          title={`Back to ${p.c.label}`}>{p.c.label}</button>
      )}
    </span>
  ));
}

export default function RecordLayoutModal({
  tableId, rowId, pageId = null, widgetId = null,
  layout, depth = 0, isTop = true, onClose,
  rowContext = null, onNavigate = null,
  initialSectionId = null,   // T248: "open at section" deep-link -> RecordDetailBody
  // T1201 S1: the descent, drawn. [{ label, onClick }] from the stack host, this
  // record LAST. Depth navigation -- a different axis from rowContext's prev/next,
  // which walks SIBLINGS in one list; the two must never read as one bar.
  crumbs = null,
  // T1201 S2: X leaves the whole tower; Escape still steps back ONE level. Two
  // gestures on purpose -- "close the window" and "go back" are different
  // intentions, and collapsing them would take the keyboard retreat away.
  onCloseAll = null,
  onLoaded = null,           // T1201 S1: reports {record, schemaMap, rowId} up so the host can label the crumb
}) {
  useEscapeKey(onClose, isTop);

  const panelRef = useRef(null);

  // Click-away to close (only the top modal). A mousedown OUTSIDE the panel
  // schedules a close on the next tick; if an `edablo:open-record` fires in the
  // meantime (e.g. the click landed on a table row that switches the record),
  // the close is cancelled so the modal stays open showing the new record.
  // Clicks that don't open a record (sidebar, empty space, non-row fields)
  // therefore close the modal -- matching Airtable's expand-record behaviour.
  useEffect(() => {
    if (!isTop) return;
    const onDown = (e) => {
      if (panelRef.current && panelRef.current.contains(e.target)) return;
      // A config-panel field (SearchableSelect / IconPicker / FilterControl)
      // renders its dropdown via SmartPortal into document.body (marked
      // data-portal) -- i.e. OUTSIDE panelRef. Picking an option there must not
      // be read as a click-away, else choosing a value (Photo / Row 1 / Rows 2-3
      // in the linked-widget config) would close the whole record modal + its
      // config panel. Mirror SmartPortal's own data-portal guard.
      if (e.target.closest?.('[data-portal]')) return;
      // T309: the widget/section setup panel is a body-level portal
      // (SetupWindow) -- clicks inside it must not read as a click-away.
      if (e.target.closest?.('[data-setup-panel]')) return;
      // The global topbar sits ABOVE this modal (top: 52px keeps it visible) and
      // its controls (undo/redo, search, theme toggle, mode pill, Publish) are
      // app chrome, NOT a navigate-away. The modal is deliberately positioned
      // below the topbar so those stay usable -- exclude it (data-app-topbar) so
      // clicking a topbar control actually works instead of closing the record.
      if (e.target.closest?.('[data-app-topbar]')) return;
      const cancel = () => { clearTimeout(t); };
      window.addEventListener('edablo:open-record', cancel, { once: true });
      const t = setTimeout(() => {
        window.removeEventListener('edablo:open-record', cancel);
        onClose?.();
      }, 0);
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [isTop, onClose]);

  // --- Detail width (shared overlay-width machine, T113 S0) ------------------
  // The chosen width persists on the record LAYOUT (layout.detailWidthPx) so it
  // is the shared default everyone sees, instead of an ephemeral per-session
  // value that reset to 75vw on every reopen. layout.detailWidthResizable
  // (default OFF — opt-in per layout) gates whether NON-designers may drag the
  // edge; the designer can always resize (and their drag/reset writes the shared
  // default back).
  const { user } = useAuth(), { t } = useTranslation('table');
  const { previewMode } = usePreview() ?? {};
  const editMode = canEditInterface(user, previewMode);   // designer, View-As ignored
  const layoutId = layout?.layoutId ?? null;

  // Is there anything UNDER this record? The crumb list is the stack the host
  // already computed, this record last -- so >1 means a level to fall back to,
  // the same condition that draws the path band. `backLabel` is the level
  // directly below; the host never leaves a crumb unlabelled (it falls back to
  // `#<rowId>`), so there is no nameless case to spell out here.
  const hasStack  = Array.isArray(crumbs) && crumbs.length > 1;
  const backLabel = hasStack ? crumbs[crumbs.length - 2].label : null;
  const {
    widthPx, canResize, usersCanResize,
    startResize, restoreDefault, toggleUsersResize,
  } = useOverlayWidth({
    savedPx: layout?.detailWidthPx,
    savedResizable: layout?.detailWidthResizable === true,
    editMode,
    min: 640,
    maxFn: () => Math.round(window.innerWidth * 0.95),
    resetKey: layoutId, userKey: cardWidthKey(user?.email || user?.baserow_user_id, tableId, layoutId),   // T2588
    // Partial merge onto the layout draft — saveRecordLayoutDesign keeps grid /
    // widgets / sections intact; the PUT is server-gated on can_design. Cache-bust
    // so a reopen reflects the new default.
    onPersist: (patch) => {
      if (!editMode || !tableId || !layoutId) return;
      const cfg = {};
      if ('widthPx' in patch) cfg.detailWidthPx = patch.widthPx;
      if ('resizable' in patch) cfg.detailWidthResizable = patch.resizable;
      saveRecordLayoutDesign(tableId, layoutId, cfg)
        .then(() => window.dispatchEvent(new CustomEvent('edablo:record-layouts-changed', { detail: { tableId } })))
        .catch(() => {});
    },
  });

  // --- Toolbar icon visibility (designer, right-click the toolbar) ----------
  // Which utility icons show on the record-detail toolbar. Persisted on the
  // record LAYOUT (layout.toolbarConfig) via the SAME saveRecordLayoutDesign
  // partial-merge as detailWidthPx. Default OFF (opt-in): absent => hidden; a
  // flag shows only when explicitly set true. The restore-width icon is NOT
  // stored here: it tracks usersCanResize (detailWidthResizable) so restore and
  // drag toggle together.
  const [tbSettings, setTbSettings] = useState(null);      // { anchor } | null
  const [viewId, setViewId] = useState(null);              // T684: the tab on screen, for the PDF button
  const _tbCfg = layout?.toolbarConfig ?? {};
  // T751: server-rendered PDF of the WHOLE record, the third print root next to
  // the page (InterfacePage) and the section (SectionHeader). T755 S2: ONE
  // resolved object instead of a state per setting -- the shared settings block
  // sends patches, so a new option needs no new state here.
  // T782: this is now the ONLY export/print icon on the toolbar. The separate
  // `showPrint` flag is retired; pdfFromToolbar promotes a legacy showPrint=true
  // so a layout that only ever had Print keeps an icon.
  const [pdf, setPdf] = useState(() => pdfFromToolbar(_tbCfg));

  // Re-seed when the layout identity changes (record/table switch) — mirrors
  // useOverlayWidth's resetKey pattern so a different layout brings its own config.
  useEffect(() => {
    const c = layout?.toolbarConfig ?? {};
    setPdf(pdfFromToolbar(c));
  }, [layoutId]); // eslint-disable-line react-hooks/exhaustive-deps

  // Optimistic local update + designer-only persist of the whole toolbarConfig
  // (only one flag changes at a time; spread current state, override the changed
  // key). Cache-bust so a reopen reflects the new default.
  // Optimistic local update + designer-only persist of the WHOLE toolbarConfig.
  // Every key it holds must be rebuilt here: one left out is silently wiped the
  // next time any other is touched. Values come from the current render's state,
  // never from inside a setState updater (see Key learnings).
  const persistToolbar = (patch) => {
    // T782: `showPrint` is deliberately NOT rebuilt here -- dropping it is the
    // migration. By the time this runs, `pdf` already carries the promoted
    // enabled=true (pdfFromToolbar resolved it when the state was seeded), so the
    // designer's old intent survives in the canonical key and the dead flag goes.
    const next = { pdf, ...patch };   // T1940: showLink retired -- the link is always on
    if (!editMode || !tableId || !layoutId) return;
    saveRecordLayoutDesign(tableId, layoutId, { toolbarConfig: next })
      .then(() => window.dispatchEvent(new CustomEvent('edablo:record-layouts-changed', { detail: { tableId } })))
      .catch(() => {});
  };
  // T755 S2: the settings block sends a PATCH of canonical keys; the resolved
  // object is what gets stored, so the config becomes canonical on first touch.
  const onPdfChange = (patch) => {
    const nextPdf = { ...pdf, ...patch };
    setPdf(nextPdf);
    persistToolbar({ pdf: nextPdf });
  };

  const z = 60 + depth * 2;
  // Width floor is viewport-clamped (T107/T39): a fixed 640px minimum pushed
  // ~250px of the drawer off-screen left on phones (right-anchored sheet, no
  // h-scroll). min(640px,100vw) keeps desktop/tablet >=640 byte-identical and
  // makes the drawer a full-width sheet below 640px; maxWidth guards a widthPx
  // persisted on a wider screen from overflowing a narrower one.
  // T1201 S4: the cascade is a SIGNAL ("you are inside a descent"), and a signal
  // stops paying once it has been read. Uncapped it was a tax: 8px per level off
  // BOTH sides, so eight levels down ate 64px a side and the deepest record --
  // the one actually being read -- got the least room. Three steps is where the
  // stagger is already unmistakable; past that the depth is carried by the
  // breadcrumb (S1), not by the width. Capped, not removed: dropping the offset
  // entirely would make a child sit exactly on its parent and lose the "parent
  // peeking out behind child" cue the maintainer kept the nesting FOR.
  const CASCADE_MAX_STEPS = 3;
  const cascadePx = Math.min(depth, CASCADE_MAX_STEPS) * 8;
  const drawerStyle = widthPx != null
    ? { width: widthPx, minWidth: 'min(640px, 100vw)', maxWidth: '100vw' }
    : { width: `calc(75vw - ${cascadePx}px)`, minWidth: 'min(640px, 100vw)', maxWidth: '100vw' };

  return (
    <div className="fixed left-0 right-0 bottom-0 top-[var(--topbar-h)] flex justify-end" style={{ zIndex: z, pointerEvents: 'none' }}>
      <div ref={panelRef} className="relative bg-popover shadow-modal flex flex-col overflow-hidden h-full" style={{ ...drawerStyle, pointerEvents: 'auto' }}>
        {canResize && (
          <div onPointerDown={startResize}
            title={editMode ? "Drag to set the default width for everyone" : t('recordCard.resizeOwn')}
            className="edablo-drag-surface absolute left-0 top-0 h-full w-1.5 cursor-col-resize hover:bg-accent-tint/40 z-50 hidden md:block" />
        )}
        <div
          data-toolbar className="flex items-center gap-0.5 px-3 border-b border-line shrink-0 edablo-no-print min-h-[28px]"
          onContextMenu={editMode ? (e) => {
            // Right-click anywhere on the toolbar opens the icon-visibility popover
            // (designer only). Virtual anchor at the cursor — same pattern as
            // WidgetWrapper's context menu. preventDefault suppresses the browser menu.
            e.preventDefault(); e.stopPropagation();
            const r = { x: e.clientX, y: e.clientY, top: e.clientY, left: e.clientX, bottom: e.clientY, right: e.clientX, width: 0, height: 0 };
            setTbSettings({ anchor: { getBoundingClientRect: () => r } });
          } : undefined}
        >
          {rowContext?.rowIds?.length > 0 && (<>
            <button onClick={() => onNavigate?.(-1)}
              disabled={rowContext.rowIndex <= 0}
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted disabled:opacity-30 disabled:cursor-not-allowed"
              title="Previous record"><ChevronUp size={14} /></button>
            <span className="text-2xs text-fg-faint tabular-nums select-none">
              {rowContext.rowIndex + 1}/{rowContext.rowIds.length}
            </span>
            <button onClick={() => onNavigate?.(1)}
              disabled={rowContext.rowIndex >= rowContext.rowIds.length - 1}
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted disabled:opacity-30 disabled:cursor-not-allowed"
              title="Next record"><ChevronDown size={14} /></button>
          </>)}
          {/* T263: everything except the record switcher sits on the RIGHT, next
              to the close button — the left side stays a single, stable cluster
              (prev / counter / next) so the eye always finds navigation in the
              same spot, and the utility icons read as one group with X rather
              than drifting after a counter whose width changes with the row
              count. Spacer FIRST, then the utilities. */}
          <RecordLastChange tableId={tableId} rowId={rowId} pageId={pageId} className="ml-2" /><div className="flex-1" />
          {/* Restore default width — shown only while resizing is enabled for
              users (the "Users can resize width" toggle in the right-click
              settings popover). Restore alone makes no sense once resizing is
              off, so it tracks that single flag; the lock icon was removed in
              favour of the popover toggle. Forgets the person's own
              width (T2588) and snaps back to the designer's saved default; wiping the default to auto (75%) lives in
              the global Topbar button (see useOverlayWidth). */}
          {usersCanResize && (
            <button onClick={restoreDefault}
              title="Restore default width"
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted">
              <FoldHorizontal size={14} />
            </button>
          )}
          {/* Copy deep-link to this record (T113 S2). T1940 (the maintainer 2026-10-20): ALWAYS
              shown, at every depth -- the URL carries the whole record stack
              (/r/<table>/<row> repeated), so a nested card's link reopens the
              same chain. It was opt-in per layout since 2026-07-05, which left
              nested cards (project -> BOM -> part) with no link at all. */}
          <CopyLinkButton size={14} title="Copy link to this record"
            className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted" />
          {/* Export this record as a server-rendered PDF (T751). T782: this is the
              ONLY export/print icon -- it opens the rendered document in a preview
              where Print and Save both live, so the browser-print path (and its
              separate CSS renderer) is gone. sectionId stays null (the per-section
              export is a SECTION setting, T741) and the record header always leads
              the printout -- same shape a page print and a master-detail cell
              produce (T315/T297). */}
          {/* T824: role-gated like the page and section buttons -- the resolved
              pdf object carries {visibleTo, ownerOnly}, read by the same
              canSeeByPerms predicate as every widget gate. Owner always sees. */}
          {pdf.enabled && canSeeByPerms(pdf, user) && (
            <PdfButton size={14} title="Print or save this record as PDF"
              record={{ tableId, rowId, layoutId, viewId }}
              sectionId={null} includeHeader
              orientation={pdf.orientation}
              colors={pdf.colors}
              docTitle={pdf.filename || null}
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted" />
          )}
          {/* T1264: "back one level" gets a BUTTON of its own, next to X. It is
              the SAME action Escape and the path band already perform (onClose
              pops this record and reveals the one under it) -- what was missing
              was an affordance you can see without reading a path, which is how
              most people expect to leave a record they drilled into. Shown only
              when there IS something underneath: at the root, back and X would
              produce the identical result, and two icons for one outcome reads
              as a choice that isn't there. Titled with the destination, in the
              same words the crumb buttons use, so the two paths back cannot
              describe themselves differently. */}
          {hasStack && (
            <button onClick={onClose}
              aria-label={`Back to ${backLabel}`}
              title={`Back to ${backLabel} (Esc)`}
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted">
              <ArrowLeft size={14} />
            </button>
          )}
          <button onClick={onCloseAll || onClose}
            aria-label={hasStack ? "Close all open records" : "Close"}
            title={hasStack ? "Close all open records" : "Close"}
            className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted">
            <X size={14} />
          </button>
        </div>
        {/* T1201 S1: the stack, drawn as a path. Its OWN band under the toolbar,
            never merged into it -- the toolbar's counter walks SIBLINGS (4/33 in
            one list) and this walks DEPTH; one bar carrying both axes reads as a
            single confused control (the ticket says so in as many words). A band
            also survives a long path, which a toolbar competing with icons would
            not. Hidden at the root: a one-item path states nothing. */}
        {Array.isArray(crumbs) && crumbs.length > 1 && (
          <div className="flex items-center gap-0.5 px-3 py-1 border-b border-line shrink-0 overflow-x-auto edablo-no-print"
               title={crumbs.map(c => c.label).join(' > ')}>
            {renderCrumbs(crumbs)}
          </div>
        )}
        <div className="flex-1 min-h-0">
          <RecordDetailBody
            tableId={tableId}
            rowId={rowId}
            pageId={pageId}
            widgetId={widgetId}
            layout={layout}
            depth={depth}
            initialSectionId={initialSectionId}
            onLoaded={onLoaded} onViewChange={setViewId}
          />
        </div>
        {tbSettings && (
          <RecordToolbarSettingsPopover
            anchor={tbSettings.anchor}
            onClose={() => setTbSettings(null)}
            usersCanResize={usersCanResize}
            onUsersResizeChange={() => toggleUsersResize()}
            pdf={pdf}
            onPdfChange={onPdfChange}
            pdfTableId={tableId}
            pdfRowId={rowId}
          />
        )}
      </div>
    </div>
  );
}
