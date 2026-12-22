// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetWrapper.jsx
// editMode: small drag-handle (top-left, hover-reveal) + right-click context menu
// Table-family widgets (table/data/master_detail): right-click anywhere EXCEPT the
// row surface, which owns its own RowContextMenu (T845)
// Other widgets: right-click anywhere
import { useState } from 'react';
import { ACCENT } from '../constants';
import useEscapeKey from '../hooks/useEscapeKey';
import SmartPortal from './SmartPortal';
import { MenuSurface, MenuItem, MenuSeparator } from './MenuPrimitives';
import ConfirmDelete from './ConfirmDelete';
import WidgetErrorBoundary from './WidgetErrorBoundary';
import DroppedFilterMarker from './DroppedFilterMarker';   // T2301
import { Settings2, Copy, ClipboardCopy, Paintbrush, ClipboardPaste, SquarePen, Rows3 } from 'lucide-react';

export default function WidgetWrapper({
  id, type, editMode = false, enableCtxMenu = false, onConfigure, onSelect, onSwitchToSections, onEditField, onCopy, onDuplicate, onRemove, onCopyFormat, onPasteFormat, canPasteFormat = false, isSelected = false, isMultiSelected = false, showBorders = false, bare = false, overflowVisible = false, resetKeys, children,
}) {
  // T849d: the delete row owns its own arm/confirm state (ConfirmDeleteItem).
  // This counter only DISARMS it — bumped when the pointer leaves the widget,
  // same as the old setConfirmDelete(false).
  const [disarmEpoch, setDisarmEpoch] = useState(0);
  const [ctxMenu, setCtxMenu] = useState(null); // { anchor: virtualEl }
  // master_detail (E7 S3): static full-bleed item -- like tables, no top drag
  // bar (it would cover the list toolbar; the item is not draggable anyway).
  const isTable = type === 'table' || type === 'data' || type === 'master_detail';
  // Full-bleed widgets render with grid editing OFF (editMode=false: RGL
  // drag/resize is dead) but still need the right-click config menu. enableCtxMenu
  // turns on the interactive container + context menu WITHOUT the edit-only chrome
  // (card bg, drag handle, selection rings, show-all-borders) so the designer view
  // of a full-bleed widget stays identical to Live -- only right-click changes. The
  // caller drops Copy/Duplicate/Delete for full-bleed (they no-op on a single-widget
  // section), leaving Settings as the lone item (parity with the section hover gear).
  const interactive = editMode || enableCtxMenu;

  // Escape closes the menu, which unmounts the delete row and with it any armed
  // confirmation — no separate confirm flag to reset.
  useEscapeKey(() => {
    setCtxMenu(null);
  }, !!ctxMenu);

  // T61: isolate this widget's render. A crash shows an error card in this cell
  // (+ a GlitchTip report tagged with the widget) instead of blanking the whole
  // page via the root EB. id/type/editMode + the caller's resetKeys form the
  // boundary's reset signature, so editing/fixing the widget in the designer
  // (or toggling edit mode) clears the error automatically.
  const _ebKeys = [id, type, editMode, ...(Array.isArray(resetKeys) ? resetKeys : [])];
  const guardedChildren = (
    <WidgetErrorBoundary widgetId={id} widgetType={type} resetKeys={_ebKeys}>
      {children}
    </WidgetErrorBoundary>
  );

  if (!interactive) return (
    <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, overflow: overflowVisible ? 'visible' : 'hidden' }}>{guardedChildren}<DroppedFilterMarker widgetId={id} /></div>
  );

  const openCtxMenu = (e) => {
    // T845 (was T92): what the config menu yields to is the ROW SURFACE, not a
    // geometric band. T92 approximated "below the toolbar" with a 24px strip
    // measured from the widget's top edge -- right in intent (the table body owns
    // its RowContextMenu: Unlink, Copy, Delete), wrong as a rule. The strip is
    // invisible, unlabelled, and shrinks to nothing the moment a widget grows
    // chrome: a full-bleed page carrying an action-button row + user dropdowns +
    // filter tabs pushes every reachable pixel out of the band, so Settings turns
    // unreachable in practice (the maintainer, pg_003179). It also punished widgets with no
    // row menu at all -- gallery/kanban/calendar share type 'data', so they
    // inherited a rule written for the grid.
    //
    // Now the question is WHERE the click landed. Rows answer for themselves
    // (tbody / [data-row-id], TableBody); everything else -- toolbar, filter bar,
    // view tabs, column headers, the empty space under the last row -- is widget
    // chrome and opens the widget menu. Column headers keep their own menu because
    // HeaderRow's th handlers stopPropagation before this one runs (same for the
    // lead-col checkbox th and ListView cards); where a surface has NO menu of its
    // own the event arrives here and the widget menu is a better answer than
    // nothing at all.
    if (isTable && typeof e.target?.closest === 'function' && e.target.closest('tbody, [data-row-id]')) {
      // preventDefault keeps the browser menu suppressed when no row action
      // consumed the event -- unchanged from T92.
      e.preventDefault();
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    // Right-click also selects the widget, so the menu visibly targets it (paste/
    // copy formatting, settings) without needing a separate left-click to select first.
    onSelect?.(id);
    const r = { x: e.clientX, y: e.clientY, top: e.clientY, left: e.clientX, bottom: e.clientY, right: e.clientX, width: 0, height: 0 };
    setCtxMenu({ anchor: { getBoundingClientRect: () => r } });
  };

  const closeMenu = () => { setCtxMenu(null); };


  return (
    <div
      style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, overflow: overflowVisible ? 'visible' : 'hidden', outline: 'none' }}
      className={editMode ? ("rounded-xl transition-colors " + (bare ? "" : "bg-surface")) : undefined}
      onContextMenu={openCtxMenu}
      onMouseLeave={() => setDisarmEpoch(n => n + 1)}
    >
      {/* Top-edge drag bar - not for table widgets (toolbar is drag zone) */}
      {editMode && !isTable && <div className="drag-handle absolute top-0 left-0 right-0 z-20 touch-none" style={{ height: 20, cursor: 'grab', pointerEvents: 'auto' }} />}
      {/* T2178: a data widget drags from its view toolbar ([data-toolbar], see
          InterfaceCanvas dragConfig). A view with NO toolbar -- a gallery with no
          title or buttons, a calendar still asking for its date field -- would
          have no grab point at all, so it gets a thin strip. 6 px stays inside
          every toolbar's own top padding, so it never covers a button. */}
      {editMode && isTable && <div className="drag-handle absolute top-0 left-0 right-0 z-20 touch-none" style={{ height: 6, cursor: 'grab', pointerEvents: 'auto' }} />}
      {/* Selection ring — shown when WCP open for this widget (edit mode only) */}
      {editMode && isSelected && <div style={{ position:'absolute', inset:0, border:'2px solid '+ACCENT, borderRadius:'calc(0.75rem * var(--radius-factor, 1))', pointerEvents:'none', zIndex:25 }} />}
      {/* T18 multi-select ring — blue; the orange WCP ring wins if a widget is somehow both */}
      {editMode && isMultiSelected && !isSelected && <div style={{ position:'absolute', inset:0, border:'2px solid #3b82f6', borderRadius:'calc(0.75rem * var(--radius-factor, 1))', pointerEvents:'none', zIndex:24 }} />}
      {/* Show-all-borders overlay — dashed gray, visible above table/any content */}
      {editMode && showBorders && !isSelected && <div style={{ position:'absolute', inset:0, border:'1px dashed var(--fg-faint)', borderRadius:'calc(0.75rem * var(--radius-factor, 1))', pointerEvents:'none', zIndex:10 }} />}

      {/* Content */}
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, overflow: overflowVisible ? 'visible' : 'hidden' }}>
        {guardedChildren}
      </div>
      {/* T2301: a filter condition the server had to skip -- the answer is WIDER */}
      <DroppedFilterMarker widgetId={id} />

      {/* Widget context menu */}
      {ctxMenu && (
        <SmartPortal anchor={ctxMenu.anchor} placement="bottom-start" onClose={closeMenu} zIndex={9999}>
          {/* T963/T971: the widget context menu was another hand-rolled
              blind spot; it rides MenuPrimitives now. */}
          <MenuSurface style={{ minWidth: 160 }}>
            {/* T978: Settings used to render unconditionally, so a host that
                passes no onConfigure still showed the row -- a no-op that reads
                like an entry point into the Designer. No handler, no row. */}
            {onConfigure && (
              <MenuItem icon={Settings2}
                onClick={(e) => { e.stopPropagation(); closeMenu(); onConfigure(id); }}>
                Settings</MenuItem>
            )}
            {onSwitchToSections && (
              <MenuItem icon={Rows3}
                onClick={(e) => { e.stopPropagation(); closeMenu(); onSwitchToSections(id); }}>
                Switch to sections</MenuItem>
            )}
            {onEditField && (
              <MenuItem icon={SquarePen}
                onClick={(e) => { e.stopPropagation(); closeMenu(); onEditField(id); }}>
                Edit field…</MenuItem>
            )}
            {onCopy && (
              <MenuItem icon={ClipboardCopy}
                onClick={(e) => { e.stopPropagation(); closeMenu(); onCopy(id); }}>
                Copy to clipboard</MenuItem>
            )}
            {onDuplicate && (
              <MenuItem icon={Copy}
                onClick={(e) => { e.stopPropagation(); closeMenu(); onDuplicate(id); }}>
                Duplicate</MenuItem>
            )}
            {(onCopyFormat || onPasteFormat) && (
              <>
                <MenuSeparator />
                {onCopyFormat && (
                  <MenuItem icon={Paintbrush}
                    onClick={(e) => { e.stopPropagation(); closeMenu(); onCopyFormat(id); }}>
                    Copy formatting</MenuItem>
                )}
                {onPasteFormat && (
                  <MenuItem icon={ClipboardPaste} disabled={!canPasteFormat}
                    onClick={(e) => { e.stopPropagation(); if (!canPasteFormat) return; closeMenu(); onPasteFormat(id); }}>
                    Paste formatting</MenuItem>
                )}
              </>
            )}
            {onRemove && (
              <>
                <MenuSeparator />
                <ConfirmDelete
                  resetKey={disarmEpoch}
                  onConfirm={() => { closeMenu(); onRemove?.(id); }}
                />
              </>
            )}
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}
