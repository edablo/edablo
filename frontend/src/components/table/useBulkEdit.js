// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useBulkEdit.js -- apply one value to every selected row
// (T1179 S6, split out of TableGrid.jsx at 1709 lines).
//
// T827's "Edit cells" in one place: it reads each selected row's CURRENT value,
// skips the rows a relative adjustment cannot touch, patches the rest in one
// bulk request and records the whole thing as ONE undo step with the old values
// -- which is the part that has to travel with it. A bulk write that lands
// without its undo entry is indistinguishable from a lost save.
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';

export function useBulkEdit({
  brSourceId, selectedRows, brRows, setBrRows, dataKeyRef, loadBrData, bulkPatchCells,
  // T1432: the origin of the write, so its UNDO replays with the same credentials.
  // A multi-row undo goes back as ONE bulk-patch, and the per-widget op gate refuses a
  // request that cannot say which widget it came from (KL-650). It passes today only
  // because a single-row PATCH is not gated yet -- which is a plan, not a guarantee.
  pageId = null, widgetId = null,
}) {
  // T827: apply one bulk-edit payload to every selected row -- the full paste
  // contract (useCellSelection): optimistic rows, ONE batched bulkPatchCells
  // request, undoStore.record so a single Ctrl+Z reverts the whole operation,
  // rollback + toast on failure. payload.kind === 'set' writes one constant
  // (displayVal = panel row shape, patchVal = /rows/bulk-patch shape);
  // 'adjust' computes each row's value from its CURRENT one (add N days /
  // add amount) and skips rows with an empty or non-parsable base value.
  const bulkAdjust = (adj, oldVal) => {
    if (adj.op === 'numAdd') {
      if (oldVal == null || oldVal === '') return null;
      const n = Number(oldVal);
      if (Number.isNaN(n)) return null;
      const v = n + adj.amount;
      return { pv: v, dv: v };
    }
    if (adj.op === 'dateAdd') {
      const s = typeof oldVal === 'string' ? oldVal.trim() : '';
      if (!s) return null;
      const d = new Date(adj.withTime ? s : s.slice(0, 10) + 'T00:00:00Z');
      if (Number.isNaN(d.getTime())) return null;
      d.setUTCDate(d.getUTCDate() + adj.days);
      const v = adj.withTime ? d.toISOString() : d.toISOString().slice(0, 10);
      return { pv: v, dv: v };
    }
    return null;
  };
  const handleBulkEditApply = async (c, payload) => {
    if (!brSourceId) return;
    const ids = [...selectedRows];
    const patches = [];
    let skipped = 0;
    for (const rid of ids) {
      const row = brRows?.find(r => (r.Id ?? r.id) === rid);
      if (!row) continue;
      const oldVal = row[c.dk] !== undefined ? row[c.dk] : row[c.id];
      let pv, dv;
      if (payload.kind === 'adjust') {
        const r = bulkAdjust(payload.adj, oldVal);
        if (!r) { skipped++; continue; }
        pv = r.pv; dv = r.dv;
      } else {
        pv = payload.patchVal; dv = payload.displayVal;
      }
      if (JSON.stringify(oldVal) === JSON.stringify(dv)) continue;
      patches.push({ rid, oldVal, pv, dv });
    }
    if (!patches.length) {
      showToast(skipped ? 'No changes \u2014 selected rows have no value to adjust' : 'No changes to apply');
      return;
    }
    setBrRows(prev => prev ? prev.map(row => {
      const id = row.Id ?? row.id;
      const p = patches.find(x => String(x.rid) === String(id));
      return p ? { ...row, [c.dk]: p.dv } : row;
    }) : prev);
    const items = patches.map(p => ({ id: p.rid, [c.ft]: p.pv }));
    try {
      await bulkPatchCells(brSourceId, items);
      undoStore.record(
        patches.map(p => ({ tableId: brSourceId, rowId: p.rid, ft: c.ft, oldVal: p.oldVal, newVal: p.pv })),
        `Edit ${patches.length} row${patches.length !== 1 ? 's' : ''} \u00b7 ${c.ft}`,
        { ctx: { pageId, widgetId } }
      );
      showToast(`Updated ${patches.length} row${patches.length !== 1 ? 's' : ''}` + (skipped ? ` (${skipped} skipped \u2014 empty)` : ''), 'success');
    } catch {
      setBrRows(prev => prev ? prev.map(row => {
        const id = row.Id ?? row.id;
        const p = patches.find(x => String(x.rid) === String(id));
        return p ? { ...row, [c.dk]: p.oldVal } : row;
      }) : prev);
      showToast('Bulk edit failed \u2014 changes rolled back.');
    }
  };

  return { handleBulkEditApply };
}
