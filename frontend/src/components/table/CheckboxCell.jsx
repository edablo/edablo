// SPDX-License-Identifier: AGPL-3.0-or-later
import { renderCheckboxIcon } from './checkboxStyles';
import { showToast } from '../../utils/toast';
import { isDefiniteWriteFailure } from '../../utils/optimisticSave';
import { FillHandleCorner, cellBox, isCursorOnlyClick } from './tableHelpers';
import { useTableT } from './tableI18n';   // T1207: the grid asks for `t` once, not once per cell

// Boolean/checkbox cell with optimistic toggle. Extracted from TableGrid (S7 slice 5a).
import FlashAuthor from '../FlashAuthor';

export default function CheckboxCell({
  cell, rowPx, cellHL, cellDA, locked, row, colId, rowId,
  brRows, dataKeyRef, fieldTitlesRef, setBrRows, patchCell, brSourceId, onPatch,
  checkboxStyle,
  frozenLeft = undefined,
  fh = null,
}) {
  const t = useTableT();
  const checked = !!cell.getValue();
  return (
    <td style={{ width: cell.column.getSize(), height: rowPx, padding: 0, position: 'relative', ...cellHL, ...(frozenLeft != null ? { position:'sticky', left:frozenLeft, zIndex:5, background:'var(--canvas)', boxShadow:'var(--shadow-frozen)' } : {}) }}
      {...cellDA}
      className={!locked ? 'cursor-pointer' : ''}
      onClick={e => {
        // T988 S3: modifier+click only places the cell cursor. Without this a click
        // meant to select would silently flip the value.
        if (isCursorOnlyClick(e)) return;
        if (locked) return;
        const nid = row.original.Id ?? row.original.id ?? row.id;
        if (brRows != null) {
          const dk = dataKeyRef.current[colId] ?? colId;
          const ft = fieldTitlesRef.current[colId] ?? dk;
          // Optimistic update immediately
          setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === nid ? { ...r, [dk]: !checked } : r) ?? null);
          patchCell(brSourceId, nid, { [ft]: !checked })
            .catch((e) => {
              // Uncertain failure (abort on navigation, timeout, network, 5xx): the write
              // usually committed — keep the optimistic toggle; the offline overlay owns UX.
              if (!isDefiniteWriteFailure(e)) return;
              setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === nid ? { ...r, [dk]: checked } : r) ?? null);
              showToast(t('toast.saveFailed'));
            });
        } else if (onPatch) {
          onPatch(rowId, colId, !checked);
        }
      }}>
      <div style={cellBox({ height:'100%', justifyContent:'center' })}>
        {renderCheckboxIcon(checkboxStyle, checked, 17)}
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
