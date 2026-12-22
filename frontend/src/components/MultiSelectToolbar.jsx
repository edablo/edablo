// SPDX-License-Identifier: AGPL-3.0-or-later
// components/MultiSelectToolbar.jsx
// T18 (canvas multi-select): floating action bar shown while 2+ widgets are
// multi-selected in edit mode. Owns the Delete/Backspace shortcut (with the
// same activeElement guard as the page-editor undo) and the delete-confirm
// modal. Selection state + the actual batch ops live in InterfacePage; this
// component is the presentation + confirmation surface.
import { useState, useEffect } from 'react';
import { Copy, Trash2, X, ClipboardCopy } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';

import { Z } from '../constants';   // T1598: the layer scale
export default function MultiSelectToolbar({ items = [], onDuplicate, onDelete, onDeselect, onCopyToClipboard }) {
  const [confirm, setConfirm] = useState(false);
  const [copied, setCopied] = useState(false);
  const count = items.length;

  // Delete / Backspace opens the confirm (never deletes outright). Ignored while
  // typing in a field -- identical guard to usePageEditor's undo handler.
  useEffect(() => {
    const onKey = (e) => {
      if (e.key !== 'Delete' && e.key !== 'Backspace') return;
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      e.preventDefault();
      setConfirm(true);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEscapeKey(() => setConfirm(false), confirm);

  if (count < 2) return null;

  const btn = 'flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-sm transition-colors';
  const divider = <div style={{ width: 1, alignSelf: 'stretch', background: 'var(--line)', margin: '0 4px' }} />;

  return (
    <>
      <div
        style={{ position: 'fixed', bottom: 24, left: '50%', transform: 'translateX(-50%)', zIndex: Z.panel }}
        className="flex items-center gap-1 px-2 py-1.5 rounded-xl border border-line bg-surface shadow-menu"
      >
        <span className="px-2 text-sm font-medium text-fg-2">{count} selected</span>
        {divider}
        {onCopyToClipboard && (
          <button onClick={() => { onCopyToClipboard(); setCopied(true); setTimeout(() => setCopied(false), 1500); }} className={btn + ' text-fg-2 hover:bg-canvas'}>
            <ClipboardCopy size={14} /> {copied ? 'Copied' : 'Copy'}
          </button>
        )}
        <button onClick={onDuplicate} className={btn + ' text-fg-2 hover:bg-canvas'}>
          <Copy size={14} /> Duplicate
        </button>
        <button onClick={() => setConfirm(true)} className={btn + ' text-red-500 hover:bg-danger-bg'}>
          <Trash2 size={14} /> Delete
        </button>
        {divider}
        <button onClick={onDeselect} className={btn + ' text-fg-muted hover:bg-canvas'}>
          <X size={14} /> Deselect all
        </button>
      </div>

      {confirm && (
        <div
          style={{ position: 'fixed', inset: 0, zIndex: Z.panel + 1, background: 'var(--backdrop)' }}
          className="flex items-center justify-center"
          onClick={() => setConfirm(false)}
        >
          <div onClick={(e) => e.stopPropagation()} className="w-80 max-w-overlay rounded-xl border border-line bg-surface p-5 shadow-menu">
            <h3 className="mb-1 text-base font-semibold text-fg">Delete {count} widgets?</h3>
            <p className="mb-3 text-xs text-fg-muted">This removes the selected widgets from this section. You can undo with Ctrl+Z.</p>
            <ul className="mb-4 max-h-40 space-y-0.5 overflow-y-auto text-sm text-fg-2">
              {items.map((it) => (
                <li key={it.id} className="flex items-center gap-2 truncate">
                  <span className="shrink-0 text-xs uppercase text-fg-faint">{it.type}</span>
                  <span className="truncate">{it.label}</span>
                </li>
              ))}
            </ul>
            <div className="flex justify-end gap-2">
              <button onClick={() => setConfirm(false)} className="rounded-lg border border-line px-3 py-1.5 text-sm text-fg-2 hover:bg-canvas">Cancel</button>
              <button onClick={() => { setConfirm(false); onDelete?.(); }} className="rounded-lg bg-red-500 px-3 py-1.5 text-sm text-white hover:bg-red-600">Delete</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
