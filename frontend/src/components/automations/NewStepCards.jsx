// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/NewStepCards.jsx — T1057.
// The step editors added after the first catalogue: create / update many rows,
// read a CSV file, start another automation. Same contract as StepCards: pure
// props-driven cards, the draft lives in the editor.
import { useEffect, useState } from 'react';
import { apiGet } from '../../api/client';
import { Select } from '../FieldPrimitives';
import { FormulaInput, labelCls } from './StepCards';

const SEPARATORS = [
  { value: ',', label: 'Comma' }, { value: ';', label: 'Semicolon' },
  { value: '\t', label: 'Tab' }, { value: '|', label: 'Pipe' },
];
const ENCODINGS = [
  { value: 'utf-8', label: 'UTF-8' }, { value: 'utf-8-sig', label: 'UTF-8 with BOM' },
  { value: 'latin-1', label: 'Latin-1' },
];

// Create / Update many rows. `rows` is one formula that gives a list; the quick
// pick fills it with an earlier step that returns one.
export function BatchRowsCard({ draft, set, tables, vars, listSources }) {
  const sources = Array.isArray(listSources) ? listSources : [];
  const current = draft.rows?.advanced ? String(draft.rows.text || '').trim() : '';
  const matched = sources.find(s => s.expr === current);
  const update = draft.subtype === 'update';
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>{update ? 'Table' : 'Create in table'}</label>
        <Select density="form" className="w-full" value={draft.tableId ?? ''}
          onChange={v => set({ ...draft, tableId: v || null })}
          options={[{ value: '', label: 'Select a table…' },
            ...tables.map(tb => ({ value: String(tb.id), label: tb.name }))]} />
      </div>
      <div>
        <label className={labelCls}>Rows</label>
        {sources.length > 0 && (
          <Select density="form" className="w-full mb-1.5" value={matched ? matched.expr : ''}
            onChange={v => { if (v) set({ ...draft, rows: { text: v, advanced: true } }); }}
            options={[{ value: '', label: current || draft.rows?.text ? 'Own list (below)' : 'Pick a list…' },
              ...sources.map(s => ({ value: s.expr, label: s.label }))]} />
        )}
        <FormulaInput textarea field={draft.rows} vars={vars}
          placeholder={update ? '[{"id": 12, "Status": "Done"}]' : '[{"Name": "First"}, {"Name": "Second"}]'}
          onChange={rows => set({ ...draft, rows })} />
      </div>
      <p className="text-2xs text-fg-faint">
        A list of rows. The names in it must be the field names of the table; an unknown name stops the run.
        {update && ' Every row needs its "id".'} At most 1000 rows at once.
      </p>
    </div>
  );
}

// Read a CSV file. The file comes only from a File field of an earlier step: the
// server refuses anything else (backend/automation_step_guard.py says why).
export function CsvCard({ draft, set, vars, fileSources }) {
  const files = Array.isArray(fileSources) ? fileSources : [];
  const fromFile = draft.inputType !== 'content';
  const file = draft.file === "''" ? '' : draft.file;
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>Read from</label>
        <Select density="form" className="w-full" value={fromFile ? 'file' : 'content'}
          onChange={inputType => set({ ...draft, inputType })}
          options={[{ value: 'file', label: 'A file' }, { value: 'content', label: 'Text' }]} />
      </div>
      {fromFile ? (
        <div>
          <label className={labelCls}>File</label>
          <Select density="form" className="w-full" value={file} disabled={!files.length && !file}
            onChange={v => set({ ...draft, file: v })}
            options={[{ value: '', label: files.length ? 'Select a File field…' : 'No earlier step has a File field' },
              ...files.map(f => ({ value: f.expr, label: f.label }))]} />
          <p className="text-2xs text-fg-faint mt-1">Reads the first file of the field.</p>
        </div>
      ) : (
        <div>
          <label className={labelCls}>CSV text</label>
          <FormulaInput textarea field={draft.csv} vars={vars} placeholder={'Name,Amount\nFirst,10'}
            onChange={csv => set({ ...draft, csv })} />
        </div>
      )}
      <div className="flex gap-2">
        <div className="flex-1">
          <label className={labelCls}>Separator</label>
          <Select density="form" className="w-full" value={draft.separator} options={SEPARATORS}
            onChange={separator => set({ ...draft, separator })} />
        </div>
        {fromFile && (
          <div className="flex-1">
            <label className={labelCls}>Encoding</label>
            <Select density="form" className="w-full" value={draft.encoding} options={ENCODINGS}
              onChange={encoding => set({ ...draft, encoding })} />
          </div>
        )}
      </div>
      <label className="flex items-center gap-2 text-sm text-fg-2">
        <input type="checkbox" checked={!!draft.header}
          onChange={e => set({ ...draft, header: e.target.checked })} />
        First line has the column names
      </label>
      <p className="text-2xs text-fg-faint">
        Gives a list for Create many rows, Update many rows or Iterate on items.
        {!draft.header && ' The columns are called column_1, column_2 and so on.'}
      </p>
    </div>
  );
}

const ON_DEMAND = new Set(['manual', 'periodic']);

// Start another automation of this workspace. Only a Manual or Periodic trigger can
// start on demand, and Baserow runs the PUBLISHED version of it.
export function StartWorkflowCard({ draft, set, workflowId }) {
  const [list, setList] = useState(null);      // null = loading
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    apiGet('/api/automations')
      .then(r => { if (alive) setList(Array.isArray(r?.automations) ? r.automations : []); })
      .catch(() => { if (alive) { setList([]); setFailed(true); } });
    return () => { alive = false; };
  }, []);
  const usable = (list || []).filter(a => String(a.id) !== String(workflowId) && ON_DEMAND.has(a.trigger?.type));
  const chosen = usable.find(a => String(a.id) === String(draft.workflowId));
  return (
    <div className="space-y-2.5">
      <div>
        <label className={labelCls}>Automation to start</label>
        <Select density="form" className="w-full" value={draft.workflowId ?? ''} settled={list != null && !failed}
          onChange={v => set({ ...draft, workflowId: v || null })}
          options={[{ value: '', label: list == null ? 'Loading…' : 'Select an automation…' },
            ...usable.map(a => ({ value: String(a.id), label: a.name + (a.state === 'live' ? '' : ' (not live)') }))]} />
      </div>
      {failed && <p className="text-2xs text-danger">Could not load the automations. Close the step and open it again.</p>}
      {chosen && chosen.state !== 'live' && (
        <p className="text-2xs text-danger">This automation is not live. Publish it first, or this step fails.</p>
      )}
      <p className="text-2xs text-fg-faint">
        Only automations with a Manual or Periodic trigger can be started. This one goes on without waiting for it.
      </p>
    </div>
  );
}
