// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiExtractModal.jsx
// T24 S2 / T25 -- shared AI suggestion modal (ghost values -> Apply) for the
// fill-fields engine. Opened via a window CustomEvent so any surface (grid row
// menu, list view, future record-detail buttons) can trigger it without prop
// drilling:
//
//   window.dispatchEvent(new CustomEvent('edablo:ai-extract', { detail: {
//     tableId, rowId,
//     requests: [ { fieldIds:[...], source?, prompt?, instructions? }, ... ],
//     kind: 'extract' | 'fill',
//   }}));
//
// Each request maps 1:1 to one POST /api/ai/fill-fields call (the engine takes
// ONE source per call; the DISPATCHER does the batching-by-source grouping).
// T25 extraction = one inline request (source: the WCP attachment field,
// instructions: the label->field mapping). T24 config-mode fill = one request
// per ai_fill source group with bare fieldIds.
//
// Nothing is written until the user clicks Apply. T1754: the write itself is no
// longer this file's business -- it builds a Proposal with one row.update op and
// hands it to state/proposalApply, which performs the same single PATCH, records
// the same single undoStore step, and owns what happens when an op fails. This
// file therefore imports NO write helper any more and came off the T136
// no-restricted-imports allowlist in that commit; proposalApply is on it
// instead, once, for all four AI features.
// The AI provenance flag is still set best-effort AFTER the write (the PATCH
// path clears flags for human writes, so order matters).
import { useEffect, useRef, useState } from 'react';
import { Sparkles, Wand2, X, RefreshCw, AlertTriangle, ArrowRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { getBrFields, getBrRecord } from '../api/baserow';
import { aiFillFields, setAiProvenance } from '../api/builder';
import { markAi as markAiComputed } from '../state/aiProvenance';   // T1175
import { applyProposal, describeResult } from '../state/proposalApply';   // T1754
import { notifyRowsStale } from '../state/rowRefresh';
import { ProposalActions } from './ProposalReview';                      // T1754 S2
import { showToast } from '../utils/toast';
import useEscapeKey from '../hooks/useEscapeKey';
import { useAuth } from '../context/AuthContext';
import { isRealOwner } from '../utils/roles';
import { friendlyError } from '../utils/friendlyError';

// Render a grid-shape cell value (title-keyed row) for display. Link cells are
// [{id,value}], multi-select [{id,value}], single-select {id,value} or text.
// T2385: the server labels a suggested date as ISO (2026-09-21); everything else in the panel
// shows the field's own format (21/09/2026), so the suggestion is shown the same way.
function dateLabel(txt, fmt) {
  const m = /^(\d{4})-(\d{2})-(\d{2})(.*)$/.exec(String(txt ?? ''));
  if (!m || fmt === 'ISO') return txt;
  return (fmt === 'US' ? m[2] + '/' + m[3] : m[3] + '/' + m[2]) + '/' + m[1] + m[4];
}

function renderVal(v) {
  if (v === null || v === undefined || v === '') return '';
  if (Array.isArray(v)) {
    return v.map(x => (x && typeof x === 'object') ? (x.value ?? x.visible_name ?? ('#' + x.id)) : String(x))
            .filter(Boolean).join(', ');
  }
  if (typeof v === 'object') return v.value ?? (v.id != null ? '#' + v.id : '');
  return String(v);
}

// Normalize a grid-shape OLD value into the PATCH shape the write path (and an
// undo replay) accepts: link [{id,value}] -> [ids]; multi-select -> [{id}];
// single-select object -> {id}; scalars pass through. `type` is the panel
// uidt name (LinkToAnotherRecord / MultiSelect / ...), not a raw Baserow type.
function patchShapeOld(v, type) {
  if (v === null || v === undefined || v === '') return null;
  if (Array.isArray(v)) {
    if (type === 'LinkToAnotherRecord') return v.map(x => (x && typeof x === 'object') ? x.id : x).filter(x => x != null);
    return v.map(x => (x && typeof x === 'object' && x.id != null) ? { id: x.id } : x);
  }
  if (typeof v === 'object' && v.id != null) return { id: v.id };
  return v;
}

export default function AiExtractModal({ firstEvent = null }) {
  const { t } = useTranslation('table');
  const owner = isRealOwner(useAuth().user);   // T2416: the REAL owner   // T2150: a spent budget reads differently to the one who can act on it
  const [job, setJob] = useState(null);            // {tableId, rowId, requests, kind}
  const [busy, setBusy] = useState(false);         // engine calls in flight
  const [applyBusy, setApplyBusy] = useState(false);
  const [fieldsById, setFieldsById] = useState({}); // field_XXXX -> {title, type}
  const [oldRow, setOldRow] = useState({});        // title-keyed grid-shape row
  const [sugs, setSugs] = useState(null);          // {values, labels, errors, nulls, order, failures}
  const [checked, setChecked] = useState(() => new Set());
  const [fatal, setFatal] = useState(null);
  const seqRef = useRef(0);                        // ignore stale async results after reopen/close

  const close = () => { if (!applyBusy) { seqRef.current++; setJob(null); } };
  useEscapeKey(close, !!job);

  // Open on the global event; each open gets its own sequence token.
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.tableId || !d.rowId || !Array.isArray(d.requests) || !d.requests.length) return;
      seqRef.current++;
      // T1578: the origin travels WITH THE JOB. This modal is mounted without
      // job props (AiExtractMount in InterfacePage and in RawDataOverlays), so
      // there is nothing to read pageId/widgetId from at this end -- the sender
      // knows which widget the user clicked in, and it is the only one who does.
      setJob({ tableId: d.tableId, rowId: d.rowId, requests: d.requests, kind: d.kind || 'extract',
               pageId: d.pageId ?? null, widgetId: d.widgetId ?? null });
    };
    window.addEventListener('edablo:ai-extract', h);
    if (firstEvent) h(firstEvent);   // T2149: the event that made AiExtractMount load this
    return () => window.removeEventListener('edablo:ai-extract', h);
  }, [firstEvent]);

  // Run the engine calls whenever a job opens.
  useEffect(() => {
    if (!job) return;
    const seq = seqRef.current;
    let cancelled = false;
    (async () => {
      setBusy(true); setFatal(null); setSugs(null); setChecked(new Set());
      try {
        const [flds, row] = await Promise.all([
          getBrFields(job.tableId),
          getBrRecord(job.tableId, job.rowId, null, null, { silent: true }).catch(() => ({})),
        ]);
        if (cancelled || seqRef.current !== seq) return;
        const byId = {};
        // getBrFields resolves to a {fields:[...]} WRAPPER; items are
        // {id:'field_XXXX', title, uidt} -- the id is ALREADY prefixed. Keep
        // defensive fallbacks for bare-array / raw shapes.
        const fieldList = Array.isArray(flds?.fields) ? flds.fields
          : (Array.isArray(flds) ? flds : []);
        fieldList.forEach(f => {
          const key = String(f.id).startsWith('field_') ? String(f.id) : 'field_' + f.id;
          byId[key] = { title: f.title ?? f.name, type: f.uidt ?? f.type, dateFormat: f.date_format || 'EU' };
        });
        setFieldsById(byId);
        setOldRow(row && typeof row === 'object' ? row : {});

        const merged = { values: {}, labels: {}, errors: {}, nulls: [], order: [], failures: [] };
        for (const req of job.requests) {
          const ids = Array.isArray(req.fieldIds) ? req.fieldIds : [];
          ids.forEach(id => { if (!merged.order.includes(id)) merged.order.push(id); });
          try {
            const extra = {};
            if (req.source) extra.source = req.source;
            // sourceKind='fields' (T25): expand the picked context fields into
            // {field_XXXX} placeholder lines -- the engine resolves them from
            // the live row and injects the values into the prompt.
            let prompt = req.prompt || '';
            if (Array.isArray(req.contextFieldIds) && req.contextFieldIds.length) {
              const lines = req.contextFieldIds
                .filter(fid => byId[fid])
                .map(fid => '- ' + byId[fid].title + ': {' + fid + '}');
              if (lines.length) {
                prompt = (prompt ? prompt + '\n\n' : '')
                  + 'ROW CONTEXT (values from this row):\n' + lines.join('\n');
              }
            }
            if (prompt) extra.prompt = prompt;
            if (req.instructions) extra.instructions = req.instructions;
            if (req.model) extra.model = req.model;
            if (req.source && job.pageId && job.widgetId) { extra.pageId = job.pageId; extra.widgetId = job.widgetId; }   // T2439 p.3: a non-designer's extraction is rebuilt server-side from this view's config
            const r = await aiFillFields(job.tableId, job.rowId, ids, Object.keys(extra).length ? extra : null);
            if (cancelled || seqRef.current !== seq) return;
            Object.assign(merged.values, r?.values || {});
            Object.assign(merged.labels, r?.labels || {});
            Object.assign(merged.errors, r?.errors || {});
            (r?.nulls || []).forEach(k => { if (!merged.nulls.includes(k)) merged.nulls.push(k); });
            // Config mode ([] fieldIds): the server decides the targets.
            Object.keys(r?.values || {}).concat(r?.nulls || [], Object.keys(r?.errors || {}))
              .forEach(id => { if (!merged.order.includes(id)) merged.order.push(id); });
          } catch (err) {
            if (cancelled || seqRef.current !== seq) return;
            merged.failures.push(friendlyError(err, { owner, fallback: t('ai.requestFailed') }));
          }
        }
        if (cancelled || seqRef.current !== seq) return;
        setSugs(merged);
        setChecked(new Set(Object.keys(merged.values)));
      } catch (err) {
        if (!cancelled && seqRef.current === seq) setFatal(friendlyError(err, { owner, fallback: t('ai.requestFailed') }));
      } finally {
        if (!cancelled && seqRef.current === seq) setBusy(false);
      }
    })();
    return () => { cancelled = true; };
  }, [job]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = (fid) => setChecked(prev => {
    const n = new Set(prev);
    if (n.has(fid)) n.delete(fid); else n.add(fid);
    return n;
  });

  const apply = async () => {
    if (!job || !sugs || applyBusy) return;
    const fids = [...checked].filter(fid => fid in sugs.values && fieldsById[fid]);
    if (!fids.length) return;
    // `payload` is what we write; `undoBefore` is the SAME KEYS carrying the
    // values the user saw in the old-vs-new column. Both are title-keyed patch
    // shapes, so the inverse is the same call with the other object.
    const payload = {}; const undoBefore = {};
    for (const fid of fids) {
      const meta = fieldsById[fid];
      payload[meta.title] = sugs.values[fid];
      undoBefore[meta.title] = patchShapeOld(oldRow[meta.title], meta.type);
    }
    setApplyBusy(true);
    try {
      // T1754: the write goes through the shared Proposal apply instead of a
      // private patch. Same single PATCH, same single undo step -- what changes
      // is that the step, the rollback and the wording of a failure now come
      // from one place that every AI feature uses. `before` rides in the target
      // so the inverse restores what the user was shown, not what the row holds
      // by the time they press Ctrl+Z.
      const res = await applyProposal({
        id: `fill-${job.tableId}-${job.rowId}-${seqRef.current}`,
        source: 'fill-fields',
        summary: t('ai.applied', { count: fids.length }),
        ops: [{
          kind: 'row.update',
          method: 'PATCH',
          endpoint: '/api/baserow/tables/{table_id}/data/{row_id}',
          target: { tableId: job.tableId, rowId: job.rowId,
                    pageId: job.pageId, widgetId: job.widgetId, before: undoBefore },
          payload,
        }],
      }, { label: 'AI fill' });
      if (!res.ok) throw new Error(describeResult(res));
      // T2494: the live update of a table made minutes ago can be missing (the
      // server watches a new table only from its next check), so ask for the row.
      notifyRowsStale([{ tableId: job.tableId, rowId: job.rowId }]);
      setAiProvenance(job.tableId, job.rowId, fids, 'set').catch(() => {});
      // T1175: paint the markers in the same beat as the values. The store is
      // otherwise only filled on entering a table, so without this the cue the
      // user just earned would not appear until a reload.
      markAiComputed(job.tableId, job.rowId, fids);
      showToast(t('ai.applied', { count: fids.length }), 'success');
      setApplyBusy(false);
      seqRef.current++;
      setJob(null);
    } catch (err) {
      setApplyBusy(false);
      const msg = err?.fieldErrors ? Object.values(err.fieldErrors).join(' ') : (err?.message || t('ai.applyFailed'));
      setFatal(msg);
    }
  };

  if (!job) return null;

  const Icon = job.kind === 'fill' ? Sparkles : Wand2;
  const order = sugs?.order || [];
  const applyCount = [...checked].filter(fid => sugs && fid in sugs.values).length;

  return (
    <div className="fixed inset-0 z-[10050] flex items-center justify-center" role="dialog" aria-modal="true">
      <div className="absolute inset-0 bg-backdrop" onClick={close} />
      <div className="relative w-[440px] max-w-overlay max-h-[80vh] flex flex-col rounded-xl shadow-modal border border-line"
           style={{ background: 'var(--popover)' }}>
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line">
          <Icon size={16} style={{ color: 'var(--accent)' }} />
          <div className="text-sm font-semibold text-fg-2 flex-1">
            {job.kind === 'fill' ? t('ai.titleFill') : t('ai.titleExtract')}
          </div>
          <button onClick={close} className="p-1 rounded-lg hover:bg-canvas text-fg-faint" aria-label={t('ai.cancel')}>
            <X size={14} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-3">
          {busy && (
            <div className="flex items-center gap-2 py-6 justify-center text-xs text-fg-faint">
              <RefreshCw size={14} className="animate-spin" /> {t('ai.analyzing')}
            </div>
          )}
          {!busy && fatal && (
            <div className="flex items-start gap-2 py-2 text-xs text-red-500">
              <AlertTriangle size={14} className="shrink-0 mt-0.5" /> <span>{fatal}</span>
            </div>
          )}
          {!busy && !fatal && sugs && (
            <div className="space-y-1.5">
              {order.length === 0 && sugs.failures.length === 0 && (
                <div className="py-4 text-center text-xs text-fg-faint italic">{t('ai.empty')}</div>
              )}
              {order.map(fid => {
                const meta = fieldsById[fid];
                if (!meta) return null;
                const has = fid in sugs.values;
                const err = sugs.errors[fid];
                const oldTxt = renderVal(oldRow[meta.title]);
                const isDate = /^Date/.test(String(meta.type || ''));
                const newTxt = has ? (isDate ? dateLabel(sugs.labels[fid] ?? '', meta.dateFormat) : (sugs.labels[fid] ?? '')) : '';
                const differs = has && oldTxt !== '' && oldTxt !== newTxt;
                return (
                  <div key={fid} className="flex items-start gap-2 px-2 py-1.5 rounded-lg border border-line bg-canvas/40">
                    {has ? (
                      <input type="checkbox" checked={checked.has(fid)} onChange={() => toggle(fid)}
                             className="mt-0.5 accent-accent" />
                    ) : (
                      <span className="w-[13px] shrink-0" />
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="text-2xs font-medium text-fg-2 truncate">{meta.title}</div>
                      {has && (
                        <div className="text-xs text-fg-2 flex items-center gap-1.5 flex-wrap">
                          {differs && <span className="line-through text-fg-faint truncate max-w-[140px]">{oldTxt}</span>}
                          {differs && <ArrowRight size={12} className="shrink-0 text-fg-faint" />}
                          <span className="font-medium" style={{ color: 'var(--accent)' }}>{newTxt}</span>
                        </div>
                      )}
                      {!has && err && (
                        <div className="text-2xs text-amber-600 flex items-center gap-1">
                          <AlertTriangle size={12} className="shrink-0" /> <span className="truncate">{String(err)}</span>
                        </div>
                      )}
                      {!has && !err && (
                        <div className="text-2xs text-fg-faint italic">{t('ai.noSuggestion')}</div>
                      )}
                    </div>
                  </div>
                );
              })}
              {sugs.failures.map((msg, i) => (
                <div key={'f' + i} className="flex items-start gap-2 px-2 py-1.5 text-2xs text-red-500">
                  <AlertTriangle size={12} className="shrink-0 mt-0.5" /> <span>{msg}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* T1754 S2: the actions come from the shared atom so this dialog, the
            rich-text popover and the automation generator offer the same three
            in the same order -- they were spelled four different ways. The
            WORDS stay this feature's (and its i18n's); only the shape and the
            behaviour are shared. Order reads apply-first here because the atom
            puts the primary action first, where the old footer put it last --
            the one visible change, and the one worth having consistent. */}
        <div className="flex items-center justify-end gap-2 px-4 py-3 border-t border-line">
          <ProposalActions
            busy={applyBusy}
            canApply={!busy && applyCount > 0}
            applyLabel={t('ai.apply', { count: applyCount })}
            busyLabel={t('ai.apply', { count: applyCount })}
            discardLabel={t('ai.cancel')}
            onApply={apply}
            onDiscard={close}
          />
        </div>
      </div>
    </div>
  );
}
