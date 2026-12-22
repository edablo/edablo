// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DeleteImpactSummary.jsx — EDEP: compact "what breaks" preview
// rendered INSIDE destructive confirm boxes (field delete in FieldEditorModal,
// table delete in TableDeleteModal). Mounts only when the confirm opens, then
// fetches the read-only dependencies endpoint and shows:
//   · red   — things that will BREAK: fields computing from this field,
//             DIRECTLY (used_by) or through a cross-table formula / lookup
//             chain (deep), deduped by field_id (T1088 S1) / cross-table link
//             fields + the distinct count of cross-table computed fields
//             (table mode);
//   · amber — panel-config usages (pages / record layouts / forms /
//             miniatures / raw views) that will lose this reference;
//   · faint — "nothing references this" when both are empty.
// FAIL-OPEN by design: any fetch error renders null — impact info must never
// block a legitimate delete. Read-only; the delete gates are untouched
// (deletes stay owner-only, D3/D4).

import { useState, useEffect } from 'react';
import { apiGet, apiPost } from '../api/client';
import { Section, FieldRow, ConfigRow, AutomationRow } from './FieldDependenciesModal';

const joinNames = (arr, max = 4) => {
  const names = arr.slice(0, max).join(', ');
  const more = arr.length - max;
  return more > 0 ? `${names} +${more} more` : names;
};

