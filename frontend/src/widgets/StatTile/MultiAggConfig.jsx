// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/MultiAggConfig.jsx
// Builder dla multi-source aggregation -- reuzywа FilterControl
import { useState, useEffect } from 'react';
import { apiPost } from '../../api/client';
import { getBrTables, getBrFields } from '../../api/baserow';
import { baseGroupLabels } from '../../utils/tableGroups';  // T38-S4: tag table options by base
import SearchableSelect from '../../components/SearchableSelect';
import FilterControl from '../../components/FilterControl';
import { toWhereString } from '../../components/FilterControl/utils';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { ChevronDown, RotateCcw, X, AlertTriangle } from 'lucide-react';
import useConfigIntegrity from '../../hooks/useConfigIntegrity';
import { statTileGroups } from './integrityRefs';
import { evalFormula } from './multiFormula';
import { selectCls } from '../../components/fieldDensity';
import { Select } from '../../components/FieldPrimitives';   // T1170: searchable past SEARCH_MIN

const FNS = [
  { value: 'sum',   label: 'Sum' },
  { value: 'avg',   label: 'Average' },
  { value: 'min',   label: 'Min' },
  { value: 'max',   label: 'Max' },
  { value: 'count', label: 'Count rows' },
];

const NUMERIC_UIDTS = new Set(["Number","Currency","Decimal","Percent","Rating","Duration","AutoNumber","Formula","Rollup","FormulaNumber"]);

