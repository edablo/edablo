// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useFreshDupDisplay.js — fresh-duplicate display state (T216,
// S7 finish — extracted verbatim from TableGrid). Owns the freshDups map
// ({newId:{srcId,pos,...}} bypass filter 5s), the movedIds 3s sorted-highlight
// set, the click-away dismissal effect and the displayItems reorder memo that
// makes a fresh duplicate ride right after its source row (bypassing TanStack
// sort). setFreshDups is handed to useTableEditing/useRowOps by the caller.
import { useState, useMemo, useEffect } from 'react';

export function useFreshDupDisplay({ renderItems }) {
  const [freshDups, setFreshDups] = useState({}); // {newId: {srcId,pos}} bypass filter 5s
  const [movedIds,  setMovedIds]  = useState(new Set()); // sorted highlight 3s

  const freshDupIdSet = useMemo(() => new Set(Object.keys(freshDups).map(Number)), [freshDups]);
  useEffect(() => {
    if (freshDupIdSet.size === 0) return;
    const handler = (e) => {
      if (!e.target.closest('[data-fresh-dup]')) {
        const sortedIds = [...freshDupIdSet].filter(id => freshDups[id]?.status === 'sorted');
        if (sortedIds.length > 0) {
          setMovedIds(prev => new Set([...prev, ...sortedIds]));
          sortedIds.forEach(id => setTimeout(() => setMovedIds(prev => { const n=new Set(prev); n.delete(id); return n; }), 3000));
        }
        setFreshDups({});
      }
    };
    document.addEventListener('click', handler, true);
    return () => document.removeEventListener('click', handler, true);
  }, [freshDupIdSet]); // eslint-disable-line

  // Reorder fresh dup rows to appear right after their source rows (bypasses TanStack sort)
  const displayItems = useMemo(() => {
    if (freshDupIdSet.size === 0) return renderItems;
    const result = [...renderItems];
    [...freshDupIdSet].forEach(freshId => {
      const entry = freshDups[freshId];
      const freshIdx = result.findIndex(it => it.type==='row' && (it.row.original.Id ?? it.row.original.id) === freshId);
      if (freshIdx === -1) return;
      if (entry?.pos === 'stay') {
        const targetIdx = entry.posIdx ?? freshIdx;
        if (targetIdx === freshIdx) return;
        const [removed] = result.splice(freshIdx, 1);
        result.splice(Math.min(targetIdx, result.length), 0, removed);
        return;
      }
      const srcId = entry?.srcId;
      if (!srcId) return;
      const srcIdx = result.findIndex(it => it.type==='row' && (it.row.original.Id ?? it.row.original.id) === srcId);
      if (srcIdx === -1) return;
      const [removed] = result.splice(freshIdx, 1);
      const ns = result.findIndex(it => it.type==='row' && (it.row.original.Id ?? it.row.original.id) === srcId);
      let ins = ns + 1;
      while (ins < result.length && result[ins]?.type==='row' && freshDupIdSet.has(result[ins].row.original.Id ?? result[ins].row.original.id) && freshDups[result[ins].row.original.Id ?? result[ins].row.original.id]?.srcId === srcId) ins++;
      result.splice(ins, 0, removed);
    });
    return result;
  }, [renderItems, freshDupIdSet, freshDups]);

  return { freshDups, setFreshDups, freshDupIdSet, movedIds, displayItems };
}
