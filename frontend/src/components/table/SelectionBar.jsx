// SPDX-License-Identifier: AGPL-3.0-or-later
// The row-selection bar ("N rows selected" + T827 "Edit cells"), out of
// TableGrid for T2034. It sits BELOW the grid card. It reports its own height
// (onHeight -> useSelectionBarOverhead), so the card makes room and the widget
// budgets for it; where the widget cannot grow (full-bleed, fixed height) it
// keeps a scroll box that sat at the bottom at the bottom.
import { useCallback, useRef } from 'react';
import { X, SquarePen } from 'lucide-react';
import SelectionActions from './SelectionActions';   // T2035

export default function SelectionBar({ count, allowBulkEdit, onClear, onBulkEdit, onHeight, actions = null }) {   // T2035: actions = table buttons on the selected rows
  const roRef = useRef(null);
  const barRef = useCallback((el) => {
    if (roRef.current) { roRef.current.disconnect(); roRef.current = null; }
    if (!el) { if (onHeight) onHeight(0); return; }
    // The grid's scroll box is the <table>'s parent, inside the card just above.
    const sv = el.previousElementSibling?.querySelector('table')?.parentElement;
    const h = el.offsetHeight;
    // Read BEFORE the card makes room (onHeight -> cardHeight re-renders it); the
    // scroll goes after that layout, in the next frame.
    const atBottom = !!sv && sv.scrollHeight - sv.clientHeight - sv.scrollTop <= 2;
    if (onHeight) onHeight(h);
    if (atBottom) requestAnimationFrame(() => { sv.scrollTop = sv.scrollHeight; });
    const ro = new ResizeObserver(() => { if (onHeight) onHeight(el.offsetHeight); });
    ro.observe(el);
    roRef.current = ro;
  }, [onHeight]);

  return (
    <div ref={barRef} data-toolbar="1"
      style={{
        position: 'sticky', bottom: 0, left: 0, right: 0, background: 'var(--surface)',
        borderTop: '1px solid var(--line)',
        boxShadow: '0 -2px 8px rgba(0,0,0,0.06)', // edablo-lint-allow-shadow edablo-lint-allow-literal (sticky footer lift, directional; moved from TableGrid)
        padding: '8px 16px', display: 'flex', alignItems: 'center', gap: 12, zIndex: 10, flexShrink: 0,
      }}>
      <button onClick={onClear}
        style={{ background: 'none', border: 'none', cursor: 'pointer', padding: 2, lineHeight: 0, color: 'var(--fg-faint)' }}>
        <X size={14}/>
      </button>
      <span className="text-xs" style={{ color: 'var(--fg-2)', fontWeight: 500 }}>
        {count} row{count !== 1 ? 's' : ''} selected
      </span>
      <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
        {actions && <SelectionActions buttons={actions.buttons} tableId={actions.tableId} widgetId={actions.widgetId} rowIds={[...(actions.rowIds || [])]} onDone={onClear} />}
        {allowBulkEdit && (
          <button onClick={onBulkEdit}
            className="text-xs text-fg-2 hover:bg-canvas"
            style={{
              display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 10px', fontWeight: 500,
              border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
              background: 'transparent', cursor: 'pointer',
            }}>
            <SquarePen size={14}/>Edit cells
          </button>
        )}
      </div>
    </div>
  );
}