function FieldFnRow({ tableId, field, fn, onChange }) {
  const [opts, setOpts] = useState([{ value: "", label: "— field —" }]);
  useEffect(() => {
    if (!tableId) return;
    getBrFields(tableId).then(r => {
      const nums = (r?.fields ?? []).filter(f => NUMERIC_UIDTS.has(f.uidt));
      setOpts([{ value: "", label: "— field —" }, ...nums.map(f => ({ value: f.id, label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))]);
    }).catch(() => {});
  }, [tableId]);
  return (
    <div className="flex gap-1.5 items-center">
      <div className="flex-1 min-w-0">
        <SearchableSelect value={field ?? ""} onChange={v => onChange({ field: v, _fieldLabel: (opts.find(o => o.value === v)?.label) || null })} options={opts} placeholder="— field —" />
      </div>
      <select value={fn ?? "sum"} onChange={e => onChange({ fn: e.target.value })}
        className={selectCls('inline', 'shrink-0')}>
        {FNS.map(f => <option key={f.value} value={f.value}>{f.label}</option>)}
      </select>
    </div>
  );
}

const ChevronIcon = ({ open }) => <ChevronDown size={14} className={"transition-transform " + (open ? "rotate-180" : "")} />;

function SourceRow({ letter, src, tables, onChange, onRemove, partial, onRefresh, issue, hostLinkFieldOpts = null, hostTableId = null }) {
  const [showFilter, setShowFilter] = useState(!!(src.filters?.conditions?.length));
  const condCount = src.filters?.conditions?.length ?? 0;

  return (
    <div className="border border-line rounded-lg p-2 space-y-2 bg-canvas">
      {/* Header: letter + tabela + usun */}
      <div className="flex items-center gap-2">
        <span className="text-sm font-bold text-accent w-4 shrink-0">{letter}</span>
      {partial != null ? (
          <span className="text-xs font-mono px-1.5 py-0.5 rounded-lg bg-accent-bg text-accent border border-accent/30 leading-none shrink-0">
            {typeof partial === 'number' ? partial.toLocaleString(undefined, { maximumFractionDigits: 2 }) : partial}
          </span>
        ) : (
          <span className="text-xs text-fg-faint">—</span>
        )}
        <button onClick={onRefresh} title="Recalculate" className="text-fg-faint hover:text-accent transition-colors ml-auto shrink-0">
          <RotateCcw size={12} />
        </button>
        <div className="flex-1">
          <SearchableSelect
            value={src.tableId ?? ""}
            onChange={v => onChange({ tableId: v, field: "", filters: {} })}
            options={[{ value: "", label: "— table —" }, ...tables]}
            placeholder="— table —" />
        </div>
        <button onClick={onRemove} className="text-fg-faint hover:text-red-400 transition-colors shrink-0">
          <X size={14} />
        </button>
      </div>

      {/* Pole + funkcja */}
      {src.tableId && (
        <FieldFnRow tableId={src.tableId} field={src.field} fn={src.fn} onChange={onChange} />
      )}

      {/* T1032 S3: record-bound host — scope this source to the viewed record
          via a host link field whose target IS this source's table. No matching
          link = the row stays global (nothing to offer). */}
      {hostLinkFieldOpts && src.tableId && (() => {
        const matching = hostLinkFieldOpts.filter(o => String(o.targetTableId) === String(src.tableId));
        if (!matching.length) return null;
        return (
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-fg-faint shrink-0">Scope</span>
            <Select density="inline" className="flex-1 min-w-0"
              value={src.hostLinkFieldId ?? ''}
              onChange={v => onChange({ hostLinkFieldId: v || null })}
              options={[{ value: '', label: 'Whole table' },
                ...matching.map(o => ({ value: o.value, label: 'This record via ' + o.label }))]} />
          </div>
        );
      })()}

      {issue && (
        <div className="flex items-center gap-2 px-2 py-1 rounded-lg border border-amber-300 bg-amber-50">
          <AlertTriangle size={12} className="text-amber-600 shrink-0" />
          <div className="min-w-0 flex-1">
            <div className="text-2xs text-amber-800 font-medium truncate">{issue.lastKnownLabel || src.field}</div>
            <div className="text-2xs text-amber-600 truncate">{issue.detail}</div>
          </div>
        </div>
      )}

      {/* Filter toggle */}
      {src.tableId && (
        <div>
          <button
            onClick={() => setShowFilter(v => !v)}
            className="flex items-center gap-1.5 text-xs text-fg-muted hover:text-accent transition-colors py-0.5">
            <ChevronIcon open={showFilter} />
            Filter
            {condCount > 0 && (
              <span className="ml-1 px-1.5 py-0.5 bg-accent-bg text-accent rounded-lg text-xs font-medium">
                {condCount}
              </span>
            )}
          </button>
          {showFilter && (
            <div className="mt-1.5">
              <FilterControl
                tableId={src.tableId}
                sourceTableId={hostTableId ?? undefined}
                value={src.filters ?? {}}
                onChange={v => onChange({ filters: v })}
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function MultiAggConfig({ c, ch, hostLinkFieldOpts = null, hostTableId = null }) {
  const [tables, setTables] = useState([]);

  useEffect(() => {
    getBrTables().then(r => {
      const raw = r?.tables ?? [];
      const grp = baseGroupLabels(raw);   // T38-S4: {} unless tenant spans >1 base
      setTables(raw.map(t => ({ value: t.id, label: t.title, group: grp[t.id] })));
    }).catch(() => {});
  }, []);

  const [partials, setPartials] = useState({});
  const [fetchErr, setFetchErr] = useState('');

  function _srcWhere(s) {
    if (s.filters?.conditions?.length) return toWhereString(s.filters);
    const f = s.filter;
    if (f?.field && f?.value) return `(${f.field},${f.op ?? 'eq'},${f.value})`;
    return s.where ?? '';
  }

  function fetchPartials() {
    const ma2 = c.multiAgg ?? {};
    const srcs = ma2.sources ?? {};
    const active = Object.entries(srcs).filter(([, s]) => s.tableId);
    if (!active.length) { setPartials({}); return; }
    setFetchErr('');
    const sources = {};
    for (const [k, s] of active) {
      sources[k] = { tableId: s.tableId, field: s.field, fn: s.fn || 'sum', where: _srcWhere(s), filters: s.filters || null };
    }
    const formula = (ma2.formula || Object.keys(sources)[0] || 'A').toUpperCase();
    apiPost('/api/widget-aggregate/multi', { sources, formula })
      .then(r => { if (r?.partials) setPartials(r.partials); else setFetchErr('no partials'); })
      .catch(e => setFetchErr(String(e)));
  }

  const _maJson = JSON.stringify(c.multiAgg);
  useEffect(() => {
    const t = setTimeout(fetchPartials, 400);
    return () => clearTimeout(t);
  }, [_maJson]);

  const ma      = c.multiAgg ?? { sources: {}, formula: "" };
  const sources = ma.sources ?? {};
  const keys    = Object.keys(sources);

  // T68 S3b: flag dead source fields (deleted, or non-numeric for a numeric fn).
  // Per-source filter conditions self-tombstone inside their own FilterControl,
  // so only the field reference is checked here, keyed back to its source letter.
  const integrityGroups = statTileGroups(c, { withFilters: false });
  const { issues: integrityIssues } = useConfigIntegrity({ groups: integrityGroups, enabled: true });
  const issueByLetter = {};
  integrityIssues.forEach((i) => {
    if (i && i.refId && typeof i.source === 'string' && i.source.startsWith('agg:')) issueByLetter[i.source.slice(4)] = i;
  });

  function updateSource(key, patch) {
    ch({ multiAgg: { ...ma, sources: { ...sources, [key]: { ...sources[key], ...patch } } } });
  }
  function addSource() {
    const k = String.fromCharCode(65 + keys.length);
    ch({ multiAgg: { ...ma, sources: { ...sources, [k]: { tableId: "", field: "", fn: "sum", filters: {} } } } });
  }
  function removeSource(key) {
    const { [key]: _, ...rest } = sources;
    ch({ multiAgg: { ...ma, sources: rest } });
  }

  return (
    <div className="space-y-2">
      {keys.map(k => (
        <SourceRow
          key={k} letter={k} src={sources[k]} tables={tables}
          onChange={patch => updateSource(k, patch)}
          onRemove={() => removeSource(k)}
          partial={partials[k] ?? null}
          onRefresh={fetchPartials}
          issue={issueByLetter[k]}
          hostLinkFieldOpts={hostLinkFieldOpts}
          hostTableId={hostTableId} />
      ))}
      {hostLinkFieldOpts && Object.values(sources).some(s => s?.hostLinkFieldId) && (
        <p className="text-xs text-fg-faint px-1">Preview values above are unscoped — the record scope applies when the tile renders on a record.</p>
      )}
      {fetchErr && <p className="text-xs text-red-400 px-1">{fetchErr}</p>}
      <button onClick={addSource} disabled={keys.length >= 8}
        className="w-full py-1.5 text-sm text-accent border border-dashed border-accent/60 rounded-lg hover:bg-accent-bg transition-colors disabled:opacity-40">
        + Add source ({keys.length}/8)
      </button>
      <div className="space-y-1">
        <label className="text-xs font-medium text-fg-muted uppercase tracking-wide">Formula</label>
        <div className="relative">
          <input
            value={ma.formula ?? ""}
            onChange={e => ch({ multiAgg: { ...ma, formula: e.target.value } })}
            placeholder="e.g. A + B - C - D"
            className="w-full text-sm px-3 py-2 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent font-mono pr-28" />
          {(() => {
            const raw = ma.formula ?? '';
            if (!raw.trim()) return null;
            const preview = evalFormula(raw, partials, keys);
            if (!preview) return null;
            if (preview.error) return (
              <span className="absolute right-2 top-1/2 -translate-y-1/2 text-xs font-mono text-red-400 pointer-events-none">
                not valid
              </span>
            );
            return (
              <span className="absolute right-2 top-1/2 -translate-y-1/2 text-xs font-mono text-fg-faint pointer-events-none">
                = {preview.value.toLocaleString(undefined, { maximumFractionDigits: 2 })}
              </span>
            );
          })()}
        </div>
        {keys.length > 0 && <p className="text-xs text-fg-faint">Variables: {keys.join(", ")}</p>}
      </div>
    </div>
  );
}