export default function DeleteImpactSummary({ tableId, fieldId = null, detailed = false }) {
  const [data,  setData]  = useState(null);
  const [state, setState] = useState('loading');   // loading | ok | error
  // T68 S6: precise delete impact -- how many SAVED filter conditions the
  // resolver says would be invalidated (sim-vs-live diff, kind='delete').
  const [impact, setImpact] = useState(null);

  useEffect(() => {
    let alive = true;
    setState('loading'); setData(null); setImpact(null);
    const url = fieldId != null
      ? `/api/raw/tables/${tableId}/fields/${String(fieldId).replace(/^field_/, '')}/dependencies`
      : `/api/raw/tables/${tableId}/dependencies`;
    apiGet(url)
      .then(d => { if (alive) { setData(d); setState('ok'); } })
      .catch(() => { if (alive) setState('error'); });
    if (detailed && fieldId != null) {
      apiPost('/api/config/integrity/impact', {
        tableId,
        fieldId: Number(String(fieldId).replace(/^field_/, '')),
        change: { kind: 'delete' },
      })
        .then(d => { if (alive) setImpact(d); })
        .catch(() => { /* fail-open -- the coarse usage list still renders */ });
    }
    return () => { alive = false; };
  }, [tableId, fieldId, detailed]);

  if (state === 'error') return null;                       // fail-open
  if (state === 'loading') {
    return <div className="text-2xs text-fg-faint">Checking where this is used…</div>;
  }

  // Detailed mode (field delete confirm): full breakdown of what the delete
  // AFFECTS — fields that compute from this one (they break) + panel configs
  // that lose the reference. Reuses the "Show dependencies" section renderers
  // (Section/FieldRow/ConfigRow). Deliberately OMITS "Computed from" / "Link
  // target": those say where this field READS from, and deleting it doesn't
  // touch them. Read-only (no drill-in/nav), fail-open, scrollable.
  if (detailed && fieldId != null) {
    // T1088 S1: "will break" is used_by PLUS the cross-table dependant closure
    // (`deep`), deduped by field_id. used_by is the DIRECT edge list; a formula
    // in another table reading this field through a lookup chain shows up only
    // in `deep`, and it breaks just the same. The full dependencies modal
    // always showed both; this confirm showed the shorter half, which is the
    // wrong way round -- type conversions are BLOCKED while those chains exist,
    // deletes are not, so Baserow just leaves broken references behind.
    const direct = data?.data?.used_by || [];
    const seenIds = new Set(direct.map(r => r.field_id).filter(id => id != null));
    const extra = (data?.deep || []).filter(r => r.field_id != null && !seenIds.has(r.field_id));
    const usedBy = [...direct, ...extra];
    const cfg    = data?.config || [];
    const autos  = data?.automations || [];
    if (usedBy.length === 0 && cfg.length === 0 && autos.length === 0) {
      return (
        <div className="text-2xs text-fg-faint">
          Nothing references this field — safe to delete.
        </div>
      );
    }
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        {impact?.count > 0 && (
          <div className="text-2xs" style={{ color: '#dc2626' }}>
            {impact.count} saved filter condition{impact.count === 1 ? '' : 's'} will be invalidated.
          </div>
        )}
      <div style={{ maxHeight: 220, overflowY: 'auto', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                    border: '1px solid var(--line)', background: 'var(--surface)', padding: '4px 2px' }}>
        {usedBy.length > 0 && (
          <Section title="Will break" count={usedBy.length}>
            {usedBy.map((r, i) => (
              <FieldRow key={`u${r.field_id}-${r.via?.field_id || 0}-${i}`}
                        row={r} selfTableId={data?.field?.table_id} />
            ))}
          </Section>
        )}
        {cfg.length > 0 && (
          <Section title="Used in the panel" count={cfg.length}>
            {cfg.map((it, i) => <ConfigRow key={`c${i}`} item={it} />)}
          </Section>
        )}
        {autos.length > 0 && (
          <Section title="Used by automations" count={autos.length}>
            {autos.map((a, i) => <AutomationRow key={`a${a.workflow_id}-${i}`} item={a} />)}
          </Section>
        )}
      </div>
      </div>
    );
  }

  let breaks = [];      // names of things that break (red)
  let usages = [];      // config usage labels (amber)

  if (fieldId != null) {
    // field mode: every dependant computes from this field — all of them break.
    // T1088 S1: same union as the detailed branch — direct edges plus the
    // cross-table closure, deduped, so the one-line summary and the expanded
    // confirm never disagree about how many things break.
    const direct = data?.data?.used_by || [];
    const seenIds = new Set(direct.map(r => r.field_id).filter(id => id != null));
    const rows = [...direct, ...(data?.deep || []).filter(r => r.field_id != null && !seenIds.has(r.field_id))];
    breaks = rows.map(r =>
      r.table_name && r.table_id !== data?.field?.table_id
        ? `${r.table_name} → ${r.name}` : r.name);
    usages = (data?.config || []).map(u => u.label);
  } else {
    // table mode: same-table fields die WITH the table — only cross-table
    // references break. Link fields are named; computed fields are a distinct
    // count (cross_dependants excludes link_row, so the two never overlap).
    breaks = (data?.incoming_links || [])
      .filter(l => !l.same_table)
      .map(l => `${l.table_name} → ${l.name}`);
    const computed = data?.cross_dependants || 0;
    if (computed > 0) {
      breaks = [...breaks, `${computed} computed field${computed !== 1 ? 's' : ''} in other tables`];
    }
    usages = (data?.config || []).map(u => u.label);
  }

  // T21 S4: automations touching this field/table (both endpoints return them).
  // A broken automation is a real functional break, so surface it in red.
  const autos = (data?.automations || []).map(a => a.name || `Automation ${a.workflow_id}`);

  if (breaks.length === 0 && usages.length === 0 && autos.length === 0) {
    return (
      <div className="text-2xs text-fg-faint">
        No fields, panel configs or automations reference this.
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
      {breaks.length > 0 && (
        <div className="text-2xs" style={{ color: '#dc2626' }}>
          Will break: {joinNames(breaks)}.
        </div>
      )}
      {autos.length > 0 && (
        <div className="text-2xs" style={{ color: '#dc2626' }}>
          Used by automation{autos.length === 1 ? '' : 's'}: {joinNames(autos)}.
        </div>
      )}
      {usages.length > 0 && (
        <div className="text-2xs" style={{ color: '#d97706' }}>
          Used in the panel: {joinNames(usages)}.
        </div>
      )}
    </div>
  );
}
