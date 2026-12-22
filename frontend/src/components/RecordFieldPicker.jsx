// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordFieldPicker.jsx
// Search-first picker for the record-layout editor: type to find a table column
// (type-aware) and pick it; special record widgets live in a second group.
// Opened from the orange InsertZone +. Esc + click-outside close. Desktop only.

import { useState, useMemo, useRef, useEffect } from 'react';
import { collatorCompare } from '../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { Search, X, ClipboardPaste, Plus } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import IconDisplay from './IconDisplay';
import portal from '../utils/portal';
import { Z } from '../constants';

// T734: `onCreateField` (optional) adds a "Create field" row under the Columns
// group -- the picker stops being a dead end when the column you want does not
// exist yet. The row only OPENS the shared field editor; closing this picker and
// placing the resulting widget belong to the parent, so the picker stays dumb.
export default function RecordFieldPicker({ entries, onPick, onClose, onPaste = null, pasteLabel = 'Paste widget', onCreateField = null, embedded = false }) {
  useEscapeKey(onClose);
  // T1325: corner-resize, because a column NAME cannot be usefully clamped -- it is
  // arbitrarily long ("Zamowienia przychodzace Osoba odpowiedzialna") and the only
  // honest way to read it is a wider box. Descriptions take the other half of the
  // problem below (line-clamp-2). Centered box (translate(-50%,-50%)), so the hook's
  // default 2x delta is correct here.
  // minW tracks `w-80` = 320 DELIBERATELY: the hook's own default is 380, and a
  // minimum ABOVE the box's default width makes the first pointermove jump the box
  // 60px wider before the cursor has dragged anything.
  const { boxRef, sizeStyle, startResize } = useModalResize({ minW: 320, minH: 200 });
  const [q, setQ] = useState('');
  const inputRef = useRef(null);
  useEffect(() => { inputRef.current?.focus(); }, []);

  const { fields, widgets } = useMemo(() => {
    const fs = [], ws = [];
    Object.entries(entries || {}).forEach(([key, m]) => {
      (key.startsWith('f:') ? fs : ws).push({ key, ...m });
    });
    fs.sort((a, b) => collatorCompare(a.label, b.label));
    return { fields: fs, widgets: ws };
  }, [entries]);

  const ql = q.trim().toLowerCase();
  const match = (e) => !ql
    || (e.label || '').toLowerCase().includes(ql)
    || (e.description || '').toLowerCase().includes(ql);
  const fFields = fields.filter(match);
  const fWidgets = widgets.filter(match);
  const first = fFields[0] || fWidgets[0];

  const Row = (e) => (
    <button key={e.key} type="button" onClick={() => onPick(e.key)}
      className="w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg hover:bg-accent-bg text-left">
      <span className="shrink-0 w-7 h-7 rounded-lg bg-surface flex items-center justify-center text-fg-muted">
        <IconDisplay iconName={e.icon} size={14} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm text-fg truncate">{e.label}</span>
        {e.description && <span className="block text-2xs text-fg-faint line-clamp-2">{e.description}</span>}
      </span>
    </button>
  );

  // data-portal: this picker renders inside the embedded RecordLayoutDesigner,
  // which lives inside RecordLayoutModal's panel. The modal's click-away guard
  // closes the record on any mousedown it reads as "outside the panel"; the
  // backdrop here would otherwise be read that way and close the whole record
  // detail. Mirroring SmartPortal/FieldEditorModal's data-portal marker makes the
  // guard ignore clicks on this picker, so the backdrop dismisses ONLY the picker.
  // T2280: an EMBEDDED designer (multi-step form or record detail on a page) sits
  // inside a react-grid-layout tile, whose CSS transform makes `fixed` mean "inside
  // the tile" -- the list was cut off by the widget frame and its end could not be
  // reached. There it renders into <body>, above the record windows (Z.popover). The
  // floating designer keeps it in place: it centres on that (large) card on purpose.
  const ui = (
    <div data-portal="" className="fixed inset-0" style={{ zIndex: embedded ? Z.popover : 90 }}>
      <div className="absolute inset-0" onMouseDown={onClose} />
      <div ref={boxRef} style={sizeStyle}
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-80 max-h-[70vh] bg-popover border border-line rounded-2xl shadow-modal flex flex-col overflow-hidden">
        <div className="flex items-center gap-2 px-3 py-2 border-b border-line shrink-0">
          <Search size={14} className="text-fg-faint shrink-0" />
          <input ref={inputRef} value={q} onChange={e => setQ(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter' && first) onPick(first.key); }}
            placeholder="Search columns..."
            className="flex-1 bg-transparent text-sm text-fg placeholder:text-fg-faint outline-none" />
          <button onClick={onClose} className="shrink-0 text-fg-faint hover:text-fg-muted"><X size={14} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-1.5">
          {onPaste && (
            <>
              <p className="px-2 pt-1 pb-0.5 text-2xs font-semibold text-fg-faint uppercase tracking-wide">Clipboard</p>
              <button type="button" onClick={onPaste}
                className="w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg hover:bg-accent-bg text-left">
                <span className="shrink-0 w-7 h-7 rounded-lg bg-surface flex items-center justify-center text-accent">
                  <ClipboardPaste size={14} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-fg truncate">{pasteLabel}</span>
                  <span className="block text-2xs text-fg-faint line-clamp-2">Adds at the bottom of this section</span>
                </span>
              </button>
            </>
          )}
          {fFields.length > 0 && (
            <>
              <p className="px-2 pt-1 pb-0.5 text-2xs font-semibold text-fg-faint uppercase tracking-wide">Columns</p>
              {fFields.map(Row)}
            </>
          )}
          {fFields.length === 0 && fWidgets.length === 0 && (
            <p className="px-3 py-6 text-center text-xs text-fg-faint">No matches.</p>
          )}
          {onCreateField && (
            <>
              <div className="mx-2 my-1 border-t border-line" />
              <button type="button" onClick={onCreateField}
                className="w-full flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg hover:bg-accent-bg text-left">
                <span className="shrink-0 w-7 h-7 rounded-lg bg-surface flex items-center justify-center text-accent">
                  <Plus size={14} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-fg truncate">Create field</span>
                  <span className="block text-2xs text-fg-faint line-clamp-2">Adds a new column to this table</span>
                </span>
              </button>
            </>
          )}
          {fWidgets.length > 0 && (
            <>
              <p className="px-2 pt-2 pb-0.5 text-2xs font-semibold text-fg-faint uppercase tracking-wide">Widgets</p>
              {fWidgets.map(Row)}
            </>
          )}
        </div>
        <ResizeHandle onPointerDown={startResize} />
      </div>
    </div>
  );
  return embedded ? portal(ui) : ui;
}
