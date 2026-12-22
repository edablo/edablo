// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/ComputedPanel.jsx — T81-S0: computed relation fields
// editor (count / rollup / lookup): through-link + target pickers, aggregation
// preset, the T9 free-form aggregation formula (+ AI assist) and the T9
// conditional filter over the linked table. Markup verbatim from the
// FieldEditorModal.jsx monolith; state stays in the orchestrator.
import Spinner from '../Spinner';
import SearchableSelect from '../SearchableSelect';
import FilterControl from '../FilterControl';
import { FieldTypeIcon, modelTypeToUidt } from '../../utils/fieldTypeIcon';
import { ACCENT } from '../../constants';
import { AlertTriangle, Sparkles } from 'lucide-react';
import RollupJoinOptions from './RollupJoinOptions';   // T709
import { lblCls, inputCls, selectCls, COMPUTED_TYPES, ROLLUP_FUNCTIONS, allowedRollupFns } from './catalog';

export default function ComputedPanel({
  type, isEdit, recomputeTouched, setRecomputeTouched,
  linkFields, throughFieldId, setThroughFieldId,
  targetFields, targetFieldId, setTargetFieldId,
  rollupFn, setRollupFn, allowedFns, rollupTargetDef,
  aggAdvanced, setAggAdvanced, aggFormula, setAggFormula,
  aggAiOpen, setAggAiOpen, aggAiDesc, setAggAiDesc, aggAiBusy, runAggAi, aggAiNote,
  crBroken, crFilter, setCrFilter, targetTableId, joinCfg, setJoinCfg, tableId,
}) {
  if (!COMPUTED_TYPES.has(type)) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {isEdit && recomputeTouched && (
        <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', background: 'var(--canvas)', border: '1px solid #fde68a', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
          <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />
          <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
            Changing the source recomputes every value in this column — this can take a moment on large tables.
          </span>
        </div>
      )}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Through link field</span>
        {linkFields === null ? (
          <div className="flex justify-center py-2"><Spinner /></div>
        ) : linkFields.length === 0 ? (
          <span className="text-2xs text-fg-faint">
            This table has no link fields. Add a "Link to table" field first — this field aggregates across one of them.
          </span>
        ) : (
          <SearchableSelect
            value={throughFieldId}
            onChange={v => { setThroughFieldId(v); setTargetFieldId(null); setJoinCfg(c => ({ ...c, sort: [] })); setRecomputeTouched(true); }}
            options={linkFields.map(f => ({ value: f.id, label: f.name, icon: <FieldTypeIcon uidt={modelTypeToUidt(f.type)} size={12} /> }))}
            placeholder="— pick a link field —"
            size="sm"
          />
        )}
      </div>

      {(type === 'rollup' || type === 'lookup') && throughFieldId && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Field to {type === 'lookup' ? 'look up' : 'roll up'}</span>
          {targetFields === null ? (
            <div className="flex justify-center py-2"><Spinner /></div>
          ) : targetFields.length === 0 ? (
            <span className="text-2xs text-fg-faint">No fields found in the linked table.</span>
          ) : (
            <SearchableSelect
              value={targetFieldId}
              onChange={v => {
                setTargetFieldId(v);
                setRecomputeTouched(true);
                const _td = (targetFields || []).find(f => f.id === v);
                if (_td && type === 'rollup' && !allowedRollupFns(_td.type, _td.result_type, _td.result_is_array).includes(rollupFn)) setRollupFn('count');
              }}
              options={targetFields.map(f => ({ value: f.id, label: f.name, icon: <FieldTypeIcon uidt={modelTypeToUidt(f.type)} size={12} /> }))}
              placeholder="— pick a field —"
              size="sm"
            />
          )}
        </div>
      )}

      {type === 'rollup' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Aggregation</span>
          <select value={rollupFn} onChange={e => { setRollupFn(e.target.value); setRecomputeTouched(true); }} className={selectCls}>
            {ROLLUP_FUNCTIONS.filter(fn => allowedFns.includes(fn.v))
              .map(fn => <option key={fn.v} value={fn.v}>{fn.l}</option>)}
          </select>
          {rollupTargetDef && allowedFns.length < ROLLUP_FUNCTIONS.length && (
            <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
              Only aggregations valid for this field type are shown.
            </span>
          )}
        </div>
      )}

      {type === 'rollup' && rollupFn === 'join' && aggFormula.trim() === '' && (
        <RollupJoinOptions tableId={tableId} fields={targetFields} value={joinCfg}
          onChange={v => { setJoinCfg(v); setRecomputeTouched(true); }} />
      )}

      {/* T9: free-form rollup aggregation — overrides the preset above.
          `values` is substituted with the (filtered) linked array. */}
      {type === 'rollup' && (
        (aggAdvanced || aggFormula.trim() !== '') ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className={lblCls}>Custom aggregation formula</span>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                <button type="button" onClick={() => setAggAiOpen(o => !o)}
                  className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 5, background: 'none', border: 'none', cursor: 'pointer', color: ACCENT, fontWeight: 600, padding: 0 }}>
                  <Sparkles size={14} /> AI assist
                </button>
                <button type="button" onClick={() => { setAggFormula(''); setAggAdvanced(false); setAggAiOpen(false); setRecomputeTouched(true); }}
                  className="text-xs" style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-muted)', fontWeight: 500, padding: 0 }}>
                  Use preset instead
                </button>
              </div>
            </div>
            <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
              Overrides the aggregation above. <code style={{ fontFamily: 'monospace' }}>values</code> = the (filtered) linked values. Baserow functions only — there is no ARRAYUNIQUE / CONCATENATE.
            </span>
            {aggAiOpen && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 7, background: 'var(--canvas)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
                <span className="text-2xs" style={{ color: 'var(--fg-muted)' }}>Describe the aggregation — e.g. "sum, then multiply by 1.23"</span>
                <div style={{ display: 'flex', gap: 7 }}>
                  <input value={aggAiDesc} autoFocus
                    onChange={e => setAggAiDesc(e.target.value)}
                    onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); runAggAi(); } else if (e.key === 'Escape') { e.stopPropagation(); setAggAiOpen(false); } }}
                    placeholder="join the values with a comma…" disabled={aggAiBusy}
                    className={inputCls} style={{ flex: 1 }} />
                  <button type="button" onClick={runAggAi} disabled={aggAiBusy || !aggAiDesc.trim()}
                    className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 5, background: ACCENT, color: 'var(--accent-fg)', border: 'none', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '0 12px', fontWeight: 600,
                             cursor: (aggAiBusy || !aggAiDesc.trim()) ? 'not-allowed' : 'pointer', opacity: (aggAiBusy || !aggAiDesc.trim()) ? 0.55 : 1, whiteSpace: 'nowrap' }}>
                    <Sparkles size={14} /> {aggAiBusy ? 'Generating…' : 'Generate'}
                  </button>
                </div>
              </div>
            )}
            {aggAiNote && (
              <span className="text-2xs" style={{ color: 'var(--fg-muted)', display: 'flex', gap: 5, alignItems: 'flex-start' }}>
                <Sparkles size={12} style={{ color: ACCENT, flexShrink: 0, marginTop: 1 }} />{aggAiNote}
              </span>
            )}
            <textarea value={aggFormula} rows={2} spellCheck={false}
              onChange={e => { setAggFormula(e.target.value); setRecomputeTouched(true); }}
              placeholder="sum(values)"
              className={inputCls + ' font-mono'} style={{ resize: 'vertical', minHeight: 38 }} />
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {['sum(values)', 'avg(values)', 'min(values)', 'max(values)', 'count(values)', "join(values, ', ')"].map(snip => (
                <button key={snip} type="button" onClick={() => { setAggFormula(snip); setRecomputeTouched(true); }}
                  className="text-2xs" style={{ background: 'var(--canvas)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '3px 8px', fontFamily: 'monospace', color: 'var(--fg-2)', cursor: 'pointer' }}>
                  {snip}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <button type="button" onClick={() => setAggAdvanced(true)}
            className="text-xs" style={{ alignSelf: 'flex-start', background: 'none', border: 'none', cursor: 'pointer', color: ACCENT, fontWeight: 600, padding: 0 }}>
            + Custom aggregation formula
          </button>
        )
      )}

      {/* T9: optional filter -> conditional rollup/count/lookup (a generated
          Baserow Formula field). Reuses the shared FilterControl
          (nested groups + AI assist) over the LINKED table's fields. */}
      {(type === 'rollup' || type === 'count' || type === 'lookup') && throughFieldId && targetTableId && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <span className={lblCls}>Filter records (optional)</span>
          <span className="text-2xs text-fg-faint">
            Only linked records that match are included. Adding a filter turns this into a computed formula field.
          </span>
          {crBroken && (crBroken.missingFields || []).length > 0 && (
            <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', background: 'var(--canvas)', border: '1px solid #fde68a', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
              <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />
              <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
                A field used here was deleted ({(crBroken.missingFields || []).join(', ')}). Fix it below and save to repair the field.
              </span>
            </div>
          )}
          <FilterControl tableId={targetTableId} value={crFilter} onChange={setCrFilter} formulaSafe />
        </div>
      )}
    </div>
  );
}
