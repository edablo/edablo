// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/MatchSection.jsx -- T2433
// "Rows that already exist": visible as soon as a file is loaded. T1166 showed
// its key picker only once a usable column was mapped, so on a fresh file (and
// with only a link or a select mapped) nothing said the import could update.
import { Select } from '../FieldPrimitives';
import { canBeKey, fieldUidt } from './coerce';
import { MATCH_MODES } from './matchRows';

const HINTS = {
  add:    'Every row in the file becomes a new record, so importing the same file twice doubles it.',
  upsert: 'A row whose value in this field already exists updates that record. The others are added.',
  update: 'A row whose value in this field already exists updates that record. The others are skipped.',
  create: 'Rows whose value in this field already exists are skipped. Existing records are not changed.',
};

export default function MatchSection({ mode, onMode, keyField, onKey, matchCase, onMatchCase, mappedFields }) {
  const candidates = mappedFields.filter(canBeKey);
  const matching = mode !== 'add';
  const key = candidates.find(f => f.field_key === keyField);
  return (
    <div className="space-y-1" data-import-match>
      <div className="flex items-center gap-2 flex-wrap">
        <span className="text-xs font-medium text-fg-2">Existing records</span>
        <Select density="inline" className="min-w-[200px]" value={mode} onChange={onMode} options={MATCH_MODES} />
        {matching && candidates.length > 0 && (
          <>
            <span className="text-xs font-medium text-fg-2">Match rows on</span>
            <Select density="inline" className="min-w-[180px]" value={keyField} onChange={onKey}
              options={[{ value: '', label: 'Choose a field…' },
                ...candidates.map(f => ({ value: f.field_key, label: f.name }))]} />
          </>
        )}
        {matching && key && fieldUidt(key) !== 'Number' && (
          <label className="flex items-center gap-1.5 text-xs text-fg-2 cursor-pointer"
                 title="On: ABC-1 and abc-1 are two different records. Off: they are the same record.">
            <input type="checkbox" checked={matchCase} onChange={e => onMatchCase(e.target.checked)} />
            Match case
          </label>
        )}
      </div>
      {matching && !keyField ? (
        <div className="text-xs text-warn leading-snug">
          {candidates.length > 0
            ? 'Choose the field that identifies a record, for example an article number.'
            : 'First join the column that identifies a record, for example an article number, to a text, number, '
              + 'email, URL or phone field. Links, select lists and dates cannot identify a record.'}
        </div>
      ) : (
        <div className="text-2xs text-fg-faint leading-snug">
          {HINTS[mode]}
          {matching && ' If the file repeats a value, or the table already holds it twice, you are told which one.'}
        </div>
      )}
    </div>
  );
}
