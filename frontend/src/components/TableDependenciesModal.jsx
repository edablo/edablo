// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TableDependenciesModal.jsx — EDEP: table-level "Dependencies"
// Read-only overview for ONE table (LIST, no graph — the maintainer's D3 decision):
//   · Fields           — every field of the table with usage badges:
//                        "Used by N" (Baserow data graph; amber when any
//                        dependant lives in ANOTHER table) and "N in panel"
//                        (config reverse-index). Click a row -> the existing
//                        per-field FieldDependenciesModal stacks ON TOP
//                        (REUSE, zero duplication; the useEscapeKey stack puts
//                        the nested handler on top so Escape closes it first,
//                        and its portal mounts later in document.body so its
//                        backdrop paints above this one).
//   · Incoming links   — link_row fields elsewhere pointing at this table
//                        (rendered through the shared FieldRow).
//   · Used in the panel — config usages of the TABLE itself (Data source /
//                        Linked source), located in the sidebar tree.
// Data: GET /api/raw/tables/{id}/dependencies (one grouped SQL + the mtime-
// cached reverse index — see backend/dependencies.py). Opened from the
// RawDataPage table header ("Dependencies" button). The page is browse-gated;
// the server enforces the endpoint on the REAL role.
// Escape + click-outside per project rule.

import { useState, useEffect } from 'react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import { apiGet, apiPost } from '../api/client';
import Spinner from './Spinner';
import { FieldTypeIcon } from '../utils/fieldTypeIcon';
import FieldDependenciesModal, {
  modelLabel, modelUidt, Chip, FieldRow, ConfigRow, Section, Empty, AutomationRow,
} from './FieldDependenciesModal';
import { X, Workflow, ChevronRight, AlertTriangle, Crosshair } from 'lucide-react';

import { Z } from '../constants';   // T1598: the layer scale
// T202 Faza B: crosshair used by the Broken fields / Fields rows. Module-level
// so its component identity is stable across renders (a component declared in
// the parent body would remount the node on every render). It sits inside a row
// <button>, so it is a <span role="button"> (nested buttons are invalid HTML)
// and the click must not bubble into the drill-in handler.
function LocateBtn({ onLocate }) {
  return (
    <span
      role="button"
      tabIndex={0}
      title="Scroll to this column in the grid"
      onClick={(e) => { e.stopPropagation(); onLocate(); }}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.stopPropagation(); e.preventDefault(); onLocate(); }
      }}
      className="hover:text-accent"
      style={{ cursor: 'pointer', padding: '1px 3px', lineHeight: 0, color: 'var(--fg-faint)', borderRadius: 'calc(3px * var(--radius-factor, 1))', flexShrink: 0 }} /* edablo-lint-allow-radius (micro element below the control step) */
    >
      <Crosshair size={12} />
    </span>
  );
}

