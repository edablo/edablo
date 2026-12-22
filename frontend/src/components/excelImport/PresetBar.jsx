// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/PresetBar.jsx — T72-S2
// Mapping-preset selector for the Import-from-Excel modal. Pick a saved preset
// (its header row + column->field mapping + decimal mode fill in, so the user
// only supplies the row range), save the current mapping as a named preset, or
// delete one. Save/delete are gated behind `canManage` (owner/designer) so the
// same bar can later appear on an interface table widget (S3) where a technician
// only USES presets. The server enforces the same gate independently.
import { ACCENT } from '../../constants';
import { useState, useRef, useEffect } from 'react';
import { Bookmark, BookmarkPlus, Trash2, Check, X, Loader2 } from 'lucide-react';
import { selectCls } from '../fieldDensity';


export default function PresetBar({
  presets = [],
  activeId = null,
  onSelect,
  onSave,
  onDelete,
  canSave = false,
  canManage = true,
  busy = false,
  loading = false,
}) {
  const [naming, setNaming] = useState(false);
  const [name, setName]     = useState('');
  const inputRef = useRef(null);

  useEffect(() => { if (naming) inputRef.current?.focus(); }, [naming]);
  // Close the name field whenever a save/delete finishes.
  useEffect(() => { if (!busy) { /* keep open on cancel only */ } }, [busy]);

  // Nothing to show: no saved presets AND the user can't make one.
  if (!presets.length && !canManage) return null;

  const active = presets.find(p => p.id === activeId) || null;

  const handleSelectChange = (e) => {
    const v = e.target.value;
    if (!v) { onSelect?.(null); return; }
    const p = presets.find(x => x.id === v);
    if (p) onSelect?.(p);
  };

  const submitName = () => {
    const n = name.trim();
    if (!n) return;
    onSave?.(n);
    setNaming(false);
    setName('');
  };

  return (
    <div className="flex items-center gap-2 flex-wrap rounded-lg bg-surface-2 border border-line px-3 py-2">
      <Bookmark size={14} className="text-fg-faint flex-shrink-0" />
      <span className="text-xs font-medium text-fg-2">Preset</span>

      {naming ? (
        <div className="flex items-center gap-1.5 flex-1 min-w-0">
          <input
            ref={inputRef}
            type="text"
            value={name}
            onChange={e => setName(e.target.value)}
            onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); submitName(); }
                              else if (e.key === 'Escape') { e.preventDefault(); setNaming(false); setName(''); } }}
            placeholder="e.g. BOM import v1"
            maxLength={100}
            className="flex-1 min-w-0 px-2 py-1 text-sm rounded-lg border border-line focus:border-accent outline-none"
          />
          <button
            onClick={submitName}
            disabled={!name.trim() || busy}
            className="px-2 py-1 text-xs rounded-lg text-accent-fg flex items-center gap-1 disabled:opacity-40"
            style={{ background: ACCENT }}
          >
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />} Save
          </button>
          <button
            onClick={() => { setNaming(false); setName(''); }}
            className="px-1.5 py-1 text-fg-faint hover:text-fg-2"
            title="Cancel"
          >
            <X size={14} />
          </button>
        </div>
      ) : (
        <>
          <select
            value={activeId || ''}
            onChange={handleSelectChange}
            disabled={loading || busy}
            className={selectCls('inline')}
            style={{ borderColor: active ? ACCENT : 'var(--line)', minWidth: 180 }}
          >
            <option value="">{loading ? 'Loading presets…' : 'Auto-map columns'}</option>
            {presets.map(p => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>

          {active && canManage && (
            <button
              onClick={() => onDelete?.(active.id)}
              disabled={busy}
              className="px-1.5 py-1 text-fg-faint hover:text-red-600 disabled:opacity-40"
              title={`Delete preset "${active.name}"`}
            >
              <Trash2 size={14} />
            </button>
          )}

          {canManage && (
            <button
              onClick={() => { setName(''); setNaming(true); }}
              disabled={!canSave || busy}
              className="ml-auto px-2 py-1 text-xs rounded-lg border border-line text-fg-2 hover:bg-surface flex items-center gap-1 disabled:opacity-40"
              title={canSave ? 'Save the current mapping as a preset' : 'Map at least one column first'}
            >
              <BookmarkPlus size={14} /> Save as preset
            </button>
          )}
        </>
      )}
    </div>
  );
}
