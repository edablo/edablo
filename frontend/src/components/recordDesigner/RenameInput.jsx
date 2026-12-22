// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/RenameInput.jsx
// AUD-13 split: extracted 1:1 from RecordLayoutDesigner.jsx -- inline rename input
// (autofocus+select, commit on blur/Enter, cancel on Escape).
import { useState, useEffect, useRef } from 'react';

function RenameInput({ value, onCommit, onCancel }) {
  const [draft, setDraft] = useState(value || '');
  const ref = useRef(null);
  useEffect(() => { ref.current?.focus(); ref.current?.select(); }, []);
  return (
    <input ref={ref} value={draft} onChange={e => setDraft(e.target.value)}
      // T1051 (the maintainer 2026-08-17): an empty name commits. `draft.trim() || value`
      // wrote the OLD name back, so clearing a title looked like a save that
      // changed nothing -- the most confusing of the six shapes this rule had.
      // Escape still cancels, which is where "I changed my mind" belongs.
      onBlur={() => onCommit(draft.trim())}
      onKeyDown={e => {
        if (e.key === 'Enter') { e.preventDefault(); onCommit(draft.trim()); }
        if (e.key === 'Escape') { e.preventDefault(); onCancel(); }
      }}
      onClick={e => e.stopPropagation()}
      className="text-xs bg-surface border border-accent/60 rounded-lg px-1 py-0.5 outline-none min-w-0 w-full" />
  );
}

export default RenameInput;
