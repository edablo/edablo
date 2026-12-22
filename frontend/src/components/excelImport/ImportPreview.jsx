// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/ImportPreview.jsx — T72 S4
// Dry-run preview: a scrollable grid of the coerced rows the import WILL write —
// one column per mapped field, per-cell flags for hard errors (red) and soft
// warnings (amber). The user reviews before committing. Pure presentation; the
// columns/rows come from coerce.buildRows (with link fields already resolved).
import { ACCENT } from '../../constants';
import { CheckCircle2, AlertTriangle, XCircle } from 'lucide-react';

const MAX_PREVIEW_ROWS = 200;
const STATE_LABEL = { new: 'New', update: 'Update', skip: 'Skip' };   // T2433

export default function ImportPreview({ columns = [], rows = [], blankSkipped = 0, missingOptions = [], createFlags = {}, onToggleCreate = null, canCreate = false, states = null, creates = null }) {
  const shown      = rows.slice(0, MAX_PREVIEW_ROWS);
  const importable = rows.filter(r => !r.emptyPayload);
  const flagged    = importable.filter(r => r.issues?.some(x => x.hard)).length;
  // T1741: soft warnings were visible ONLY as an amber cell with the message in
  // a title attribute -- discoverable by hovering a cell you had no reason to
  // suspect. That is thin for a select whose option did not match, and too thin
  // for a date read by CONVENTION, where the whole point of the new Day format
  // control is that the person learns they need it. The count does not shout;
  // it gives the hover a reason to happen.
  const warned     = importable.filter(r => r.issues?.some(x => !x.hard)).length;
  const emptyRows  = rows.length - importable.length;
  const tally = { new: 0, update: 0, skip: 0 };
  if (states) for (const r of importable) tally[states.get(r.sheetRow) || 'new']++;

  return (
    <div className="space-y-3">
      {/* T2440: what Import will CREATE before it writes a row -- nothing exists yet. */}
      {creates && (creates.table || creates.fields.length > 0) && (
        <div className="text-xs text-fg-2 rounded-lg border border-line px-3 py-2" data-import-creates>
          {creates.table
            ? <>Import will create the table <span className="font-semibold">{creates.table}</span> with {creates.fields.length} field{creates.fields.length === 1 ? '' : 's'}: </>
            : <>Import will first create {creates.fields.length} field{creates.fields.length === 1 ? '' : 's'}: </>}
          <span className="text-fg-faint">{creates.fields.map(f => `${f.name} (${f.label})`).join(', ')}</span>
        </div>
      )}
      {/* summary */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
        <span className="flex items-center gap-1.5 text-fg">
          <CheckCircle2 size={14} style={{ color: ACCENT }} />
          {states ? (
            <span data-import-tally>
              <span className="font-semibold">{tally.new}</span> new · <span className="font-semibold">{tally.update}</span> to update
              {tally.skip > 0 && <> · <span className="font-semibold">{tally.skip}</span> skipped</>}
            </span>
          ) : (
            <><span className="font-semibold">{importable.length}</span> row{importable.length === 1 ? '' : 's'} ready to import</>
          )}
        </span>
        {flagged > 0 && (
          <span className="flex items-center gap-1 text-xs text-amber-600">
            <AlertTriangle size={14} /> {flagged} with skipped cells
          </span>
        )}
        {warned > 0 && (
          <span className="flex items-center gap-1 text-xs text-warn">
            <AlertTriangle size={14} /> {warned} with a warning — hover the amber cells
          </span>
        )}
        {emptyRows > 0 && (
          <span className="flex items-center gap-1 text-xs text-fg-faint">
            <XCircle size={14} /> {emptyRows} with nothing to import (skipped)
          </span>
        )}
        {blankSkipped > 0 && (
          <span className="text-xs text-fg-faint">{blankSkipped} blank skipped</span>
        )}
      </div>

      {canCreate && missingOptions.length > 0 && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/40 p-2.5 space-y-1.5">
          <div className="text-xs font-medium text-amber-800">Some values aren't options yet</div>
          {missingOptions.map(m => (
            <label key={m.fieldKey} className="flex items-start gap-2 text-xs cursor-pointer">
              <input type="checkbox" className="mt-0.5 flex-shrink-0" checked={!!createFlags[m.fieldKey]}
                     onChange={() => onToggleCreate?.(m.fieldKey)} />
              <span className="min-w-0">
                <span className="text-fg-2 font-medium">{m.name}</span>
                <span className="text-fg-faint"> — create {m.values.length} option{m.values.length === 1 ? '' : 's'}: </span>
                <span className="text-fg-2">{m.values.slice(0, 12).join(', ')}{m.values.length > 12 ? `, +${m.values.length - 12} more` : ''}</span>
              </span>
            </label>
          ))}
          <div className="text-2xs text-amber-700/80">Unchecked → these values are skipped (the cell is left empty).</div>
        </div>
      )}

      {columns.length === 0 ? (
        <div className="text-sm text-fg-faint">No columns mapped.</div>
      ) : (
        <div className="rounded-lg border border-line overflow-auto" style={{ maxHeight: 'calc(340px + var(--import-grow, 0px))' }}>
          <table className="text-xs border-collapse w-full">
            <thead className="sticky top-0 z-10">
              <tr>
                <th className="px-2 py-1.5 text-left font-medium text-fg-faint border-b border-line sticky left-0 bg-surface-2 z-20">Row</th>
                {states && <th className="px-2 py-1.5 text-left font-medium text-fg-2 border-b border-line bg-surface-2">Action</th>}
                {columns.map(c => (
                  <th key={c.fieldKey} className="px-2 py-1.5 text-left font-medium text-fg-2 border-b border-line bg-surface-2 whitespace-nowrap">
                    {c.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {shown.map(r => (
                <tr key={r.sheetRow} className={r.emptyPayload || states?.get(r.sheetRow) === 'skip' ? 'opacity-50' : ''}>
                  <td className="px-2 py-1 text-fg-faint border-b border-line sticky left-0 bg-surface">{r.sheetRow}</td>
                  {states && <td className="px-2 py-1 text-fg-2 border-b border-line whitespace-nowrap">{STATE_LABEL[states.get(r.sheetRow)] || '—'}</td>}
                  {columns.map(c => {
                    const cell = r.cells?.[c.fieldKey] || {};
                    const cls = cell.error ? 'bg-red-50 text-red-700'
                              : cell.warn ? 'text-amber-700' : 'text-fg-2';
                    const title = cell.error || cell.warn || undefined;
                    return (
                      <td key={c.fieldKey} title={title}
                          className={`px-2 py-1 border-b border-line max-w-[220px] truncate ${cls}`}>
                        {cell.error
                          ? <span className="inline-flex items-center gap-1"><AlertTriangle size={12} className="flex-shrink-0" />{cell.display || String(cell.raw ?? '')}</span>
                          : (cell.display !== '' ? cell.display : <span className="text-fg-faint">—</span>)}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {rows.length > MAX_PREVIEW_ROWS && (
        <div className="text-xs text-fg-faint">Showing first {MAX_PREVIEW_ROWS} of {rows.length} rows.</div>
      )}
    </div>
  );
}
