// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/ImportSummary.jsx — T72 S1
// Post-import result: a one-line count, secondary tallies, and the lists of
// failed rows (server-rejected) and skipped cells (coercion errors — the row was
// still inserted without that field).
import { ACCENT } from '../../constants';
import { CheckCircle2, AlertTriangle, XCircle, MinusCircle } from 'lucide-react';


export default function ImportSummary({ result }) {
  if (!result) return null;
  const {
    inserted = 0, total = 0, failures = [], cellErrors = [],
    skippedEmpty = 0, warned = 0, updatedCount = 0,
    notWanted = 0, undoable = 0,   // T2433: left out by the chosen mode; updates undo can restore
  } = result;
  // T2605: "we do not know" and "never sent" are not "failed".
  const unknown = failures.filter(f => f.unknown).length;
  const notSent = failures.filter(f => f.notSent).length;
  const fail = failures.length - unknown - notSent;

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <CheckCircle2 size={18} style={{ color: ACCENT }} />
        <span className="text-sm text-fg">
          {/* T1166: an import that MATCHED rows overwrote records the file did not
              create, so the count has to say so on the first line. "Imported N"
              alone leaves the person unable to tell whether anything was replaced. */}
          {updatedCount > 0 ? (
            <>Added <span className="font-semibold">{inserted}</span> and updated{' '}
              <span className="font-semibold">{updatedCount}</span> of {total} row{total === 1 ? '' : 's'}.</>
          ) : (
            <>Imported <span className="font-semibold">{inserted}</span> of {total} row{total === 1 ? '' : 's'}.</>
          )}
        </span>
      </div>

      {/* T2440: structure the run made -- named, so an interrupted import never
          leaves fields nobody knows about. */}
      {(result.structure?.table || result.structure?.fields?.length > 0) && (
        <div className="text-xs text-fg-2" data-import-created>
          {result.structure.table
            ? <>Created the table <span className="font-semibold">{result.structure.table.name}</span> with {result.structure.fields.length} field{result.structure.fields.length === 1 ? '' : 's'}.</>
            : <>Created {result.structure.fields.length} field{result.structure.fields.length === 1 ? '' : 's'}: {result.structure.fields.map(f => f.name).join(', ')}.</>}
        </div>
      )}
      {unknown > 0 && (
        <div className="flex items-start gap-1.5 text-xs text-warn" data-import-unknown>
          <AlertTriangle size={14} className="flex-shrink-0 mt-px" />
          <span>The server did not confirm {unknown} row{unknown === 1 ? '' : 's'}. They may already be in the table, so check it before you import them again.
            {notSent > 0 && <> The import stopped there: {notSent} later row{notSent === 1 ? ' was' : 's were'} not sent.</>} Undo import does not remove unconfirmed rows.</span>
        </div>
      )}
      {result.aborted && (
        <div className="flex items-center gap-1.5 text-xs text-amber-600">
          <AlertTriangle size={14} /> Import was stopped early — rows past the abort point were not imported.
        </div>
      )}
      {result.undone && (
        <div className="flex items-center gap-1.5 text-xs text-fg-faint">
          <MinusCircle size={14} /> {result.structure?.table
            ? 'Undone: the new table was deleted.'
            : <>Undone: added rows were removed{undoable > 0 ? ' and updated records have their old values back' : ''}{result.structure?.fields?.length ? ', the new fields went to the trash (restorable for 72 hours)' : ''}.</>}
        </div>
      )}
      {updatedCount > undoable && (
        <div className="flex items-center gap-1.5 text-xs text-amber-600">
          <AlertTriangle size={14} /> Undo cannot restore {updatedCount - undoable} of the updated records — they keep the imported values.
        </div>
      )}

      <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-fg-faint">
        {fail > 0 && (
          <span className="flex items-center gap-1 text-red-600"><XCircle size={14} /> {fail} failed</span>
        )}
        {cellErrors.length > 0 && (
          <span className="flex items-center gap-1 text-amber-600"><AlertTriangle size={14} /> {cellErrors.length} cell{cellErrors.length === 1 ? '' : 's'} skipped</span>
        )}
        {warned > 0 && (
          <span className="flex items-center gap-1 text-amber-600"><AlertTriangle size={14} /> {warned} row{warned === 1 ? '' : 's'} flagged</span>
        )}
        {notWanted > 0 && (
          <span className="flex items-center gap-1"><MinusCircle size={14} /> {notWanted} skipped by your choice for existing records</span>
        )}
        {skippedEmpty > 0 && (
          <span className="flex items-center gap-1"><MinusCircle size={14} /> {skippedEmpty} empty skipped</span>
        )}
      </div>

      {failures.length > 0 && (
        <div>
          <div className="text-xs font-medium text-fg-2 mb-1">{unknown > 0 ? 'Rows to check' : 'Failed rows'}</div>
          <div className="rounded-lg border border-red-100 bg-red-50/50 divide-y divide-red-100 max-h-40 overflow-y-auto text-xs">
            {failures.slice(0, 100).map((f, i) => (
              <div key={i} className="px-3 py-1.5 flex gap-2">
                <span className="text-red-500 font-medium flex-shrink-0">row {f.sheetRow}</span>
                <span className="text-fg-2 min-w-0">{f.msg}</span>
              </div>
            ))}
            {failures.length > 100 && (
              <div className="px-3 py-1.5 text-fg-faint">…and {failures.length - 100} more</div>
            )}
          </div>
        </div>
      )}

      {cellErrors.length > 0 && (
        <div>
          <div className="text-xs font-medium text-fg-2 mb-1">Skipped cells <span className="font-normal text-fg-faint">(row kept, field left empty)</span></div>
          <div className="rounded-lg border border-amber-100 bg-amber-50/40 divide-y divide-amber-100 max-h-32 overflow-y-auto text-xs">
            {cellErrors.slice(0, 60).map((c, i) => (
              <div key={i} className="px-3 py-1 flex gap-2">
                <span className="text-amber-700 flex-shrink-0">row {c.sheetRow} · {c.field}</span>
                <span className="text-fg-2 min-w-0">{c.msg}</span>
              </div>
            ))}
            {cellErrors.length > 60 && (
              <div className="px-3 py-1 text-fg-faint">…and {cellErrors.length - 60} more</div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
