// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/AddColumnPicker.jsx
// Designer-only "+" popover at the end of the table header row: shows the
// fields hidden in THIS view and reveals the picked one, mirroring the WCP
// Columns section toggle (widgetColConfig.columns[id].visible). It is the
// missing counterpart of the header menu's "Show in this view" toggle --
// hiding a column was possible from the grid, un-hiding needed the panel.
//
// Zero new data path: the pick calls the same onColVisibilityChange the panel
// and the column popover already use. T781: the popover also carries a "New
// field" footer when the host wires onCreateField -- that runs the SAME create
// path as Raw Data's trailing `addFieldColumn` "+" (onAddFieldEnd ->
// FieldEditorModal), so one "+" now covers both "show one I hid" and "make a
// new one". TableGrid still mounts only one of the two "+" columns.
import { useRef, useState } from 'react';
import { Search, X, Plus } from 'lucide-react';
import SmartPortal from '../SmartPortal';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';

const SEARCH_THRESHOLD = 8;   // show the filter box only when the list is long

export default function AddColumnPicker({ anchor, fields = [], onPick, onCreateField = null, onClose }) {
  const [q, setQ] = useState('');
  const inputRef = useRef(null);
  const query = q.trim().toLowerCase();
  const shown = query ? fields.filter(f => (f.title || '').toLowerCase().includes(query)) : fields;

  // The popover stays open across picks so several columns can be revealed in
  // one go -- so the typed filter has to reset itself, otherwise the next name
  // has to be typed over the previous one ("meto" left behind matching nothing).
  const pick = (id) => {
    onPick?.(id);
    setQ('');
    inputRef.current?.focus();
  };

  return (
    <SmartPortal anchor={anchor} onClose={onClose} placement="bottom-end" zIndex={10100}>
      <div data-dropdown-keep
        style={{ background:'var(--surface)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                 boxShadow:'var(--shadow-menu)', padding:4, minWidth:230, maxWidth:300 }}>
        <p className="text-2xs" style={{ color:'var(--fg-faint)', padding:'4px 10px 2px', fontWeight:600, textTransform:'uppercase', letterSpacing:'0.05em' }}>
          Hidden columns
        </p>
        {fields.length > SEARCH_THRESHOLD && (
          <div style={{ position:'relative', padding:'2px 4px 4px' }}>
            <Search size={12} style={{ position:'absolute', left:10, top:'50%', transform:'translateY(-50%)', color:'var(--fg-faint)' }} />
            <input ref={inputRef} autoFocus value={q} onChange={e => setQ(e.target.value)} placeholder="Search fields..."
              className="text-xs" style={{ width:'100%', padding:'3px 22px 3px 22px', color:'var(--fg-2)',
                       background:'var(--canvas)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))', outline:'none' }} />
            {q && (
              <button onClick={() => setQ('')} title="Clear"
                style={{ position:'absolute', right:10, top:'50%', transform:'translateY(-50%)', border:'none', background:'transparent', lineHeight:0, cursor:'pointer', color:'var(--fg-faint)' }}>
                <X size={12} />
              </button>
            )}
          </div>
        )}
        <div style={{ maxHeight:280, overflowY:'auto' }}>
          {shown.length === 0 ? (
            <p className="text-xs" style={{ color:'var(--fg-faint)', fontStyle:'italic', padding:'6px 10px' }}>
              {fields.length === 0 ? 'All fields are already shown.' : 'No fields match.'}
            </p>
          ) : shown.map(f => (
            <button key={f.id}
              onClick={() => pick(f.id)}
              title={f.title}
              className="text-xs" style={{ width:'100%', display:'flex', alignItems:'center', gap:6, textAlign:'left',
                       borderRadius:'calc(8px * var(--radius-factor, 1))', padding:'6px 10px', border:'none',
                       background:'transparent', color:'var(--fg-2)', cursor:'pointer' }}
              onMouseEnter={e => { e.currentTarget.style.background = 'var(--surface-2)'; }}
              onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}>
              <FieldTypeIcon uidt={f.uidt} size={12} style={{ flexShrink:0, color:'var(--fg-faint)' }} />
              <span style={{ overflow:'hidden', textOverflow:'ellipsis', whiteSpace:'nowrap' }}>{f.title}</span>
            </button>
          ))}
        </div>
        {/* T781: second action on the same "+" -- create a brand new field in the
            source table, the counterpart of Raw Data's trailing "+" column. Only
            mounted when the host wired onCreateField (canEditSchema + a Baserow
            source), and deliberately OUTSIDE the scrolling list: with every field
            already shown the list is empty, and this is then the only way in. */}
        {onCreateField && (
          <>
            <div style={{ height:1, background:'var(--line)', margin:'4px 6px' }} />
            <button onClick={() => onCreateField()}
              title="Create a new field in this table"
              className="text-xs" style={{ width:'100%', display:'flex', alignItems:'center', gap:6, textAlign:'left',
                       borderRadius:'calc(8px * var(--radius-factor, 1))', padding:'6px 10px', border:'none',
                       background:'transparent', color:'var(--fg-2)', cursor:'pointer' }}
              onMouseEnter={e => { e.currentTarget.style.background = 'var(--surface-2)'; }}
              onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}>
              <Plus size={12} style={{ flexShrink:0, color:'var(--fg-faint)' }} />
              <span>New field</span>
            </button>
          </>
        )}
      </div>
    </SmartPortal>
  );
}
