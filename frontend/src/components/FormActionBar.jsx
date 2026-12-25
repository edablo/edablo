// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FormActionBar.jsx
// ONE footer for every record FORM surface (T900): the submit button (label is
// per-form, default "Create") plus "Clear form", which restores the form's
// resolved default values.
//
// Two modes, one bar:
//   runtime  (RecordFormModal, non-design)  -- submit creates the record.
//   preview  (RecordLayoutDesigner, isForm) -- nothing is created; clicking the
//            submit button renames it inline (RenameInput, same pattern as the
//            layout rename), so the designer shows the end user's footer AND is
//            where its label is edited.
// There is deliberately no Cancel: closing a form is the header X (the maintainer,
// T900 -- both did exactly the same thing).

import { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import RenameInput from './recordDesigner/RenameInput';
import AlsoSetButton from './recordDesigner/AlsoSetButton';   // T2602
import { Select } from './FieldPrimitives';   // T968: metrics come from the shared density map

export const DEFAULT_SUBMIT_LABEL = 'Create';

export default function FormActionBar({
  submitLabel = '',
  onSubmit = null,
  onClear = null,
  busy = false,
  error = null,
  disabled = false,
  preview = false,
  onSubmitLabelChange = null,
  // T1071 (designer, forms only): the field this form MATCHES on instead of
  // always inserting. Empty = plain create, which is what every form did before
  // this ticket. Offered next to the submit label because both are the same
  // kind of setting -- what this form DOES on submit -- and the designer is
  // already looking here when deciding that.
  upsertKeyFieldId = '',
  onUpsertKeyChange = null,
  upsertKeyOptions = [],
  // T2602 (designer, forms only): fields of LINKED records this form sets on submit.
  alsoSet = null,
  onAlsoSetChange = null,
  tableId = null,
}) {
  const [renaming, setRenaming] = useState(false);
  const label = submitLabel || DEFAULT_SUBMIT_LABEL;
  const canRename = preview && typeof onSubmitLabelChange === 'function';
  const submitDead = !preview && (busy || disabled);

  return (
    <div className="flex items-center gap-2 px-5 py-3 border-t border-line shrink-0 bg-surface">
      <span className="flex-1 truncate text-xs text-red-500">{error || ''}</span>
      {preview && typeof onUpsertKeyChange === 'function' && (
        <label className="inline-flex items-center gap-1.5 shrink-0"
               title="On submit, look for an existing record with the same value in this field and UPDATE it instead of adding a new one. Leave off to always add.">
          <span className="text-2xs text-fg-faint">Match on</span>
          <Select density="inline" value={upsertKeyFieldId}
                  onChange={onUpsertKeyChange}   /* Select hands over the VALUE, not the event */
                  options={[{ value: '', label: 'Off — always add' },
                            ...upsertKeyOptions]} />
        </label>
      )}
      {preview && onAlsoSetChange && <AlsoSetButton value={alsoSet} onChange={onAlsoSetChange} tableId={tableId} />}
      <button type="button" onClick={onClear} disabled={busy || !onClear}
        title="Restore the form's default values"
        className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg text-fg-muted hover:bg-surface-2 disabled:opacity-50">
        <RotateCcw size={14} /> Clear form
      </button>
      {renaming ? (
        <div className="w-40 shrink-0">
          <RenameInput value={label}
            onCommit={(v) => { setRenaming(false); onSubmitLabelChange?.(v); }}
            onCancel={() => setRenaming(false)} />
        </div>
      ) : (
        <button type="button"
          onClick={canRename ? () => setRenaming(true) : (preview ? undefined : onSubmit)}
          disabled={submitDead}
          title={preview
            ? (canRename ? 'Click to rename this button' : 'Preview - submits when the form is live')
            : undefined}
          className={'px-3 py-1.5 text-xs rounded-lg font-medium ' + (submitDead
            ? 'bg-surface-2 text-fg-faint cursor-not-allowed'
            : 'bg-accent text-accent-fg hover:bg-accent-strong')}>
          {busy ? 'Creating...' : label}
        </button>
      )}
    </div>
  );
}
