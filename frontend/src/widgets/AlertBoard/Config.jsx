// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/AlertBoard/Config.jsx -- T1311: the rules of the alert board.
import { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { getBrTables, getBrFields } from '../../api/baserow';
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup } from '../../components/widgetConfig/PanelPrimitives';
import FilterControl from '../../components/FilterControl';
import { OPS } from './alertModel';

const inp = 'h-7 rounded-lg border border-line bg-surface px-2 text-xs text-fg focus:border-accent focus:outline-none';
const AGGS = [{ value: 'count_records', label: 'Count of rows' }, { value: 'sum', label: 'Sum of' }, { value: 'avg', label: 'Average of' }, { value: 'min', label: 'Minimum of' }, { value: 'max', label: 'Maximum of' }];
const SEVS = [{ value: 'red', label: 'Red — action' }, { value: 'amber', label: 'Amber — watch' }, { value: 'info', label: 'Info' }];
const NUMERIC = new Set(['Number', 'Decimal', 'Currency', 'Percent', 'Rating', 'Duration', 'Formula', 'Rollup', 'Count', 'AutoNumber']);
const newKey = () => 'r_' + Math.random().toString(36).slice(2, 8);

function RuleEditor({ rule, tables, onChange, onRemove }) {
  const [fields, setFields] = useState([]);
  useEffect(() => {
    if (!rule.tableId) { setFields([]); return; }
    let live = true;
    getBrFields(rule.tableId).then(r => { if (live) setFields(r?.fields ?? []); }).catch(() => { if (live) setFields([]); });
    return () => { live = false; };
  }, [rule.tableId]);
  const numOpts = [{ value: '', label: '— field —' }, ...fields.filter(f => NUMERIC.has(f.uidt)).map(f => ({ value: f.title, label: f.title }))];
  const needsField = (rule.aggregation || 'count_records') !== 'count_records';
  return (
    <div className="rounded-lg border border-line p-2 space-y-2">
      <div className="flex items-center gap-1.5">
        <input value={rule.label ?? ''} onChange={e => onChange({ label: e.target.value })} placeholder="What needs a reaction (label)" className={inp + ' flex-1'} />
        <Select density="inline" value={rule.severity ?? 'red'} onChange={v => onChange({ severity: v })} options={SEVS} />
        <button type="button" onClick={onRemove} title="Remove rule" className="rounded-lg p-1 text-fg-faint hover:text-danger"><Trash2 size={14} /></button>
      </div>
      <Select density="inline" className="w-full" value={rule.tableId ?? ''} onChange={v => onChange({ tableId: v, field: '', filters: null, listTable: undefined })} options={tables} />
      {rule.tableId && (<>
        <div className="flex items-center gap-1.5">
          <Select density="inline" value={rule.aggregation ?? 'count_records'} onChange={v => onChange({ aggregation: v })} options={AGGS} />
          {needsField && <Select density="inline" className="flex-1" value={rule.field ?? ''} onChange={v => onChange({ field: v })} options={numOpts} />}
        </div>
        <div className="flex items-center gap-1.5">
          <Select density="inline" value={rule.op ?? 'gt'} onChange={v => onChange({ op: v })} options={OPS} />
          <input type="number" value={rule.threshold ?? ''} onChange={e => onChange({ threshold: e.target.value === '' ? '' : Number(e.target.value) })} placeholder="Threshold" className={inp + ' w-28'} />
        </div>
        <div>
          <div className="text-2xs font-medium text-fg-faint uppercase tracking-wide mb-1">Which rows count</div>
          <FilterControl tableId={Number(rule.tableId)} value={rule.filters ?? null} onChange={v => onChange({ filters: v })} showToolbar={false} aiAssist={false} />
        </div>
        <input value={rule.quietLabel ?? ''} onChange={e => onChange({ quietLabel: e.target.value })} placeholder="Text when quiet (optional), e.g. Stock is fine" className={inp + ' w-full'} />
      </>)}
    </div>
  );
}

// T1777: the board's own appearance -- whether quiet rules are drawn and how
// often it re-checks -- left the Data chapter, which now holds the RULES alone.
// Each rule still carries its own table and filter (decision T1404), so Data is
// still "where the numbers come from"; this is how they are shown.
export function AlertBoardBoardCfg({ c, ch }) {
  return (
      <SetupGroup label="Board">
      <label className="flex items-start gap-2 text-xs text-fg-2 cursor-pointer">
        <input type="checkbox" checked={c.showQuiet !== false} onChange={e => ch({ showQuiet: e.target.checked })} className="mt-0.5" />
        <span><span className="font-medium text-fg">Show quiet rules too</span><span className="block text-2xs text-fg-faint">Greyed, under the firing ones -- so "nothing is wrong" is visible.</span></span>
      </label>
      <div className="flex items-center gap-2 text-xs text-fg-2">
        <span>Re-check every</span>
        <input type="number" min={15} value={c.refreshSec ?? 60} onChange={e => ch({ refreshSec: Math.max(15, Number(e.target.value) || 60) })} className={inp + ' w-20'} />
        <span>seconds (live changes re-check at once)</span>
      </div>
    </SetupGroup>
  );
}

export default function AlertBoardConfig({ c, ch }) {
  const [tables, setTables] = useState([{ value: '', label: '— table —' }]);
  useEffect(() => { getBrTables().then(r => setTables([{ value: '', label: '— table —' }, ...((r?.tables ?? r?.list ?? []).map(t => ({ value: String(t.id), label: t.title ?? t.id })))])).catch(() => {}); }, []);
  const rules = Array.isArray(c.rules) ? c.rules : [];
  const setRule = (k, patch) => ch({ rules: rules.map(r => r.key === k ? { ...r, ...patch } : r) });
  return (
    <div className="space-y-3">
      <SetupGroup label="Rules" help="alertBoard.rules" aux={<button type="button" onClick={() => ch({ rules: [...rules, { key: newKey(), label: '', tableId: '', aggregation: 'count_records', op: 'gt', threshold: 0, severity: 'red', filters: null }] })} className="inline-flex items-center gap-1 text-xs text-accent"><Plus size={12} />Add rule</button>}>
        {rules.length === 0 && <p className="text-2xs text-fg-faint">Overdue orders, stock below the minimum, SLA in the red: a table, a filter, a number and the threshold it must not cross.</p>}
        {rules.map(r => <RuleEditor key={r.key} rule={r} tables={tables} onChange={p => setRule(r.key, p)} onRemove={() => ch({ rules: rules.filter(x => x.key !== r.key) })} />)}
      </SetupGroup>
    </div>
  );
}
