// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/Config.jsx
// Type toggle: Count | Summary
// Summary mode: Field picker + Summary type filtered by field uidt (numeric/date/other)

import { GoalConfig } from './GoalBlock';   // T1527: goal chapter (config + its bar, one file)
import { CompareConfig, DATE_UIDTS as TIME_UIDTS } from './CompareBlock';  // T1527: comparison chapter (config + its delta)
import { SparkConfig } from './SparkBlock';      // T1527: sparkline chapter (config + its line)
import { useState, useEffect } from 'react';
import { AlertTriangle } from 'lucide-react';
import SearchableSelect from '../../components/SearchableSelect';
import MultiAggConfig from './MultiAggConfig';
import { getBrTables, getBrFields } from '../../api/baserow';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { baseGroupLabels } from '../../utils/tableGroups';  // T38-S4: tag table options by base
import { F, FS } from '../../components/widgetConfig/PanelPrimitives';
import { DECIMAL_OPTS_CFG, SEPARATOR_OPTS_CFG } from '../../components/widgetConfig/DisplayTabs';
import useConfigIntegrity from '../../hooks/useConfigIntegrity';
import { statTileGroups, aggregationForField } from './integrityRefs';

const NUMERIC_UIDTS = new Set(['Number', 'Currency', 'Decimal', 'Percent', 'Rating', 'Duration', 'AutoNumber', 'Year', 'Formula', 'Rollup', 'FormulaNumber']);
const DATE_UIDTS    = new Set(['Date', 'DateTime', 'FormulaDate']);

function fieldCat(uidt) {
  if (!uidt) return 'other';
  if (NUMERIC_UIDTS.has(uidt)) return 'numeric';
  if (DATE_UIDTS.has(uidt))    return 'date';
  return 'other';
}

const COMMON_AGGS = [
  { value: 'count_empty',    label: 'Empty' },
  { value: 'count_filled',   label: 'Filled' },
  { value: 'count_unique',   label: 'Unique' },
  { value: 'percent_empty',  label: 'Percent Empty' },
  { value: 'percent_filled', label: 'Percent Filled' },
  { value: 'percent_unique', label: 'Percent Unique' },
];

const NUMERIC_AGGS = [
  { value: 'sum',     label: 'Sum' },
  { value: 'avg',     label: 'Average' },
  { value: 'median',  label: 'Median' },
  { value: 'min',     label: 'Min' },
  { value: 'max',     label: 'Max' },
  { value: 'range',   label: 'Range' },
  { value: 'std_dev', label: 'Standard Deviation' },
  ...COMMON_AGGS,
];

const DATE_AGGS = [
  { value: 'earliest_date',     label: 'Earliest Date' },
  { value: 'latest_date',       label: 'Latest Date' },
  { value: 'date_range_days',   label: 'Date Range (days)' },
  { value: 'date_range_months', label: 'Date Range (months)' },
  ...COMMON_AGGS,
];

function aggOptions(cat) {
  if (cat === 'numeric') return NUMERIC_AGGS;
  if (cat === 'date')    return DATE_AGGS;
  return COMMON_AGGS;
}