export default function TableDependenciesModal({ tableId, tableName, onClose }) {
  const [data,      setData]      = useState(null);
  const [err,       setErr]       = useState(null);
  const [fieldOpen, setFieldOpen] = useState(null);   // field_id -> stacked per-field modal
  const [reload,    setReload]    = useState(0);      // T259 S2: bump -> refetch after cleanup
  const [cleaning,  setCleaning]  = useState(null);   // field_key while its cleanup runs
  const [cleanErr,  setCleanErr]  = useState(null);

  useEscapeKey(onClose);

  useEffect(() => {
    let alive = true;
    setData(null); setErr(null);
    apiGet(`/api/raw/tables/${tableId}/dependencies`)
      .then(d => { if (alive) setData(d); })
      .catch(e => { if (alive) setErr(e?.message || 'Failed to load dependencies'); });
    return () => { alive = false; };
  }, [tableId, reload]);

  // T259 S2: strip the dead field's cosmetic leftovers (column widths / order /
  // visibility / labels / formats) server-side, then refetch -- the reverse
  // index rebuilds off the touched files' mtime. Anything semantic (filter /
  // sort / ...) survives by design, so a group can legitimately stay listed
  // with fewer kinds after a cleanup.
  const handleCleanup = async (fieldKey) => {
    setCleaning(fieldKey); setCleanErr(null);
    try {
      await apiPost(`/api/raw/tables/${tableId}/dependencies/cleanup`, { field_key: fieldKey });
      setReload(r => r + 1);
    } catch (e) {
      setCleanErr(e?.message || 'Cleanup failed');
    } finally {
      setCleaning(null);
    }
  };

  const fields   = data?.fields || [];
  const broken   = fields.filter(f => f.broken);   // T179: DATA-broken (own definition invalid)
  const orphanConfig = data?.orphan_config || [];  // T179 S3: config refs pointing at a deleted field
  const incoming = data?.incoming_links || [];
  const config   = data?.config || [];
  const automations = data?.automations || [];
  const name     = data?.table?.name || tableName || `Table ${tableId}`;

  // T202 Faza B: locate a column of THIS table in the grid underneath. The modal
  // is only ever opened from that table's Raw Data page, so every row here is
  // same-table by construction -- no cross-table navigation, no relay. A column
  // hidden in the active view is a graceful no-op (TableGrid's scrollToCol
  // retries briefly, then gives up) rather than an error.
  const handleLocate = (fieldId) => {
    window.dispatchEvent(new CustomEvent('edablo:scroll-to-column', {
      detail: { tableId, fieldId: `field_${String(fieldId).replace(/^field_/, '')}` },
    }));
  };

  return portal(
    <>
      <div style={{ position: 'fixed', inset: 0, zIndex: Z.modal, background: 'var(--backdrop)' }} onMouseDown={onClose} />
      <div style={{
        position: 'fixed', top: '50%', left: '50%', transform: 'translate(-50%,-50%)', zIndex: Z.modal + 1,
        background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)',
        width: 640, maxWidth: 'var(--overlay-max-w)', maxHeight: '85vh', display: 'flex', flexDirection: 'column', overflow: 'hidden',
      }}>
        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, padding: '12px 16px', borderBottom: '1px solid var(--surface-2)', flexShrink: 0 }}>
          <Workflow size={16} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
          <div style={{ minWidth: 0, flex: 1 }}>
            <div className="text-sm truncate" style={{ fontWeight: 600, color: 'var(--fg)' }}>
              Dependencies — {name}
            </div>
            <div className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
              Where this table's fields and the table itself are used. Click a field for detail.
            </div>
          </div>
          <button onClick={onClose} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)', padding: 4, lineHeight: 0, borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div style={{ padding: '10px 8px', overflowY: 'auto', flex: 1 }}>
          {err ? (
            <div className="text-xs" style={{ color: '#dc2626', padding: '12px 8px' }}>{err}</div>
          ) : !data ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : (
            <>
              {/* T179: broken fields first -- quick-identify list. Each row
                  drills into the per-field modal, which shows the red broken
                  reference (what dead field it points at). */}
              {broken.length > 0 && (
                <>
                  <Section title="Broken fields" count={broken.length}>
                    {broken.map(f => (
                      <button key={`b${f.field_id}`} type="button" onClick={() => setFieldOpen(f.field_id)}
                        className="hover:bg-canvas"
                        style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                                 width: '100%', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>
                        <AlertTriangle size={14} style={{ color: '#dc2626', flexShrink: 0 }} />
                        <span className="truncate text-xs" style={{ color: 'var(--fg)', fontWeight: 500 }}>
                          {f.name}
                        </span>
                        <span className="text-2xs" style={{ color: '#dc2626', whiteSpace: 'nowrap',
                                       overflow: 'hidden', textOverflow: 'ellipsis', minWidth: 0 }}>
                          {f.broken_of && f.broken_of.length
                            ? `references ${f.broken_of.join(', ')}`
                            : 'broken reference'}
                        </span>
                        <span style={{ marginLeft: 'auto', display: 'flex', gap: 5, alignItems: 'center', flexShrink: 0 }}>
                          <LocateBtn onLocate={() => handleLocate(f.field_id)} />
                          <ChevronRight size={12} style={{ color: 'var(--fg-faint)' }} />
                        </span>
                      </button>
                    ))}
                  </Section>
                  <div style={{ height: 1, background: 'var(--surface-2)', margin: '8px 8px' }} />
                </>
              )}
              {/* T179 S3 (Layer B): config references (filter / sort / visibility)
                  pointing at a DELETED field. No live column to mark, so they live
                  here in the list, grouped by the dead field + where it's used. */}
              {orphanConfig.length > 0 && (
                <>
                  {/* T259 S2: per-group "Clean up" strips the dead field's
                      cosmetic entries server-side (designer-gated endpoint);
                      semantic refs survive and keep the group listed. */}
                  <Section title="Broken config references" count={orphanConfig.length}>
                    {orphanConfig.map((o) => (
                      <div key={o.field_key} style={{ padding: '4px 8px 6px' }}>
                        <div className="text-xs" style={{ display:'flex', alignItems:'center', gap:6, 
                                      color:'#dc2626', fontWeight:600, marginBottom:2 }}>
                          <AlertTriangle size={12} style={{ flexShrink:0 }} />
                          <span className="truncate" style={{ minWidth:0, flex:1 }}>
                            Deleted field {o.field_key} still referenced by:
                          </span>
                          <button type="button"
                            onClick={() => handleCleanup(o.field_key)}
                            disabled={cleaning != null}
                            title="Remove this deleted field's leftover column width / order / visibility / label / format entries. Filters and sorts are left untouched."
                            className="text-2xs hover:text-accent"
                            style={{ background:'none', border:'1px solid var(--surface-2)',
                                     cursor: cleaning != null ? 'default' : 'pointer',
                                     color:'var(--fg-faint)', padding:'1px 7px',
                                     flexShrink:0, borderRadius:'calc(8px * var(--radius-factor, 1))',
                                     opacity: cleaning != null && cleaning !== o.field_key ? 0.5 : 1 }}>
                            {cleaning === o.field_key ? 'Cleaning…' : 'Clean up'}
                          </button>
                        </div>
                        {o.usages.map((u, i) => <ConfigRow key={i} item={u} />)}
                      </div>
                    ))}
                    {cleanErr && (
                      <div className="text-2xs" style={{ color: '#dc2626', padding: '0 8px 4px' }}>{cleanErr}</div>
                    )}
                  </Section>
                  <div style={{ height: 1, background: 'var(--surface-2)', margin: '8px 8px' }} />
                </>
              )}
              <Section title="Fields" count={fields.length}>
                {fields.length === 0
                  ? <Empty>This table has no fields.</Empty>
                  : fields.map(f => {
                      const usedBy = (f.used_by_same || 0) + (f.used_by_cross || 0);
                      return (
                        <button key={f.field_id} type="button" onClick={() => setFieldOpen(f.field_id)}
                          className="hover:bg-canvas"
                          style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 8px', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                                   width: '100%', background: 'none', border: 'none', cursor: 'pointer', textAlign: 'left' }}>
                          <span style={{ color: 'var(--fg-faint)', lineHeight: 0, flexShrink: 0 }}>
                            <FieldTypeIcon uidt={modelUidt(f.type)} size={14} />
                          </span>
                          <span className="truncate text-xs" style={{ color: 'var(--fg)', fontWeight: 500 }}>
                            {f.name}
                          </span>
                          {f.primary && <Chip>primary</Chip>}
                          <span className="text-2xs" style={{ color: 'var(--fg-faint)', whiteSpace: 'nowrap' }}>
                            {modelLabel(f.type)}
                          </span>
                          <span style={{ marginLeft: 'auto', display: 'flex', gap: 5, alignItems: 'center', flexShrink: 0 }}>
                            {usedBy > 0 && (
                              <Chip color={f.used_by_cross > 0 ? '#d97706' : undefined}>
                                Used by {usedBy}
                              </Chip>
                            )}
                            {f.config_count > 0 && <Chip>{f.config_count} in panel</Chip>}
                            <LocateBtn onLocate={() => handleLocate(f.field_id)} />
                            <ChevronRight size={12} style={{ color: 'var(--fg-faint)' }} />
                          </span>
                        </button>
                      );
                    })}
              </Section>

              <div style={{ height: 1, background: 'var(--surface-2)', margin: '8px 8px' }} />

              <Section title="Incoming links" count={incoming.length}>
                {incoming.length === 0
                  ? <Empty>No link field points at this table.</Empty>
                  : incoming.map((l, i) => (
                      <FieldRow key={`l${l.field_id}-${i}`}
                        row={{ ...l, type: 'linkrowfield', via: null, broken: false }}
                        selfTableId={tableId} />
                    ))}
              </Section>

              <div style={{ height: 1, background: 'var(--surface-2)', margin: '8px 8px' }} />

              <Section title="Used in the panel" count={config.length}>
                {config.length === 0
                  ? <Empty>The table itself is not referenced by any page, record layout, form, miniature or raw view.</Empty>
                  : config.map((it, i) => <ConfigRow key={`c${i}`} item={it} />)}
              </Section>

              {automations.length > 0 && (
                <>
                  <div style={{ height: 1, background: 'var(--surface-2)', margin: '8px 8px' }} />
                  <Section title="Used by automations" count={automations.length}>
                    {automations.map((a, i) => (
                      <AutomationRow key={`a${a.workflow_id}-${i}`} item={a} />
                    ))}
                  </Section>
                </>
              )}
            </>
          )}
        </div>
      </div>

      {/* Per-field detail — the existing D3 modal stacks on top (REUSE) */}
      {fieldOpen != null && (
        <FieldDependenciesModal tableId={tableId} fieldId={fieldOpen} onClose={() => setFieldOpen(null)} />
      )}
    </>,
    document.body
  );
}
