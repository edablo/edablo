// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/LinkedRecordPicker.jsx — value picker for Links field filters
import { useState, useEffect, useRef } from 'react';
import SmartPortal from '../SmartPortal';
import { getBrLinkOptions } from '../../api/baserow';
import { Link2, Link2Off } from 'lucide-react';
import { Badge } from '../FieldDisplay';

// Link an existing record / unlink it. Same icon family as the T92 Link toolbar
// button (Link2) so every linking affordance reads consistently across surfaces.
const LinkIcon   = () => <Link2 size={12} strokeWidth={2} />;
const UnlinkIcon = () => <Link2Off size={12} strokeWidth={2} />;

// T111-S3b: `rowId` / `ctxValues` are the SOURCE-record context a dynamic
// picker filter (condition value = "field of this record" / "this record")
// resolves against on the server. rowId = saved host record; ctxValues =
// {field_<n>: value} snapshot of a record still being composed in a create form
// (no id yet), so the candidate list narrows live as the user fills the form.
// Both optional: a literal filter, or a caller that passes neither, behaves
// exactly as before.
// minH: outer height (px) of the chip box. Defaults to the historical 30 so the
// filter-bar usage is unchanged; the record-detail field widget passes the shared
// FIELD_CONTROL_MIN_H for the placement's value size, keeping an editable link box
// exactly as tall as the read-only one (and as every other control) at sizes above S.
export default function LinkedRecordPicker({ tableId, fieldId, value, onChange, sizeCls = 'text-xs', multi = true, rowId = null, ctxValues = null, minH = 30 }) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [options, setOptions] = useState([]);
  const [loading, setLoading] = useState(false);
  const wrapRef = useRef(null);
  const plusBtnRef = useRef(null);
  const inputRef = useRef(null);

  let selected = [];
  try { selected = JSON.parse(value || '[]'); } catch {}

  // Serialised so the effect re-runs when a referenced source field CHANGES
  // (live re-narrowing while the picker is open), not on every parent render.
  const ctxKey = ctxValues ? JSON.stringify(ctxValues) : '';

  useEffect(() => {
    if (!open || !tableId || !fieldId) return;
    setLoading(true);
    getBrLinkOptions(tableId, fieldId, search, {
      rowId,
      ctxValues: ctxKey ? JSON.parse(ctxKey) : null,
    })
      .then(r => setOptions(Array.isArray(r) ? r : []))
      .catch(() => setOptions([]))
      .finally(() => setLoading(false));
  }, [open, search, tableId, fieldId, rowId, ctxKey]);

  useEffect(() => {
    if (open && inputRef.current) inputRef.current.focus();
  }, [open]);



  function handlePlusClick() { setOpen(v => !v); }

  function add(opt) {
    if (selected.some(s => s.id === opt.id)) return;
    const next = multi
      ? [...selected, { id: opt.id, label: opt.label }]
      : [{ id: opt.id, label: opt.label }];
    onChange(JSON.stringify(next));
    if (!multi) setOpen(false);
  }

  function remove(id) {
    onChange(JSON.stringify(selected.filter(s => s.id !== id)));
  }

  const available = options.filter(o => !selected.some(s => s.id === o.id));

  return (
    <div className="relative flex-1 min-w-0" ref={wrapRef}>
      <div className="flex flex-wrap gap-1 items-center px-1.5 py-1 border border-line rounded-lg bg-surface" style={{ minHeight: minH }}>
        {selected.map(s => (
          <span key={s.id} className="inline-flex items-center gap-1">
            <Badge label={s.label} textCls={sizeCls} />
            <button onClick={() => remove(s.id)} className="shrink-0 text-fg-faint hover:text-red-400" title="Unlink record">
              <UnlinkIcon />
            </button>
          </span>
        ))}
        {(multi || selected.length === 0) && (
          <button
            ref={plusBtnRef}
            onClick={handlePlusClick}
            className="inline-flex items-center justify-center w-5 h-5 rounded-lg border border-accent bg-accent-tint/10 text-accent hover:bg-accent-tint/20 transition-colors shrink-0"
            title="Link record"
          >
            <LinkIcon />
          </button>
        )}
      </div>

      {open && (
        <SmartPortal anchor={plusBtnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div
            style={{ width: '256px' }}
            className="bg-popover border border-line rounded-xl shadow-menu"
            data-dropdown-keep="true"
          >
          <div className="p-2 border-b border-line">
            <input
              ref={inputRef}
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Search records..."
              type="text"
              className="w-full text-xs px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"
            />
          </div>
          <div className="max-h-44 overflow-y-auto">
            {loading && <p className="text-xs text-fg-faint px-3 py-2">Loading...</p>}
            {!loading && available.length === 0 && (
              <p className="text-xs text-fg-faint px-3 py-2">No records found</p>
            )}
            {!loading && available.map(opt => (
              <button
                key={opt.id}
                onClick={() => add(opt)}
                className="w-full text-left px-3 py-1.5 text-xs hover:bg-accent-bg hover:text-accent-strong transition-colors truncate block"
              >
                {opt.label}
              </button>
            ))}
          </div>
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