// Shared "Number format" block (prefix/suffix/decimals/separator). Used by both
// the Count and Multi stat types — the renderer (index.jsx) honours these keys
// for every type, so the single source here keeps the two UIs in sync.
// T1777 S2: EXPORTED, because this block left the Data chapter for Display.
// Formatting is not "where the number comes from" -- it is how the number reads,
// and the panel's own rule (FieldWidgetDisplayCfg.jsx:411) says a field owns its
// format. This commit only MOVES the controls; making the aggregate inherit from
// the field, with an override, is T1779 and the maintainer's decision of 2026-09-19.
// T1779 (the maintainer, 2026-09-21 -- replacing his 2026-09-19 ruling, see below).
//
// The tile has inherited its format from the FIELD since T1357: effNumberFormat
// reads `config.decimals ?? fieldMeta.decimalPlaces` and index.jsx does the same
// for prefix/suffix. So an unset control already means "take it from the field",
// and TWO of the four said so -- decimals and separator offer "Auto (from
// field)" as a visible row. Prefix and suffix said nothing: their placeholders
// read "e.g. €" / "e.g. PLN", which invites typing rather than explaining that
// blank inherits. Four controls, one rule, two of them keeping it secret.
//
// ⚠ The earlier decision was ONE "Override format" toggle, default off. It was
// taken believing the inheritance had to be BUILT. It exists, and it is PER KEY
// -- today you can override just the separator and leave the rest to the field.
// A group toggle would have taken that away or added a fourth state beside the
// three that already work. The maintainer withdrew it once measured.
//
// ⚠ Deliberately NOT previewing the field's actual prefix here ("Auto — €").
// The panel's field meta comes from getBrFields; the renderer's `fieldMeta`
// comes from the aggregate RESPONSE (useStatValue). Two sources, and nothing
// proves they agree -- a preview built on the wrong one would state a value the
// tile will not use, which is worse than the generic word.
export function NumberFormatBlock({ c, ch }) {
  return (
    <div className="pt-2 border-t border-line space-y-2">
      <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">Number format</div>
      <F label="Format">
        <div className="flex gap-2">
          <div className="flex-1 space-y-1"><span className="text-xs text-fg-faint">Prefix</span>
            <input type="text" value={c.prefix??''} onChange={e=>ch({prefix:e.target.value||null})} placeholder="Auto (from field)"
              className="w-full text-sm px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"/>
          </div>
          <div className="flex-1 space-y-1"><span className="text-xs text-fg-faint">Suffix</span>
            <input type="text" value={c.suffix??''} onChange={e=>ch({suffix:e.target.value||null})} placeholder="Auto (from field)"
              className="w-full text-sm px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"/>
          </div>
        </div>
        <div className="flex gap-2 mt-2">
          {/* T1357: both selects used to display a hard default ('2', 'Space, comma')
              while the tile, with no key set, formats from the FIELD -- the panel
              stated one thing and the tile did another. Auto is now a row you can
              see and choose, and it is what an unset key shows. Same wording as the
              pivot metric editor, which had this right already. */}
          <div className="flex-1 space-y-1"><span className="text-xs text-fg-faint">Decimal places</span>
            <FS value={c.decimals ?? ''} onChange={v=>ch({decimals: v==='' ? null : Number(v)})}
                options={[{value:'',label:'Auto (from field)'},...DECIMAL_OPTS_CFG]}/>
          </div>
          <div className="flex-1 space-y-1"><span className="text-xs text-fg-faint">Separator</span>
            <FS value={c.separator ?? ''} onChange={v=>ch({separator: v===''? null : v})}
                options={[{value:'',label:'Auto (from field)'},...SEPARATOR_OPTS_CFG]}/>
          </div>
        </div>
      </F>
    </div>
  );
}


