// SPDX-License-Identifier: AGPL-3.0-or-later
import LinkedRecordPicker from '../LinkedRecordPicker';
import { useTableT } from './tableI18n';   // T1207: the grid asks for `t` once, not once per cell
import { collatorCompare } from '../../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { useRef, useEffect } from 'react';
import { useAuth } from '../../context/AuthContext';
import { resolveAddLinked } from '../../utils/roles';
import { batchBrLinks } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';
import { FillHandleCorner } from './tableHelpers';
import { isReadDraft } from '../../state/interfaceView';   // T1154: which namespace this page's config was read from

// Linked-record cell: editable link_row picker with optimistic add/remove/replace
// and revert-on-error. Extracted from TableGrid (S7 slice 5b).
import FlashAuthor from '../FlashAuthor';

// T307: how long the picker stays quiet before the buffered clicks are sent as
// one batch. Long enough to swallow a fast 20-click burst, short enough that a
// single deliberate pick still lands immediately from the user's point of view.
// T654: hooks/useLinkBatch.js now carries this same buffer for the record-detail
// widget. If this cell's link handling is ever reworked, move it onto that hook
// rather than growing a second copy -- the window below must stay in step with
// LINK_BATCH_MS there.
const LINK_BATCH_MS = 400;

export default function LinkedRecordCell({
  cell, rowPx, cellHL, cellDA, linkedFieldCfg, row, colId, rowId,
  dataKeyRef, fieldTitlesRef, widgetColConfig, sortAlpha = false, brSourceId, brRows, setBrRows, setErrorCell, errorCell, onPatch,
  frozenLeft = undefined, pageId = null, cfgWidgetId = null, viewId = null, isRowHovered = null,
  fh = null,
}) {
  const t = useTableT();
  const lc = linkedFieldCfg;
  const { user } = useAuth();   // T101-S2: role-gate the picker "+New record"
  const dk = dataKeyRef.current[colId] ?? colId;
  const rawVal = row.original._raw?.[lc.rawKey] ?? row.original[dk] ?? row.original[lc.rawKey] ?? [];
  const rawList = Array.isArray(rawVal) ? rawVal : rawVal ? [rawVal] : [];
  const currentLinks = rawList.map(x => typeof x === 'object' ? { id: x.Id ?? x.id, label: x[lc.labelKey] ?? x.Title ?? x.title ?? x.label ?? x.name ?? '' } : { id: x, label: String(x) }); if (sortAlpha) currentLinks.sort((a,b) => collatorCompare(a.label, b.label));
  const brRowId = row.original.Id ?? row.original.id;

  // ── T307: coalesce picker clicks into ONE request per cell ──────────────
  // The picker used to fire one HTTP request per checkbox click. A 23-record
  // pick meant 23 concurrent requests, each holding a PG pool connection for
  // its permission reads and 2 Baserow round-trips, all queueing on the T300
  // per-cell lock -- the pool ran dry, unrelated endpoints answered 503, the 5s
  // health probe missed its window and "Reconnecting" came back. Chips still
  // update instantly (optimistic, unchanged); only the network write is
  // deferred to one batch after the burst goes quiet.
  const linkBufRef   = useRef({ add: [], remove: [], labels: new Map() });
  const linkTimerRef = useRef(null);
  const flushRef     = useRef(null);
  const _mkLinkObj   = (id, label) => ({ Id: id, [lc.labelKey]: label ?? '' });
  const _linkTitle   = fieldTitlesRef?.current?.[colId] ?? dk;

  // T983: no explicit notify here any more -- batchBrLinks announces the touched
  // row from the API layer, so the undo/redo replay and the original write take
  // the exact same refresh path.
  const _regUndoBatch = (label, undoDelta, redoDelta) => undoStore.recordAction({
    label,
    undo: async () => { await batchBrLinks(brSourceId, colId, brRowId, undoDelta, pageId, cfgWidgetId); },
    redo: async () => { await batchBrLinks(brSourceId, colId, brRowId, redoDelta, pageId, cfgWidgetId); },
  });

  // Net delta of the buffered clicks: ticking then unticking the same record in
  // one burst cancels out and never reaches the server.
  const _drainLinkBuf = () => {
    const buf = linkBufRef.current;
    linkBufRef.current = { add: [], remove: [], labels: new Map() };
    const add    = [...new Set(buf.add.filter(id => !buf.remove.includes(id)))];
    const remove = [...new Set(buf.remove.filter(id => !buf.add.includes(id)))];
    return { add, remove, labels: buf.labels };
  };

  const _flushLinkBatch = async () => {
    clearTimeout(linkTimerRef.current);
    linkTimerRef.current = null;
    const { add, remove, labels } = _drainLinkBuf();
    if (!add.length && !remove.length) return;
    const _send = () => batchBrLinks(brSourceId, colId, brRowId, { add, remove }, pageId, cfgWidgetId);
    try {
      try {
        await _send();
      } catch (e1) {
        // T316: one retry for transient failures before giving up. The batch is
        // idempotent server-side, so retrying is safe even if the first attempt
        // actually committed and only its RESPONSE was lost (503/blip/restart) --
        // which is exactly the case that used to raise a false "failed" toast
        // and roll healthy chips back. Clear 4xx = real rejection, no retry.
        if (/\b(400|401|403|404|422)\b|access|permission|not found/i.test(String(e1?.message ?? ''))) throw e1;
        await new Promise(r => setTimeout(r, 600));
        await _send();
      }
      const n = add.length + remove.length;
      _regUndoBatch(n === 1 ? `${add.length ? 'Link' : 'Unlink'} "${_linkTitle}"` : `Update ${n} links "${_linkTitle}"`,
                    { add: remove, remove: add }, { add, remove });
    } catch (err) {
      console.error('[Link] batch failed:', err.message);
      // Roll back exactly this batch's optimistic chips -- never the whole row,
      // which would also wipe chips added after this batch was drained.
      const addSet = new Set(add);
      setBrRows(prev => prev?.map(r => {
        if ((r.Id ?? r.id) !== brRowId) return r;
        const list = (Array.isArray(r[dk]) ? r[dk] : []).filter(x => !addSet.has(x.Id ?? x.id));
        for (const id of remove) {
          if (!list.some(x => (x.Id ?? x.id) === id)) list.push(_mkLinkObj(id, labels.get(id)));
        }
        return { ...r, [dk]: list };
      }) ?? null);
      showToast(t('toast.linkUpdateFailed'));
      setErrorCell({ rowId: brRowId, colId });
      setTimeout(() => setErrorCell(null), 1500);
    }
  };
  flushRef.current = _flushLinkBatch;   // always the current closure, never stale

  const _scheduleLinkFlush = () => {
    clearTimeout(linkTimerRef.current);
    linkTimerRef.current = setTimeout(() => flushRef.current?.(), LINK_BATCH_MS);
  };

  // Cell unmounts mid-burst (scroll, table switch, navigation): fire the pending
  // delta without touching state -- the row is gone, there is nothing to revert.
  useEffect(() => () => {
    clearTimeout(linkTimerRef.current);
    const { add, remove } = _drainLinkBuf();
    if ((add.length || remove.length) && brSourceId && brRowId != null) {
      batchBrLinks(brSourceId, colId, brRowId, { add, remove }, pageId, cfgWidgetId).catch(() => {});
    }
  }, []);   // eslint-disable-line

  const handleLinkedSave = async action => {
    const _optSnap = brRows?.find(r => (r.Id ?? r.id) === brRowId);
    // Optimistic duplicate placeholder (tmp_ id, not yet in DB): the batch link
    // endpoint would PATCH a nonexistent row and fail. Apply the link change to
    // the chips locally and buffer the FULL resulting id list on the row
    // (_pendingEdits; value = link_row set shape [ids] for the PATCH, display
    // stays chip objects). useRowOps flushes it via patchCell once the real row
    // lands. Mirrors the commitCell optimistic path.
    if (_optSnap?._optimistic) {
      const _ft = fieldTitlesRef?.current?.[colId] ?? dk;
      const mkObj = (id, label) => ({ Id: id, [lc.labelKey]: label ?? '' });
      setBrRows(prev => prev?.map(r => {
        if ((r.Id ?? r.id) !== brRowId) return r;
        let list = Array.isArray(r[dk]) ? [...r[dk]] : [];
        if (action.action === 'replace')       list = [mkObj(action.new, action.label)];
        else if (action.action === 'add')      list = [...list, mkObj(action.id, action.label)];
        else if (action.action === 'remove')   list = list.filter(x => (x.Id ?? x.id) !== action.id);
        else if (action.action === 'clearAll') list = [];
        const ids = list.map(x => x.Id ?? x.id).filter(v => v != null);
        const others = (r._pendingEdits ?? []).filter(e => e.dk !== dk);
        return { ...r, [dk]: list, _pendingEdits: [...others, { dk, ft: _ft, value: ids }] };
      }) ?? null);
      return;
    }
    if (brSourceId && brRowId != null) {
      const dk = dataKeyRef.current[colId] ?? colId;
      const mkObj = (id, label) => ({ Id: id, [lc.labelKey]: label ?? '' });
      const rowSnap = brRows?.find(r => (r.Id ?? r.id) === brRowId);
      const revert = () => rowSnap && setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === brRowId ? rowSnap : r) ?? null);
      // T136 S2b: grid link edits write through the dedicated link endpoints (not
      // patchCell), so the "Edit cell" registrar never sees them -- register the
      // inverse pair after the server write lands, mirroring LinkedViewWidget.
      // T307: replays are now ONE idempotent batch call per step (was a
      // sequential per-id loop); the shared notifier still makes any open record
      // view of this row refetch after a replay.
      const _title = fieldTitlesRef?.current?.[colId] ?? dk;
      if (action.action === 'replace') {
        await _flushLinkBatch();   // T307: keep ordering with any buffered clicks
        setBrRows(prev => prev?.map(r =>
          (r.Id ?? r.id) === brRowId ? { ...r, [dk]: [mkObj(action.new, action.label)] } : r
        ) ?? null);
        const _delta = { add: [action.new], remove: action.old != null ? [action.old] : [] };
        try {
          // T307: ONE atomic request -- the old remove-then-add pair left the
          // cell genuinely empty on the server between the two calls.
          await batchBrLinks(brSourceId, colId, brRowId, _delta, pageId, cfgWidgetId);
          _regUndoBatch(`Replace link "${_title}"`,
            { add: _delta.remove, remove: _delta.add }, _delta);
        } catch (err) {
          console.error('[Link] replace failed:', err.message);
          revert();
          showToast(t('toast.linkUpdateFailed'));
          setErrorCell({ rowId: brRowId, colId });
          setTimeout(() => setErrorCell(null), 1500);
        }
      } else if (action.action === 'add') {
        setBrRows(prev => prev?.map(r =>
          (r.Id ?? r.id) === brRowId ? { ...r, [dk]: [...(r[dk] ?? []), mkObj(action.id, action.label)] } : r
        ) ?? null);
        // T307: buffer instead of firing now -- see _flushLinkBatch.
        linkBufRef.current.add.push(action.id);
        linkBufRef.current.labels.set(action.id, action.label ?? '');
        _scheduleLinkFlush();
      } else if (action.action === 'remove') {
        setBrRows(prev => prev?.map(r =>
          (r.Id ?? r.id) === brRowId ? { ...r, [dk]: (r[dk] ?? []).filter(x => (x.Id ?? x.id) !== action.id) } : r
        ) ?? null);
        // T307: buffer; keep the label so a failed batch can restore the chip.
        linkBufRef.current.remove.push(action.id);
        linkBufRef.current.labels.set(action.id,
          action.label ?? currentLinks.find(l => l.id === action.id)?.label ?? '');
        _scheduleLinkFlush();
      } else if (action.action === 'clearAll') {
        await _flushLinkBatch();   // T307: keep ordering with any buffered clicks
        setBrRows(prev => prev?.map(r => (r.Id ?? r.id) === brRowId ? { ...r, [dk]: [] } : r) ?? null);
        const _ids = (action.ids ?? []).slice();
        try {
          // T307: ONE request. This used to be Promise.all over every id -- the
          // single worst stampede in the file (clear 23 links = 23 requests).
          if (_ids.length) await batchBrLinks(brSourceId, colId, brRowId, { remove: _ids }, pageId, cfgWidgetId);
          if (_ids.length) _regUndoBatch(`Clear links "${_title}"`, { add: _ids }, { remove: _ids });
        } catch (err) {
          console.error('[Link] clearAll failed:', err.message);
          revert();
          showToast(t('toast.linkUpdateFailed'));
          setErrorCell({ rowId: brRowId, colId });
          setTimeout(() => setErrorCell(null), 1500);
        }
      }
    } else if (onPatch) {
      onPatch(rowId, colId, action);
    }
  };
  return (
    <td style={{ width: cell.column.getSize(), height: rowPx, padding: 0, position: 'relative', outline: errorCell?.rowId === brRowId && errorCell?.colId === colId ? '2px solid #ef4444' : 'none', outlineOffset: '-1px', ...cellHL, ...(frozenLeft != null ? { position:'sticky', left:frozenLeft, zIndex:5, background:'var(--canvas)', boxShadow:'var(--shadow-frozen)' } : {}) }}
      {...cellDA}
      className="text-fg-2 max-w-0">
      <LinkedRecordPicker
        currentLinks={currentLinks} field={lc.field}
        brTableId={brSourceId || undefined}
        brFieldId={brSourceId ? colId : undefined}
        parentRowId={brRowId}
        pageId={pageId} widgetId={cfgWidgetId} viewId={viewId}   /* T2334: the view whose column map holds this column's "+ New" */
        /* T1154: the picker filter set on THIS column lives in the page config,
           and interface writes always land in draft -- so without this flag the
           server resolved the filter against the PUBLISHED page and the designer
           saw an unfiltered picker under a popover reading "Filtered - 1". The
           same mount-site idiom the record-detail (T949) and form (T948) pickers
           already use; isReadDraft() is the flag withDraft() reads, and
           interface_namespace on the server is the gate, so a non-designer
           sending draft=1 still resolves live. */
        draft={isReadDraft() ? 1 : 0}
        multi={lc.multi}
        allowAddLinked={resolveAddLinked(lc, widgetColConfig?.columns?.[colId]?.addLinked, user)}   /* T2332: field default, narrowed by this column */
        linkTableId={lc.linkTableId ?? null}
        addLinkedFormId={lc.addLinkedFormId ?? null}
        miniatureConfig={widgetColConfig?.columns?.[colId]?.linkMiniatureConfig ?? null}
        linkDisplayDefault={widgetColConfig?.columns?.[colId]?.linkDisplay || "list"}
        aiSuggest={widgetColConfig?.columns?.[colId]?.aiSuggest === true}
        onSave={handleLinkedSave}
        rowPx={rowPx}
        isRowHovered={isRowHovered}
      />
      <FillHandleCorner fh={fh} />
      {((cellHL?.animation || '').includes('edabloFlash')) && row.original?._lmb?.name && (
        <div style={{ position:'absolute', top:1, right:1, zIndex:22, pointerEvents:'none' }}>
          <FlashAuthor lmb={row.original._lmb} size={14} />
        </div>
      )}
    </td>
  );
}
