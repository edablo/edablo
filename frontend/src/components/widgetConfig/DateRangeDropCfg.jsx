// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/DateRangeDropCfg.jsx -- T2036.
//
// A date dropdown can stand for a PERIOD: records carry a start (the dropdown's own
// field) and an end, and one picked day keeps the records whose [start, end] covers
// it (FilterControl/utils.js dateRangeConditions, used by every dropdown consumer).
// Until now the two keys were written only by script (wingtip "Dzien dostawy");
// this is the designer's way in. Writes exactly the keys the runtime reads:
//   rangeEndFieldId / rangeEndFieldUidt  -- the end-date field (absent = plain dropdown)
//   workdaysOnly                         -- a Saturday/Sunday pick matches nothing
// Clearing the end field removes all three, so an untouched dropdown keeps its shape.
export const RANGE_DATE_UIDT = new Set(['Date', 'DateTime', 'FormulaDate']);

export default function DateRangeDropCfg({ drop, dateCols, onChange }) {
  if (!RANGE_DATE_UIDT.has(drop.fieldUidt ?? '')) return null;
  const ends = (dateCols ?? []).filter((c) => c.id !== drop.fieldId);
  const endId = drop.rangeEndFieldId ?? '';
  const setEnd = (id) => {
    const col = ends.find((c) => String(c.id) === String(id));
    onChange(col
      ? { rangeEndFieldId: col.id, rangeEndFieldUidt: col.uidt || undefined }
      : { rangeEndFieldId: undefined, rangeEndFieldUidt: undefined, workdaysOnly: undefined });
  };
  return (
    <div className="mb-3 space-y-1.5" data-date-range-cfg="1">
      <p className="text-xs text-fg-faint">Covers a period (one picked day):</p>
      <div className="flex items-center gap-2">
        <span className="text-xs text-fg-2 shrink-0">Ends at</span>
        <select value={endId} onChange={(e) => setEnd(e.target.value)} aria-label="End date field"
          className="flex-1 min-w-0 text-xs bg-surface border border-line rounded-lg px-2 py-1 text-fg">
          <option value="">— not a period (plain date filter) —</option>
          {ends.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </select>
      </div>
      {endId && (
        <label className="flex items-center gap-2 text-xs text-fg-2 cursor-pointer">
          <input type="checkbox" checked={!!drop.workdaysOnly}
            onChange={(e) => onChange({ workdaysOnly: e.target.checked ? true : undefined })} />
          Workdays only (a Saturday or Sunday shows nothing)
        </label>
      )}
      {endId && (
        <p className="text-2xs text-fg-faint leading-snug">
          Keeps records where {drop.label || 'start'} is on or before the picked day and the end date is on or after it.
        </p>
      )}
    </div>
  );
}
