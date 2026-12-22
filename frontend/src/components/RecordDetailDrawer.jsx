// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordDetailDrawer.jsx
// Slide-in record drawer with read + edit mode.
// Open: window.dispatchEvent(new CustomEvent('edablo:open-record', { detail: { tableId, rowId } }))

import { useEffect, useState, useRef } from 'react';
import { hasNoInlineEditor } from '../utils/readOnlyFields';   // T1364
import { Pencil, X, ChevronUp, ChevronDown, History, Copy, Check, MessageSquare } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { usePageSSE } from '../hooks/usePageSSE';
import { useFlashCells } from '../hooks/useFlashCells';
import { getBrFields, getBrRecord, patchBrRecord } from '../api/baserow';
import { getFieldMeta } from '../api/builder';
import { undoStore } from '../state/undoStore';
import { withDraft } from '../state/interfaceView';
import { ROWS_STALE_EVENT } from '../state/rowRefresh';
import { showToast } from '../utils/toast';
import { FieldValue, FieldEditor } from './FieldDisplay';
import { copyFieldToClipboard } from '../utils/fieldClipboard';   // T1987
import Spinner from './Spinner';
import { apiGet } from '../api/client';
import ActionButton from './ActionButton';
import FlashAuthor from './FlashAuthor';
import useActions from '../hooks/useActions';
import { applyFieldMeta } from '../utils/fieldMeta';   // T981: single field_meta enrichment
import HistoryWidget from '../widgets/recordWidgets/HistoryWidget';
import RecordLastChange from './RecordLastChange';
import CopyLinkButton from './CopyLinkButton';   // T1940
import CommentsWidget from '../widgets/recordWidgets/CommentsWidget';

const SKIP_UITD = new Set(['ID','AutoNumber','CreatedTime','LastModifiedTime','CreatedBy','LastModifiedBy']);
const SKIP_SYS  = new Set(['ncRecordId','ncRecordHash','CreatedAt','UpdatedAt']);
// T1364: shared reading. This file is the no-layout FALLBACK in RecordHostStack,
// so its copy of the gap was live too, not dead code.

