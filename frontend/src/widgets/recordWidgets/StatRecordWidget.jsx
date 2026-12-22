// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/StatRecordWidget.jsx
// T1032: the page StatTile hosted INSIDE a record layout, master-filtered by
// the record being viewed. Binding mirrors LinkedViewWidget: config.fieldId is
// a link (or lookup-of-link) field ON THE HOST TABLE; the tile aggregates over
// the link-target rows related to {tableId, rowId}, AND the tile's own filters
// (config.stat.filters, e.g. "Date is within this month").
//
// The VALUE is resolved server-side — router_stat._record_scope_ids walks the
// junction tables — so it needs no reverse link field and never trips a URL
// length limit. The ids the host record already holds feed only the drill
// scope (S4): the list a click opens must show exactly the rows the number
// counted, and for a plain link both derive from the same relation (the record
// copy is SSE-live-synced by the layout engine).
import { useMemo } from 'react';
import { AlertTriangle } from 'lucide-react';
import StatTile from '../StatTile';
import { useTranslation } from 'react-i18next';   // T1447

export default function StatRecordWidget({ config = {}, record = null, schemaMap = {}, tableId = null, rowId = null, recordWidgetId = null }) {
  const { t } = useTranslation('common');   // T1447
  const fieldId = config.fieldId || '';
  const field   = schemaMap?.[fieldId] ?? null;
  const isLookupLink  = field?.lookup_link === true;
  const targetTableId = field?.link_row_table_id ?? field?.lookup_link_target_table_id ?? null;
  const isMulti = !!config.stat?.multiAgg;

  // Tile config = the stat subobject with the source table LOCKED to the link
  // target. Memoed so StatTile's fetch effect (keyed by tableId / where
  // identity) does not restart on unrelated host re-renders. A lookup-of-link
  // tile keeps its drill OFF: the drill list cannot take the two-hop scope yet,
  // so a click would open an UNSCOPED list and break the value = list invariant.
  const statCfg = useMemo(
    () => ({
      ...(config.stat ?? {}),
      tableId: targetTableId ?? undefined,
      ...(isLookupLink ? { onClick: { action: 'none' } } : {}),
    }),
    [config.stat, targetTableId, isLookupLink]
  );

  const recordScope = useMemo(() => {
    if (tableId == null || rowId == null) return null;
    // Multi mode only needs the host pair — each source carries its own
    // hostLinkFieldId; single mode needs the full triple.
    if (isMulti) return { hostTable: tableId, hostRow: rowId, linkField: fieldId || '' };
    return (fieldId && targetTableId != null)
      ? { hostTable: tableId, hostRow: rowId, linkField: fieldId }
      : null;
  }, [isMulti, fieldId, tableId, rowId, targetTableId]);

  // Drill scope (S4): plain link values arrive on the record as [{id, ...}];
  // a lookup-of-link resolves its ids server-side at drill time, so it
  // contributes none here.
  const scopeRowIds = useMemo(() => {
    if (isLookupLink) return null;
    const v = field?.title != null ? record?.[field.title] : null;
    if (!Array.isArray(v)) return null;
    return v.map(x => (x && typeof x === 'object') ? x.id : x).filter(id => id != null);
  }, [isLookupLink, field, record]);

  // Restricted viewer (View-As parity): the engine hands a {_restricted} stub —
  // render the same empty, layout-reserving slot FieldWidget renders (WYSIWYG:
  // no badge, no box, nothing to learn from).
  // Restricted viewer (View-As parity): the engine hands a {_restricted} stub —
  // render the same empty, layout-reserving slot FieldWidget renders (WYSIWYG:
  // no badge, no box, nothing to learn from).
  if (field?._restricted) {
    return <div className="h-full w-full" />;
  }
  // Designer preview / any host without a bound row: the value only exists
  // RELATIVE to a record, so an honest placeholder beats an unscoped number
  // (which would read as the tile being broken or leaking other rows).
  const noRowPlaceholder = (
    <div className="h-full w-full flex flex-col items-center justify-center gap-1 bg-surface rounded-xl">
      {config.stat?.title ? <p className="text-xs text-fg-muted">{config.stat.title}</p> : null}
      <p className="text-2xl font-bold text-fg-muted leading-none">—</p>
      <p className="text-2xs text-fg-faint">{t('recordStat.scoped')}</p>
    </div>
  );
  if (isMulti) {
    if (!recordScope) return noRowPlaceholder;
    // Multi-source tile: sources bind (or not) individually via hostLinkFieldId;
    // the anchor link only names the widget's home relation.
    return <StatTile config={statCfg} widgetId={recordWidgetId} recordScope={recordScope} scopeRowIds={null} />;
  }
  if (!fieldId) {
    return (
      <div className="h-full w-full flex items-center justify-center bg-surface rounded-xl">
        <p className="text-xs text-fg-muted">{t('recordStat.pickLink')}</p>
      </div>
    );
  }
  if (!field) {
    // Deleted link field: the FieldWidget tombstone pattern — only an owner /
    // designer ever reaches this (a real restricted role gets no schema entry
    // AND no value, which the _restricted branch above already covers).
    return (
      <div className="h-full w-full flex items-center justify-center gap-2 bg-surface rounded-xl border border-amber-300">
        <AlertTriangle size={14} className="text-amber-600 shrink-0" />
        <p className="text-xs text-amber-800">{t('recordStat.linkGone')}</p>
      </div>
    );
  }
  if (targetTableId == null) {
    return (
      <div className="h-full w-full flex items-center justify-center bg-surface rounded-xl">
        <p className="text-xs text-fg-muted">{t('recordStat.noData')}</p>
      </div>
    );
  }
  if (!recordScope) {
    return noRowPlaceholder;
  }
  return <StatTile config={statCfg} widgetId={recordWidgetId} recordScope={recordScope} scopeRowIds={scopeRowIds} />;
}
