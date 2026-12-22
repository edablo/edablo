// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RowPickerPopover.jsx
// Shared row-picker popover: search + pick a single row from a table, showing
// its primary field as the label. Extracted from widgetConfig/ButtonsTab.jsx
// (originally built there for the "Test webhook (setup only)" sample-record
// picker) so any other feature needing "pick one row to test/preview against"
// reuses the SAME pattern instead of a from-scratch implementation — which is
// how a naive rebuild ends up with the row-cap and float()->str() ".0" label
// bugs this version already avoids.
//
// Index fetch mirrors the T99 link-picker pattern: ONE lightweight request for
// EVERY row in the table (id + primary field only, fields=field_<primaryId>,
// limit=0 = no server cap -- a fixed limit=50 was cutting off tables like
// Oferty that hold far more rows), then instant local search over that index.
// The FULL row (all fields) is fetched only for the one row actually picked,
// via getBrRecord, so the popover list itself stays cheap regardless of how
// many columns the table has.
//
// Rendered through SmartPortal (document.body, position:fixed, floating-ui
// autoUpdate) so it is NEVER clipped by a scrolling/overflow-hidden parent.
// Escape via useEscapeKey; click-outside via SmartPortal's own onClose.
import { useState, useEffect } from 'react';
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import { getBrFields, getBrTableData, getBrRecord } from '../api/baserow';
import { MenuSurface, MenuItem, MenuNote } from './MenuPrimitives';
import { inputCls } from './fieldDensity';
import { cellText } from '../utils/cellText';

export default function RowPickerPopover({
  anchorRef, tableId, onPick, onClose,
  noRowLabel = 'No record (send tableId only)',   // null/'' hides the "no row" option
  placement = 'bottom-end',
}) {
  useEscapeKey(onClose);
  const [rows, setRows]         = useState(null);
  const [primary, setPrimary]   = useState(null);
  const [q, setQ]               = useState('');
  const [fetching, setFetching] = useState(false);

  useEffect(() => {
    let alive = true;
    getBrFields(tableId).then((fres) => {
      if (!alive) return;
      const fields = fres?.fields || [];
      const pf = fields.find(f => f.primary) || fields[0] || null;
      setPrimary(pf ? pf.title : null);
      return getBrTableData(tableId, 0, pf ? pf.id : '');   // pf.id already comes prefixed "field_<n>" from getBrFields
    }).then((dres) => {
      if (!alive || !dres) return;
      setRows(Array.isArray(dres?.list) ? dres.list : []);
    }).catch(() => { if (alive) setRows([]); });
    return () => { alive = false; };
  }, [tableId]);

  // T1264: cellText, not a private object branch -- it read `.value` off an
  // ARRAY too, so a table whose primary is an array/lookup formula listed every
  // row as a bare `#id`.
  const label = (r) => cellText(primary ? r[primary] : null).trim() || `#${r.id}`;
  const filtered = (rows || []).filter(r => !q || label(r).toLowerCase().includes(q.toLowerCase()));

  const pick = async (r) => {
    if (!r) { onPick(null); return; }
    if (fetching) return;
    setFetching(true);
    try {
      const full = await getBrRecord(tableId, r.Id ?? r.id);
      const row = full || r;
      onPick(row, label(row));   // 2nd arg (formatted primary-field label) is optional -- callers that only need the row ignore it
    } catch {
      onPick(r, label(r));   // fall back to the index row (still id + primary) rather than blocking
    } finally {
      setFetching(false);
    }
  };

  return (
    <SmartPortal anchor={anchorRef} placement={placement} onClose={onClose} zIndex={10100}>
      <MenuSurface className="flex flex-col" style={{ width: 260, maxHeight: 288 }}>
        <div className="px-1.5 pb-1.5 border-b border-line flex-shrink-0">
          <input autoFocus value={q} onChange={e => setQ(e.target.value)} placeholder="Search records…"
            className={inputCls('inline', 'w-full')} />
        </div>
        <div className="overflow-y-auto py-1">
          {noRowLabel && (
            <MenuItem className="italic" onClick={() => pick(null)}>
              {noRowLabel}
            </MenuItem>
          )}
          {rows === null && <MenuNote>Loading…</MenuNote>}
          {rows !== null && filtered.length === 0 && <MenuNote>No records.</MenuNote>}
          {rows !== null && filtered.length > 0 && (
            <div className="px-3 py-1 text-2xs text-fg-faint">{filtered.length} of {rows.length} records</div>
          )}
          {filtered.map(r => (
            <MenuItem key={r.id} disabled={fetching} onClick={() => pick(r)}>
              {label(r)}
            </MenuItem>
          ))}
        </div>
      </MenuSurface>
    </SmartPortal>
  );
}
