// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/LocationCell.jsx — T829: Location cell for the grid.
//
// Virtual EDABLO type on a text/long_text column (field_meta.location).
// Read = LocationChip (pin + address); a click opens the shared location modal
// (T2335: one blocking modal for every placement; read-only on a locked cell). The stored value stays
// one plain string, so copy/paste, the fill handle and Raw Data keep operating
// on the truthful cell content.

import { useState } from 'react';
import { LocationChip, LocationModal } from '../LocationEditor';
import { FillHandleCorner, cellBox, isCursorOnlyClick } from './tableHelpers';
import FlashAuthor from '../FlashAuthor';

export default function LocationCell({
  cell, rowPx, cellHL, cellDA, locked, row, colId, rowId, dataKeyRef, commitCell,
  frozenLeft = undefined,
  fh = null,
}) {
  const dk = dataKeyRef.current[colId] ?? colId;
  const raw = row.original[dk];
  const hasVal = String(raw ?? '').trim() !== '';
  const [open, setOpen] = useState(false);
  return (
    <td style={{ width: cell.column.getSize(), height: rowPx, padding: 0, position: 'relative', ...cellHL, ...(frozenLeft != null ? { position:'sticky', left:frozenLeft, zIndex:5, background:'var(--canvas)', boxShadow:'var(--shadow-frozen)' } : {}) }}
      {...cellDA}>
      <div data-location-cell="1" data-cell-open=""
        onClick={e => { if (isCursorOnlyClick(e)) return; /* T988 S3: modifier+click = cursor only */ if (locked && !hasVal) return; setOpen(true); }}
        style={cellBox({ height:'100%', cursor: (locked && !hasVal) ? 'default' : 'pointer', minWidth: 0 })}>
        <LocationChip raw={raw} textCls="text-xs" />
      </div>
      {open && (
        <LocationModal raw={raw} readOnly={locked} onClose={() => setOpen(false)}
          onCommit={locked ? undefined : (v => commitCell(rowId, colId, v))} />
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
