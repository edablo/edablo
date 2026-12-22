// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/ImportParts.jsx -- two pieces of the import dialog's
// markup moved out of ExcelImportModal when T2440 pushed it past the size cap.
// Pure presentation: every value and every action comes from the modal.
import { ACCENT } from '../../constants';
import { Loader2 } from 'lucide-react';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN

/** Progress bar + Abort while the import job runs (T72-S3 / T1116 S4). */
export function ImportProgress({ progress, abortRequested, onAbort }) {
  return (
    <div className="py-6">
      <div className="flex items-center gap-2 text-sm text-fg-2 mb-3">
        <Loader2 size={16} className="animate-spin" style={{ color: ACCENT }} />
        Imported {progress.done} of {progress.total} rows…
      </div>
      <div className="h-2 rounded-full bg-surface-2 overflow-hidden">
        <div className="h-full rounded-full transition-all"
             style={{ width: `${progress.total ? Math.round((progress.done / progress.total) * 100) : 0}%`, background: ACCENT }} />
      </div>
      <div className="mt-4 flex items-center justify-between gap-3">
        <span className="text-xs text-fg-faint">Rows already imported stay; you can undo them afterwards.</span>
        <button onClick={onAbort} disabled={abortRequested}
                className="px-3 py-1.5 text-sm rounded-lg border border-line text-fg-2 hover:bg-surface-2 disabled:opacity-40 flex-shrink-0">
          {abortRequested ? 'Stopping after current batch…' : 'Abort import'}
        </button>
      </div>
    </div>
  );
}

/** Sheet / CSV separator / header row pickers + the rows-and-columns readout (T317). */
export function SourceControls({ sheets, sheet, onSheet, csvText, csvDelim, csvDetected, onCsvDelim, headerRow, onHeaderRow, inspection, inputCls }) {
  return (
    <div className="flex flex-wrap items-end gap-4">
      {sheets.length > 1 && (
        <label className="block">
          <span className="block text-xs font-medium text-fg-2 mb-1">Sheet</span>
          <Select density="inline" className="min-w-[180px]"
            value={sheet} onChange={onSheet}
            options={sheets.map(s => ({ value: s, label: s }))} />
        </label>
      )}
      {csvText != null && (
        <label className="block">
          <span className="block text-xs font-medium text-fg-2 mb-1">Separator</span>
          <select value={csvDelim} onChange={e => onCsvDelim(e.target.value)} className={inputCls} style={{ minWidth: 140 }}>
            <option value="auto">Auto ({csvDetected === '\t' ? 'Tab' : csvDetected})</option>
            <option value=",">Comma ,</option>
            <option value=";">Semicolon ;</option>
            <option value="tab">Tab</option>
            <option value="|">Pipe |</option>
          </select>
        </label>
      )}
      <label className="block">
        <span className="block text-xs font-medium text-fg-2 mb-1">Header row</span>
        <input type="number" min={1} value={headerRow}
               onChange={e => onHeaderRow(Math.max(1, parseInt(e.target.value, 10) || 1))}
               className={inputCls} style={{ width: 96 }} />
      </label>
      {inspection && (
        <div className="text-sm text-fg-faint pb-1.5">
          <span className="font-semibold" style={{ color: ACCENT }}>{inspection.dataRowCount}</span> data row{inspection.dataRowCount === 1 ? '' : 's'}
          {' · '}<span className="font-medium text-fg-2">{inspection.colCount}</span> column{inspection.colCount === 1 ? '' : 's'}
        </div>
      )}
    </div>
  );
}

/** Summary footer: one Undo for the whole run -- rows, overwritten values, and
 *  (T2440) the fields or the table the run created. */
export function UndoImport({ show, result, state, error, onUndo, onKeep }) {
  const nf = result?.structure?.fields?.length || 0;
  const label = result?.structure?.table
    ? `Undo import (delete table "${result.structure.table.name}")`
    : `Undo import (${[result?.createdIds?.length ? `delete ${result.createdIds.length}` : '', result?.undoable ? `restore ${result.undoable}` : '',
                       nf ? `remove ${nf} new field${nf === 1 ? '' : 's'}` : ''].filter(Boolean).join(', ')})`;
  // T2440: the table or the new fields changed after the import -- say what
  // would be lost and delete only on a second, explicit click.
  if (show && state === 'confirm') {
    return (
      <div className="mr-auto flex flex-wrap items-center gap-2 text-xs" data-import-undo-confirm>
        <span className="text-danger max-w-[420px]">{error}</span>
        <button onClick={() => onUndo(true)} data-import-undo-force
                className="px-3 py-1.5 text-sm rounded-lg border border-line text-danger hover:bg-danger-bg">Undo anyway</button>
        <button onClick={onKeep} className="px-3 py-1.5 text-sm rounded-lg border border-line text-fg-2 hover:bg-surface-2">Keep</button>
      </div>
    );
  }
  return (
    <>
      {show && (
        <button onClick={() => onUndo(false)} disabled={state === 'busy'} data-import-undo
                className="mr-auto px-3 py-1.5 text-sm rounded-lg border border-line text-danger hover:bg-danger-bg disabled:opacity-40">
          {state === 'busy' ? 'Undoing the import…' : label}
        </button>
      )}
      {state === 'error' && (
        <span className="self-center text-xs text-danger">Undo failed{error ? `: ${error}` : ' — try again'}</span>
      )}
    </>
  );
}