export default function StatTileConfig({ c, ch, lockedTableId = null, hideMulti = false, hostLinkFieldOpts = null, hostTableId = null }) {
  const [tables, setTables] = useState([]);
  const [fields, setFields] = useState([]);  // { value, label, uidt }
  // T1032: record-bound stat — the source table is LOCKED to the link target
  // (picked via the widget's link field), so the Table picker is hidden and
  // every field read goes against the locked table instead of c.tableId.
  const effTableId = lockedTableId ?? c.tableId;

  useEffect(() => {
    if (lockedTableId) return;   // locked source -> the tables list is never shown
    getBrTables()
      .then(r => {
        const raw = r?.tables ?? r?.list ?? [];
        const grp = baseGroupLabels(raw);   // T38-S4: {} unless tenant spans >1 base
        setTables(raw.map(t => ({ value: t.id, label: t.title ?? t.id, group: grp[t.id] })));
      })
      .catch(() => {});
  }, [lockedTableId]);

  useEffect(() => {
    if (!effTableId) { setFields([]); return; }
    getBrFields(effTableId)
      .then(r => setFields((r?.fields ?? []).map(f => ({ value: f.id, label: f.title, uidt: f.uidt, meta: f.meta ?? {}, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))))
      .catch(() => {});
  }, [effTableId]);

  const statType = c.multiAgg ? 'multi' : (!c.aggregation || c.aggregation === 'count_records') ? 'count' : 'summary';
  const selField = fields.find(f => f.value === (c.field ?? ''));
  const cat      = fieldCat(selField?.uidt);
  const opts     = aggOptions(cat);

  // T68 S3b: flag a dead summary field (deleted, or a type the chosen summary
  // can no longer use). Multi-source field tombstones live in MultiAggConfig.
  const integrityGroups = c.multiAgg ? [] : statTileGroups(c, { withFilters: false });
  const { issues: integrityIssues } = useConfigIntegrity({ groups: integrityGroups, enabled: true });
  const fieldIssue = c.field ? integrityIssues.find((i) => i.refId === 'summary:' + c.field) : null;

  function setType(t) {
    if (t === 'count') {
      ch({ aggregation: 'count_records', field: '', multiAgg: null });
    } else if (t === 'summary') {
      ch({ aggregation: aggOptions(fieldCat(selField?.uidt))[0]?.value ?? 'count_empty', multiAgg: null });
    } else {
      ch({ multiAgg: { sources: {}, formula: '' }, aggregation: 'count_records', field: '', filters: undefined });
    }
  }

  function handleFieldChange(title) {
    const f  = fields.find(fld => fld.value === title);
    const o  = aggOptions(fieldCat(f?.uidt));
    const agg = aggregationForField(c.field, c.aggregation, o);
    ch({ field: title, _fieldLabel: f?.label || null, ...(agg === c.aggregation ? {} : { aggregation: agg }) });
  }

  const tableOpts = [{ value: '', label: '— select table —' }, ...tables];
  const summaryFieldOpts = [{ value: '', label: '— select field —' }, ...fields.filter(f => fieldCat(f.uidt) !== 'other')];
  // T1527: the same `fields` the summary picker already loaded -- no second fetch.
  const timeFields = fields.filter(f => TIME_UIDTS.has(f.uidt));

  return (
    <>
      {!lockedTableId && (statType !== 'multi' ? (
        <F label="Table">
          <SearchableSelect
            value={c.tableId ?? ''}
            onChange={v => ch({ tableId: v, field: '', aggregation: 'count_records' })}
            options={tableOpts}
            placeholder="— select table —"
          />
        </F>
      ) : (
        <F label="Table">
          <p className="text-xs text-fg-faint italic px-1 py-2">Source table is selected per variable (A, B, C…)</p>
        </F>
      ))}

      <F label="Type" help="stat.type">
        <div className="flex gap-1.5">
          {[['count', 'Count'], ['summary', 'Summary'], ...(hideMulti ? [] : [['multi', 'Multi']])].map(([val, lbl]) => (
            <button key={val} onClick={() => setType(val)}
              className={'flex-1 py-1.5 text-sm font-medium rounded-lg border transition-colors '
                + (statType === val
                  ? 'bg-accent-tint/10 text-accent border-accent'
                  : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>
              {lbl}
            </button>
          ))}
        </div>
      </F>

      {statType === 'summary' && (
        <>
          <F label="Field">
            <SearchableSelect
              value={c.field ?? ''}
              onChange={handleFieldChange}
              options={summaryFieldOpts}
            />
          </F>
          {fieldIssue && (
            <div className="flex items-center gap-2 px-2 py-1.5 rounded-lg border border-amber-300 bg-amber-50">
              <AlertTriangle size={14} className="text-amber-600 shrink-0" />
              <div className="min-w-0 flex-1">
                <div className="text-xs text-amber-800 font-medium truncate">{fieldIssue.lastKnownLabel || c.field}</div>
                <div className="text-2xs text-amber-600 truncate">{fieldIssue.detail}</div>
              </div>
              <button onClick={() => ch({ field: '', _fieldLabel: null })} title="Clear" className="text-2xs text-amber-700 hover:text-red-500 underline shrink-0">Clear</button>
            </div>
          )}
          {c.field && (
            <F label="Summary type">
              <SearchableSelect
                value={c.aggregation ?? opts[0]?.value}
                onChange={v => ch({ aggregation: v })}
                options={opts}
              />
            </F>
          )}
        </>
      )}

      {/* T1777 S2: the Count type used to render the number-format block right
          here. With formatting moved to the Display chapter, Count has nothing
          of its own left in Data Source beyond the table and the filter -- the
          branch went with its only child rather than staying as an empty one. */}
      {statType === 'multi' && (
        <>
          <MultiAggConfig c={c} ch={ch} hostLinkFieldOpts={hostLinkFieldOpts} hostTableId={hostTableId} />
          </>
      )}

      {/* T1527: offered for BOTH stat types, because a goal is a property of the
          NUMBER, not of how it was computed -- a formula over several sources has
          a target as legitimately as a count does. */}
      <GoalConfig c={c} ch={ch} />
      {/* T1527, the maintainer's call: ONE date field for the tile, shared by the
          comparison and the sparkline. Rejected: a picker per chapter, which
          would let the delta compare on the order date while the line is drawn
          on the payment date. It sits ABOVE both chapters because it belongs to
          neither -- moving it inside one would make the other depend on a
          setting it does not own. Only rendered when there is a table to read
          fields from and a time-based chapter to serve. */}
      {!!effTableId && (
        <F label="Date field"
           hint={timeFields.length
             ? 'Used by the comparison and the sparkline.'
             : 'This table has no date field, so comparison and sparkline stay unavailable.'}>
          <FS
            value={c.dateField || c.comparison?.dateField || ''}
            onChange={(v) => {
              const f = timeFields.find(x => x.value === v);
              // uidt stored ALONGSIDE the id: without it the date operators are
              // not recognised as dates and no window is built at all.
              ch({ dateField: v, dateFieldUidt: f?.uidt || '' });
            }}
            options={[{ value: '', label: timeFields.length ? '— select field —' : 'No date field' },
                      ...timeFields.map(f => ({ value: f.value, label: f.label }))]}
          />
        </F>
      )}
      <CompareConfig c={c} ch={ch} />
      <SparkConfig c={c} ch={ch} />

    </>
  );
}
