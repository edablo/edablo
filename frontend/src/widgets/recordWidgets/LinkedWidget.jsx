// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/LinkedWidget.jsx
// Record-bound "Linked records" widget for the Record-detail layout engine
// (E1, S4). Renders ONE link_row field of the host record either as a list of
// the linked records or as a compact table of their fields.
//
// MAX REUSE (FilteredListModal precedent): the link value already carried by
// the host record ({id,value}[]) drives the list with zero extra fetch; the
// table mode fetches the linked rows ONCE (getBrRowsByIds -- scoped server-side
// by id via the new row_ids param) and renders each cell through FieldValue
// (FieldDisplay). Clicking a linked record dispatches edablo:open-record, which
// opens it as a NESTED record modal (-10px) via RecordHostStack.
//
// Field ref is the live field id (schemaMap key, same convention as
// FieldWidget) -- rename-safe (D3): no title is ever stored in config.
//
// Props (engine-supplied): config, record, schemaMap, tableId, rowId.
//   config: { fieldId, display:'list'|'table', visibleFields:[fieldId,...] }

import { useEffect, useMemo, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { FieldValue } from '../../components/FieldDisplay';
import { getBrFields, getBrRowsByIds } from '../../api/baserow';
import Spinner from '../../components/Spinner';
import useOpenRecord from '../../hooks/useOpenRecord';
import useRecordLayouts from '../../hooks/useRecordLayouts';
import { useTranslation } from 'react-i18next';   // T1447
import { linkedColumnKeys } from './linkedColumns';   // T2396

const Label = ({ title }) => (
  <p className="text-xs font-medium text-fg-muted mb-1 truncate px-2">
    {title}
  </p>
);

export default function LinkedWidget({ config = {}, record, schemaMap = {}, tableId, rowId }) {
  const { t } = useTranslation('common');   // T1447
  // T250: depth-stamped dispatcher (useOpenRecord) -- a raw window event would
  // read as a page-level open (sourceDepth 0) and truncate the host record's
  // own modal instead of nesting the linked record above it.
  const dispatchOpen = useOpenRecord();
  const field = schemaMap?.[config.fieldId] ?? null;
  const display = config.display === 'table' ? 'table' : 'list';
  const relatedTableId = field?.link_row_table_id ?? null;
  // T1009 S5: this open carries no widget setup, so what it can open is the
  // RELATED table's row-click pin -- and if that table has none, the chip is not
  // a link at all. Offering the click and then answering it with a modal saying
  // nothing is configured was the T927 dead end. Shared hook = ONE request per
  // table however many chips render (T991).
  const { clickLayoutId, status: pinStatus } = useRecordLayouts(relatedTableId);
  const canOpen = !!clickLayoutId;
  // Until the answer arrives the chip keeps looking like a link: flipping it to
  // inert and back is worse than a click that resolves a moment later, and the
  // common case (a configured table) ends up clickable anyway.
  const looksOpenable = canOpen || pinStatus !== 'ready';
  const openRecord = (tid, rid) => {
    if (!tid || rid == null || !canOpen) return;
    dispatchOpen({ tableId: tid, rowId: rid });
  };
  const visibleFields = linkedColumnKeys(config.visibleFields);

  // Link value lives on the host record, keyed by the live field title (D3).
  const links = useMemo(
    () => (field && Array.isArray(record?.[field.title]) ? record[field.title].filter(Boolean) : []),
    [field, record]
  );
  const ids = useMemo(() => links.map((l) => l?.id).filter((v) => v != null), [links]);

  // Table mode: fetch linked rows + related schema once.
  const wantTable = display === 'table' && !!relatedTableId && !!record;
  const [relFields, setRelFields] = useState([]);
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const idsKey = ids.join(',');
  const vfKey = visibleFields.join(',');

  useEffect(() => {
    if (!wantTable || !ids.length) { setRelFields([]); setRows([]); setLoading(false); return; }
    let alive = true;
    setLoading(true);
    const csv = visibleFields.length ? visibleFields.join(',') : '';
    Promise.all([getBrFields(relatedTableId), getBrRowsByIds(relatedTableId, ids, csv)])
      .then(([fl, data]) => {
        if (!alive) return;
        setRelFields(fl?.fields ?? []);
        setRows(Array.isArray(data?.list) ? data.list : []);
      })
      .catch(() => { if (alive) { setRelFields([]); setRows([]); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [wantTable, relatedTableId, idsKey, vfKey]);

  // No / bad field.
  if (!field || relatedTableId == null) {
    return (
      <div className="h-full flex items-center px-2 text-xs text-fg-muted italic">
        {config.fieldId ? t('linked.notLinked') : t('linked.noneSelected')}
      </div>
    );
  }

  // Designer preview (no bound record).
  if (!record || rowId == null) {
    return (
      <div className="h-full flex flex-col px-2 py-1 overflow-hidden">
        <Label title={field.title} />
        <p className="text-2xs text-fg-faint italic">Linked records ({display})</p>
      </div>
    );
  }

  // Empty.
  if (!ids.length) {
    return (
      <div className="h-full flex flex-col px-2 py-1 overflow-hidden">
        <Label title={field.title} />
        <p className="text-xs text-fg-faint italic mt-1">{t('linked.noRecords')}</p>
      </div>
    );
  }

  // List mode -- uses the value already on the record (no fetch).
  if (display === 'list') {
    return (
      <div className="h-full flex flex-col px-2 py-1 overflow-hidden">
        <Label title={field.title} />
        <ul className="min-h-0 flex-1 overflow-auto space-y-1">
          {links.map((l, i) => (
            <li key={l?.id ?? i}>
              <button
                onClick={() => openRecord(relatedTableId, l?.id)}
                disabled={!looksOpenable}
                className={'w-full flex items-center gap-1.5 px-2 py-1 rounded-lg border border-line bg-surface text-left transition-colors group/lnkrow '
                  + (looksOpenable ? 'hover:border-accent/60 hover:bg-accent-bg' : 'cursor-default')}
              >
                <span className="min-w-0 flex-1 text-xs text-fg truncate">{l?.value ?? ('record ' + (l?.id ?? '?'))}</span>
                {/* T758: named group -- a bare one also matched the canvas <section>, so
                    every chevron in the list turned accent as soon as the cursor entered
                    the section. Colour only, so no pointer-events/touch handling needed. */}
                {looksOpenable && <ChevronRight size={14} className="shrink-0 text-fg-faint group-hover/lnkrow:text-accent" />}
              </button>
            </li>
          ))}
        </ul>
      </div>
    );
  }

  // Table mode.
  const byId = {};
  relFields.forEach((f) => { byId[f.id] = f; });
  const cols = visibleFields.length
    ? visibleFields.map((id) => byId[id]).filter(Boolean)
    : relFields;

  return (
    <div className="h-full flex flex-col px-2 py-1 overflow-hidden">
      <Label title={field.title} />
      <div className="min-h-0 flex-1 overflow-auto rounded-lg border border-line">
        {loading ? (
          <div className="h-full flex items-center justify-center"><Spinner /></div>
        ) : (
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 z-10 bg-canvas">
              <tr className="text-left text-fg-muted">
                {cols.map((c) => (
                  <th key={c.id} className="px-2 py-1 font-medium border-b border-line whitespace-nowrap">{c.title}</th>
                ))}
                {!cols.length && <th className="px-2 py-1 border-b border-line">&nbsp;</th>}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={() => openRecord(relatedTableId, r.id)}
                  className={looksOpenable ? 'cursor-pointer hover:bg-accent-bg transition-colors' : ''}>
                  {cols.map((c) => (
                    <td key={c.id} className="px-2 py-1 border-b border-line align-top">
                      <FieldValue field={c} value={r?.[c.title]} />
                    </td>
                  ))}
                  {!cols.length && <td className="px-2 py-1 border-b border-line text-fg-faint">record {r.id}</td>}
                </tr>
              ))}
              {!rows.length && (
                <tr><td colSpan={Math.max(1, cols.length)} className="px-2 py-3 text-center text-fg-faint italic">{t('linked.noRecords')}</td></tr>
              )}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
