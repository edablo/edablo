// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/rowStatus.js — "will this row survive the active dropdown
// filters?" factory (T216, S7 finish — extracted verbatim from TableGrid).
// The caller rebuilds it every render with a plain call (no memo), exactly like
// the old inline const, so the returned closure always sees the current
// dropdown values. Consumed by useRowOps at commit time (fresh-row status).
export function makeComputeRowStatus({
  userDropdownsEnabled,
  userDropdowns,
  dropdownValues,
  dataKeyRef,
  fieldTitlesRef,
}) {
  return (row) => {
    // Check if active user dropdown filters would remove this row
    if (userDropdownsEnabled !== false) {
      const _aDDs = (userDropdowns ?? []).filter(dd => {
        const c = dropdownValues[dd.id];
        if (!c || typeof c !== 'object' || Array.isArray(c) || c.disabled) return false;
        const noVal = ['empty','not_empty'].includes(c.condition);
        return noVal || (c.value ?? '') !== '';
      });
      if (_aDDs.length > 0) {
        const passes = _aDDs.every(dd => {
          const c = dropdownValues[dd.id]; const op = c.condition ?? 'equal'; const val = c.value ?? '';
          const rk = dataKeyRef.current[dd.fieldId] ?? fieldTitlesRef.current[dd.fieldId] ?? dd.fieldId;
          const raw = row[rk];
          const sv = raw == null ? '' : (Array.isArray(raw) ? raw.map(x => typeof x === 'object' ? (x.name ?? x.value ?? String(x)) : String(x)).join(',') : String(raw));
          if (op === 'empty') return sv === '' || sv === '—';
          if (op === 'not_empty') return sv !== '' && sv !== '—';
          if (op === 'equal') return sv === val;
          if (op === 'not_equal') return sv !== val;
          if (op === 'contains') return sv.toLowerCase().includes(val.toLowerCase());
          if (op === 'boolean') {
            // T885: a LOOKUP of a checkbox arrives as an array of wrapped
            // booleans, so the scalar probe read the array object and answered
            // "unchecked" for every row. Some-element-is-true matches what the
            // server-side filter actually does with this operator (T883).
            const t = Array.isArray(raw)
              ? raw.some(x => {
                  const e = (x && typeof x === 'object') ? x.value : x;
                  return e === true || e === 1 || String(e).toLowerCase() === 'true';
                })
              : (raw === true || raw === 1 || raw === 'true');
            return (val === 'true') === t;
          }
          return true;
        });
        if (!passes) return { status: 'filtered', msg: 'Row will be hidden by filter' };
      }
    }
    return { status: 'ok', msg: '' };
  };
}