export default function RecordDetailDrawer({ tableId, rowId, pageId = null, widgetId = null, columnStyles = null, depth = 0, isTop = true, stackLen = 1, onClose, rowContext = null, onNavigate = null }) {
  useEscapeKey(onClose, isTop);
  const [record,   setRecord]   = useState(null);
  const [fields,   setFields]   = useState([]);
  const [loading,  setLoading]  = useState(true);
  const [editMode, setEditMode] = useState(false);
  const [draft,    setDraft]    = useState({});
  const [saving,   setSaving]   = useState(false);
  const [recordButtons, setRecordButtons] = useState([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [commentsOpen, setCommentsOpen] = useState(false);   // T36: comment thread (fallback without a layout)
  const { run: runAction, pendingId } = useActions({ pageId, widgetId });
  const recordRef = useRef(null);
  const fieldsRef = useRef([]);
  const busyRef   = useRef(false);
  const ownPatchedRef = useRef(new Set()); // own-edit flash keys (f.id ?? title) — suppress SSE flash
  const [copiedField, setCopiedField] = useState(null);
  const copyTimerRef = useRef(null);
  const handleCopy = (fieldKey, field, val) => {
    copyFieldToClipboard(field, val).then(() => {   // T1987: URL -> clickable link
      setCopiedField(fieldKey);
      clearTimeout(copyTimerRef.current);
      copyTimerRef.current = setTimeout(() => setCopiedField(null), 1500);
    }).catch(() => {});
  };
  useEffect(() => { recordRef.current = record; }, [record]);
  useEffect(() => { fieldsRef.current = fields; }, [fields]);
  useEffect(() => { busyRef.current = editMode || saving; }, [editMode, saving]);
  const { flashed, flash } = useFlashCells();
  const { lastEvent } = usePageSSE(pageId, tableId ? [String(tableId)] : []);
  useEffect(() => {
    if (!tableId || !rowId || busyRef.current) return;
    if (Number(lastEvent?.table) !== Number(tableId)) return;
    getBrRecord(tableId, rowId, pageId, widgetId).then(rec => {
      const prev = recordRef.current;
      if (prev && rec) {
        const keys = [];
        for (const f of fieldsRef.current) {
          const a = prev[f.title], b = rec[f.title];
          if (a === b) continue;
          try { if (JSON.stringify(a) === JSON.stringify(b)) continue; } catch (_e) {}
          { const _k = f.id ?? f.title; if (!ownPatchedRef.current.has(_k)) keys.push(_k); }
        }
        if (keys.length) flash(keys);
      }
      setRecord(rec);
    }).catch(() => {});
  }, [lastEvent]); // eslint-disable-line

  useEffect(() => {
    if (!tableId || !rowId) return;
    setLoading(true); setEditMode(false); setDraft({});
    Promise.all([
      getBrRecord(tableId, rowId, pageId, widgetId),
      getBrFields(tableId, pageId, widgetId),
      getFieldMeta(tableId).catch(() => ({})),   // E18-S9: fail-open — never block render
    ])
      .then(([rec, flds, fmData]) => {
        setRecord(rec);
        // E18-S9: enrich each field with the GLOBAL checkbox / rating glyph style
        // from field_meta so FieldValue / FieldEditor render the configured glyph
        // here exactly as in the grid (no per-widget columnStyles dependency).
        const _fmFields = fmData?.fields ?? {};
        setFields((flds?.fields ?? [])
          .filter(f => !SKIP_UITD.has(f.uidt) && !SKIP_SYS.has(f.title))
          .map(f => applyFieldMeta(f, _fmFields[f.id] ?? {})));   // T981 (T829 S5 cont.): one enrichment allowlist, see utils/fieldMeta.js
      })
      .finally(() => setLoading(false));
  }, [tableId, rowId]);

  // Record-detail action buttons for this widget (role-filtered server-side).
  // No widget context (e.g. opened from global search) -> no buttons.
  useEffect(() => {
    if (!pageId || !widgetId) { setRecordButtons([]); return; }
    let alive = true;
    apiGet(withDraft(`/api/actions/buttons?pageId=${encodeURIComponent(pageId)}&widgetId=${encodeURIComponent(widgetId)}`))
      .then(d => { if (alive) setRecordButtons(Array.isArray(d?.buttons) ? d.buttons : []); })
      .catch(() => { if (alive) setRecordButtons([]); });
    return () => { alive = false; };
  }, [pageId, widgetId]);

  // T136 fix: apply a data-undo replay to this open drawer (it has no SSE live
  // sync of its own, so without this the reverted value only showed after a
  // full page refresh). T983: link writes announce on the same channel, so
  // fields derived from links refresh here too.
  useEffect(() => {
    if (!tableId || !rowId) return;
    const onStale = (e) => {
      const rows = e?.detail?.rows || [];
      if (!rows.some(r => Number(r.tableId) === Number(tableId) && String(r.rowId) === String(rowId))) return;
      getBrRecord(tableId, rowId, pageId, widgetId).then(rec => { if (rec) setRecord(rec); }).catch(() => {});
    };
    window.addEventListener(ROWS_STALE_EVENT, onStale);
    return () => window.removeEventListener(ROWS_STALE_EVENT, onStale);
  }, [tableId, rowId, pageId, widgetId]);

  async function handleSave() {
    if (!Object.keys(draft).length) { setEditMode(false); return; }
    setSaving(true);
    for (const _t of Object.keys(draft)) {
      const _f = fieldsRef.current.find(f => f.title === _t); const _k = _f ? (_f.id ?? _f.title) : _t;
      ownPatchedRef.current.add(_k); setTimeout(() => ownPatchedRef.current.delete(_k), 5000);
    }
    // T136 S2: capture pre-save values so the drawer edit lands on the global
    // undo stack (same contract as RecordLayoutEngine.save(): draft keeps the
    // display shape, links map server-side).
    const prevRec = record ?? {};
    const undoItems = Object.keys(draft)
      .filter(k => JSON.stringify(prevRec[k]) !== JSON.stringify(draft[k]))
      .map(k => ({ tableId, rowId, ft: k, oldVal: prevRec[k] ?? null, newVal: draft[k] }));
    try {
      await patchBrRecord(tableId, rowId, draft, pageId, widgetId);
      // T1432: same origin as the write on the line above -- an undo of several fields
      // replays as ONE bulk-patch, which the per-widget gate refuses without it (KL-650).
      if (undoItems.length) undoStore.record(undoItems, undoItems.length === 1 ? `Edit "${undoItems[0].ft}"` : `Edit ${undoItems.length} fields`,
        { ctx: { pageId, widgetId } });
      setRecord(r => ({ ...r, ...draft }));
      setDraft({}); setEditMode(false);
    } catch (e) { if (!e?.isDbError) showToast('Save failed: ' + (e.message ?? 'check connection')); }
    finally { setSaving(false); }
  }

  return (
    <div className="fixed left-0 right-0 bottom-0 top-[var(--topbar-h)] flex justify-end pointer-events-none" style={{ zIndex: 60 + depth * 2 }}>
      {isTop && <div className="absolute top-0 bottom-0 right-0 left-0 md:left-[var(--sb-w)] bg-black/25 pointer-events-auto" onClick={onClose} />}
      <div className="relative w-full max-w-96 bg-popover shadow-modal flex flex-col h-full pointer-events-auto"
        style={{ transform: `translateX(-${(stackLen - 1 - depth) * 8}px)` }}>

        {/* Header */}
        <div className="flex items-center gap-1.5 px-3 py-1.5 border-b border-line shrink-0">
          {rowContext && rowContext.rowIds?.length > 0 && (
            <div className="flex items-center gap-0.5 shrink-0">
              <button onClick={() => onNavigate?.(-1)}
                disabled={!rowContext || rowContext.rowIndex <= 0}
                className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted disabled:opacity-30 disabled:cursor-not-allowed"
                title="Previous record"><ChevronUp size={14} /></button>
              <span className="text-2xs text-fg-faint tabular-nums select-none">
                {rowContext.rowIndex + 1}/{rowContext.rowIds.length}
              </span>
              <button onClick={() => onNavigate?.(1)}
                disabled={!rowContext || rowContext.rowIndex >= rowContext.rowIds.length - 1}
                className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted disabled:opacity-30 disabled:cursor-not-allowed"
                title="Next record"><ChevronDown size={14} /></button>
            </div>
          )}
          {/* T1818: same header line as RecordLayoutModal -- one vocabulary for both record surfaces. */}
          <RecordLastChange tableId={tableId} rowId={rowId} pageId={pageId} />
          <div className="flex-1" />
          {!loading && !editMode && (
            <button onClick={() => setEditMode(true)}
              className="flex items-center gap-1 px-2.5 py-1 text-xs rounded-lg border border-line text-fg-muted hover:border-accent hover:text-accent">
              <Pencil size={12} />
              Edit
            </button>
          )}
          {editMode && (
            <>
              <button onClick={handleSave} disabled={saving}
                className="px-3 py-1 text-xs rounded-lg bg-accent text-accent-fg hover:bg-accent-strong disabled:opacity-50">
                {saving ? '\u2026' : 'Save'}
              </button>
              <button onClick={() => { setDraft({}); setEditMode(false); }}
                className="px-3 py-1 text-xs rounded-lg border border-line text-fg-muted hover:border-line">
                Cancel
              </button>
            </>
          )}
          <CopyLinkButton size={16} title="Copy link to this record" /* T1940: every record card, every depth */
            className="p-1.5 rounded-lg hover:bg-surface-2 text-fg-muted" />
          <button onClick={onClose} className="p-1.5 rounded-lg hover:bg-surface-2 text-fg-muted">
            <X size={16} />
          </button>
        </div>

        {/* Record action buttons (E2 slice 3) */}
        {!loading && recordButtons.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 px-5 py-2.5 border-b border-line bg-canvas shrink-0">
            {recordButtons.map((bn) => (
              <ActionButton
                key={bn.buttonId}
                button={bn}
                onRun={runAction}
                pending={pendingId === bn.buttonId}
                context={{ tableId, rowId, recordUuid: record?.uuid ?? record?.Uuid ?? null, fields: record ?? {} }}
              />
            ))}
          </div>
        )}

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {loading ? <Spinner /> : (
            <div className="space-y-4">
              {fields.map(f => {
                const val   = f.title in draft ? draft[f.title] : record?.[f.title];
                const isRO  = hasNoInlineEditor(f.uidt);
                return (
                  <div key={f.id ?? f.title} style={flashed[f.id ?? f.title] ? { animation: 'edabloFlash 1.45s ease-out', margin: '-2px -6px', padding: '2px 6px', borderRadius: 'calc(8px * var(--radius-factor, 1))' } : undefined}>
                    <div className="flex items-center gap-1.5 mb-1 group/copy">
                      <p className="flex-1 min-w-0 text-xs font-medium text-fg-muted uppercase tracking-wide truncate">{f.title}{flashed[f.id ?? f.title] && record?._lmb?.name && <FlashAuthor lmb={record._lmb} size={14} />}</p>
                      {val != null && val !== '' && !editMode && (
                        <button
                          onPointerDown={e => e.stopPropagation()}
                          onMouseDown={e => e.stopPropagation()}
                          onClick={e => { e.stopPropagation(); handleCopy(f.id ?? f.title, f, val); }}
                          title="Copy to clipboard"
                          className={`flex-shrink-0 transition-opacity p-0.5 rounded-lg text-fg-faint hover:text-accent ${copiedField === (f.id ?? f.title) ? 'opacity-100 text-accent' : 'opacity-0 pointer-events-none group-hover/copy:opacity-100 group-hover/copy:pointer-events-auto'}`}
                        >
                          {copiedField === (f.id ?? f.title) ? <Check size={12} /> : <Copy size={12} />}
                        </button>
                      )}
                    </div>
                    {editMode && !isRO
                      ? <FieldEditor field={f} value={val} onChange={v => setDraft(d => ({ ...d, [f.title]: v }))} checkboxStyle={f.checkboxStyle}
                          uploadCtx={{ tableId, field: f.title, pageId, widgetId }} />   /* T1556 */
                      : <FieldValue  field={f} value={val} checkboxStyle={f.checkboxStyle} ratingStyle={f.ratingStyle} rowRef={{ tableId, rowId, pageId, widgetId }} />}
                  </div>
                );
              })}
              {!fields.length && <p className="text-sm text-fg-muted">No fields to display.</p>}
            </div>
          )}
        </div>

        {/* Comments — collapsible section at the bottom of the drawer (T36).
            The layout-less fallback surface: same widget as the 'comments'
            record-layout block, embedded like Activity below. */}
        {!loading && (
          <div className="shrink-0 border-t border-line">
            <button
              onClick={() => setCommentsOpen(v => !v)}
              className="w-full flex items-center gap-2 px-5 py-2 text-xs text-fg-muted hover:text-fg-base hover:bg-surface-2 transition-colors"
            >
              <MessageSquare size={14} />
              <span className="font-medium">Comments</span>
              <span className="ml-auto">
                {commentsOpen ? <ChevronDown size={12} /> : <ChevronUp size={12} />}
              </span>
            </button>
            {commentsOpen && (
              <div style={{ height: 320 }} className="border-t border-line">
                <CommentsWidget tableId={tableId} rowId={rowId} config={{ titleMode: 'off' }} />
              </div>
            )}
          </div>
        )}

        {/* History — collapsible section at the bottom of the drawer */}
        {!loading && (
          <div className="shrink-0 border-t border-line">
            <button
              onClick={() => setHistoryOpen(v => !v)}
              className="w-full flex items-center gap-2 px-5 py-2 text-xs text-fg-muted hover:text-fg-base hover:bg-surface-2 transition-colors"
            >
              <History size={14} />
              <span className="font-medium">Activity</span>
              <span className="ml-auto">
                {historyOpen ? <ChevronDown size={12} /> : <ChevronUp size={12} />}
              </span>
            </button>
            {historyOpen && (
              <div style={{ height: 320 }} className="border-t border-line">
                <HistoryWidget tableId={tableId} rowId={rowId} pageId={pageId} />
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
