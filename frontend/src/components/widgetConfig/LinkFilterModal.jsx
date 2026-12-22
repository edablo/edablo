// SPDX-License-Identifier: AGPL-3.0-or-later
import portal from '../../utils/portal';
import { Filter, X } from 'lucide-react';
import { ACCENT } from '../../constants';
import useEscapeKey from '../../hooks/useEscapeKey';
import FilterControl from '../FilterControl';
import { readJSON, writeJSON } from '../../utils/storage';
import useModalResize, { ResizeHandle } from '../../hooks/useModalResize';
import { HelpTip } from '../../help/HelpText';   // T1112: shared help registry

// T871: the box is user-resizable by the bottom-right corner through the SHARED
// useModalResize hook + ResizeHandle (T855) -- one implementation and one grip
// graphic app-wide, pointer events so it works on touch too. The size is
// remembered across opens under this modal's own storage key (the hook is
// session-only by default; callers that want persistence pass initial+onCommit).
// Viewport caps are FUNCTIONS: they are read at drag time, so a window resize
// between renders cannot let the box grow off-screen.
const SIZE_KEY = 'linkFilterModal:size';

// LOCAL (per-widget) filter for a link_row picker (T101-S6): narrows which
// TARGET-table rows are offered in the record picker for THIS field instance
// only. It never replaces the field's GLOBAL picker filter (FieldEditorModal /
// field_meta.linkFilter) -- the server AND-combines the two, so this layer can
// only narrow the global default further. Wraps FilterControl against the
// target table. Escape AND click-outside both close (project UX rule).
// data-dropdown-keep keeps the parent settings popover open while the modal is
// up; data-portal keeps the WIDGET CONFIG PANEL open (T868, 2026-08-05). That
// panel closes itself on any document pointerdown landing outside its window
// unless the target sits under [data-portal] -- and this modal portals to
// document.body, i.e. outside it. Without the marker the first click INSIDE the
// modal (e.g. "Add condition") read as a click outside and tore down the panel
// together with the modal. Both markers are needed: they answer to two different
// guards (SmartPortal vs WidgetConfigPanel).
// Edits are live (onChange writes straight through onColPatch).
export default function LinkFilterModal({ tableId, value, onChange, onClose, fieldTitle, sourceTableId = null }) {
  useEscapeKey(onClose);
  const { boxRef, sizeStyle, startResize } = useModalResize({
    minW: 380, minH: 220,
    maxW: () => window.innerWidth - 32,
    maxH: () => window.innerHeight - 32,
    centered: true,
    initial: () => {
      const s = readJSON(SIZE_KEY, null);
      return (s && Number(s.w) > 0 && Number(s.h) > 0) ? { w: Number(s.w), h: Number(s.h) } : null;
    },
    onCommit: (s) => { if (s && s.w > 0 && s.h > 0) writeJSON(SIZE_KEY, s); },
  });
  return portal(
    <div data-portal="" data-dropdown-keep="" onMouseDown={onClose}
      style={{ position:'fixed', inset:0, zIndex:10300, background:'var(--backdrop)',
               display:'flex', alignItems:'center', justifyContent:'center' }}>
      <div ref={boxRef} onMouseDown={e=>e.stopPropagation()}
        className="bg-popover border border-line rounded-xl shadow-menu"
        style={{ position:'relative', width:'min(560px, var(--overlay-max-w))', maxHeight:'80vh',
                 maxWidth:'calc(100vw - 32px)', overflow:'hidden',
                 display:'flex', flexDirection:'column', ...(sizeStyle || {}) }}>
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line">
          <Filter size={14} style={{ color:ACCENT }} />
          <div className="flex-1 min-w-0">
      <p className="text-xs font-semibold text-fg-2 truncate">Picker filter (this widget){fieldTitle?` \u00b7 ${fieldTitle}`:''}<HelpTip id="filters.linkPickerWidget" /></p>
          </div>
          <button onClick={onClose} className="p-1 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-canvas"><X size={16}/></button>
        </div>
        <ResizeHandle onPointerDown={startResize} />
        <div className="p-3 overflow-auto" style={{ flex: 1, minHeight: 0 }}>
          {tableId
            ? <FilterControl tableId={tableId} sourceTableId={sourceTableId} value={value} onChange={onChange} aiAssist={false} />
            : <p className="text-xs text-fg-faint italic">No linked table for this field.</p>}
        </div>
      </div>
    </div>,
    document.body
  );
}
