// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/ChecklistCell.jsx -- T701: "3/5" in the grid, the list in a popover.
// Virtual EDABLO type on a long_text column (field_meta.checklist), built like
// LocationCell: the stored string stays the cell's truth, so copy/paste and the
// fill handle keep working, and commitCell brings undo and error handling.
import { useRef, useState } from 'react';
import SmartPortal from '../SmartPortal';
import { ChecklistEditor, ChecklistSummary, ChecklistView } from '../Checklist';
import { FillHandleCorner, cellBox, isCursorOnlyClick } from './tableHelpers';
import FlashAuthor from '../FlashAuthor';

export default function ChecklistCell({
  cell, rowPx, cellHL, cellDA, locked, row, colId, rowId, dataKeyRef, commitCell,
  frozenLeft = undefined,
  fh = null,
}) {
  const tdRef = useRef(null);
  const [open, setOpen] = useState(false);
  const raw = row.original[dataKeyRef.current[colId] ?? colId] ?? '';
  const dead = locked && String(raw).trim() === '';
  return (
    <td ref={tdRef} style={{ width: cell.column.getSize(), height: rowPx, padding: 0, position: 'relative', ...cellHL, ...(frozenLeft != null ? { position:'sticky', left:frozenLeft, zIndex:5, background:'var(--canvas)', boxShadow:'var(--shadow-frozen)' } : {}) }}
      {...cellDA}>
      <div data-checklist-cell="1" data-cell-open="" onClick={e => { if (!isCursorOnlyClick(e) && !dead) setOpen(true); }}
        style={cellBox({ height:'100%', cursor: dead ? 'default' : 'pointer', minWidth: 0 })}>
        <ChecklistSummary value={raw} />
      </div>
      {open && (
        <SmartPortal anchor={tdRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div data-cell-editor className="border border-line rounded-lg p-3 overflow-y-auto"
            style={{ background: 'var(--popover)', boxShadow: 'var(--shadow-menu)', width: 'min(var(--overlay-max-w), 360px)', maxHeight: 'min(60vh, 440px)' }}>
            {locked ? <ChecklistView value={raw} /> : <ChecklistEditor value={raw} autoFocus onCommit={v => commitCell(rowId, colId, v)} />}
          </div>
        </SmartPortal>
      )}
      <FillHandleCorner fh={fh} />
      {((cellHL?.animation || '').includes('edabloFlash')) && row.original?._lmb?.name && (
        <div style={{ position:'absolute', top:1, right:1, zIndex:22, pointerEvents:'none' }}>
          <FlashAuthor lmb={row.original._lmb} size={14} />
        </div>
      )}
    </td>
  );
}
