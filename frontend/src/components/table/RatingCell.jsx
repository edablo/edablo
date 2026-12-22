// SPDX-License-Identifier: AGPL-3.0-or-later
import { resolveRatingStyle, CB_FILLED_IDS } from './checkboxStyles';
import { FillHandleCorner, cellBox, isCursorOnlyClick } from './tableHelpers';

// Rating cell: interactive icons (star by default, configurable via ratingStyle prop).
// Extracted from TableGrid (S7 slice 5a).
import FlashAuthor from '../FlashAuthor';

export default function RatingCell({
  cell, rowPx, cellHL, cellDA, locked, row, colId, rowId, dataKeyRef, commitCell,
  ratingStyle = undefined,
  frozenLeft = undefined,
  fh = null,
}) {
  const dk  = dataKeyRef.current[colId] ?? colId;
  const cur = parseInt(row.original[dk]) || 0;
  const { Component: RIco, icoId, active, inactive } = resolveRatingStyle(ratingStyle);
  const fill = CB_FILLED_IDS.has(icoId);
  return (
    <td style={{ width: cell.column.getSize(), height: rowPx, padding: 0, position: 'relative', ...cellHL, ...(frozenLeft != null ? { position:'sticky', left:frozenLeft, zIndex:5, background:'var(--canvas)', boxShadow:'var(--shadow-frozen)' } : {}) }}
      {...cellDA}>
      <div style={cellBox({ height:'100%', gap:1 })}>
        {[1,2,3,4,5].map(n => (
          <button key={n}
            onClick={e => { if (isCursorOnlyClick(e)) return; /* T988 S3: modifier+click = cursor only */ if (locked) return; commitCell(rowId, colId, n === cur ? 0 : n); }}
            style={{ background:'none', border:'none', cursor: locked ? 'default' : 'pointer', padding:'0 1px', lineHeight:0 }}>
            <RIco size={14}
              fill={n <= cur && fill ? active : 'none'}
              stroke={n <= cur ? active : inactive}
              strokeWidth={2} />
          </button>
        ))}
      </div>
      <FillHandleCorner fh={fh} />
      {((cellHL?.animation || '').includes('edabloFlash')) && row.original?._lmb?.name && (
        <div style={{ position:'absolute', top:1, right:1, zIndex:22, pointerEvents:'none' }}>
          <FlashAuthor lmb={row.original._lmb} size={14} />
        </div>
      )}
    </td>
  );
}
