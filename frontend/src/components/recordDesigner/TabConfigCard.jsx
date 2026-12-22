// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/TabConfigCard.jsx
// AUD-13 split: extracted 1:1 from RecordLayoutDesigner.jsx -- config card for a
// single tab of the tabs record-widget (linked field, label, display, visible
// fields, optional attachments panel).
import { useState, useEffect, useMemo } from 'react';
import { X, CheckSquare, Square } from 'lucide-react';
import { getBrFields } from '../../api/baserow';
import { F, FI, FS, Seg } from '../widgetConfig/PanelPrimitives';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { DISPLAY_OPTS, ATT_MODE_OPTS, ATT_POS_OPTS } from './constants';

function TabConfigCard({ index, tab, schemaMap, linkFieldOpts, onPatch, onRemove }) {
  const fieldId = tab?.fieldId ?? '';
  const display = tab?.display === 'table' ? 'table' : 'list';
  const visibleFields = Array.isArray(tab?.visibleFields) ? tab.visibleFields : [];
  const attachment = tab?.attachment && typeof tab.attachment === 'object' ? tab.attachment : null;
  const relatedTableId = schemaMap?.[fieldId]?.link_row_table_id ?? null;
  const [relFields, setRelFields] = useState([]);

  useEffect(() => {
    if (!relatedTableId) { setRelFields([]); return; }
    let alive = true;
    getBrFields(relatedTableId)
      .then(r => { if (alive) setRelFields(r?.fields ?? []); })
      .catch(() => { if (alive) setRelFields([]); });
    return () => { alive = false; };
  }, [relatedTableId]);

  const allIds = useMemo(() => relFields.map(f => f.id), [relFields]);
  const isOn = (id) => (visibleFields.length === 0 ? true : visibleFields.includes(id));
  const toggle = (id) => {
    const base = visibleFields.length ? visibleFields : allIds;
    const next = base.includes(id) ? base.filter(x => x !== id) : [...base, id];
    onPatch({ visibleFields: next.length === allIds.length ? [] : next });
  };
  const attFieldOpts = useMemo(
    () => [{ value: '', label: '- select attachment field -' },
      ...relFields.filter(f => f.uidt === 'Attachment').map(f => ({ value: f.id, label: f.title }))],
    [relFields]
  );

  // T1051 S3: no fill. A card is a BORDER, not a background -- bg-canvas on a
  // canvas panel was an invisible fill doing nothing.
  return (
    <div className="rounded-lg border border-line p-2 space-y-2">
      <div className="flex items-center gap-1.5">
        <span className="text-2xs font-semibold text-fg-faint uppercase tracking-wide flex-1">Tab {index + 1}</span>
        <button type="button" onClick={onRemove} title="Remove tab"
          className="shrink-0 w-4 h-4 flex items-center justify-center rounded-lg text-fg-faint hover:text-red-500"><X size={12} /></button>
      </div>
      <F label="Linked field"><FS value={fieldId} onChange={v => onPatch({ fieldId: v })} options={linkFieldOpts} /></F>
      <F label="Tab label"><FI value={tab?.label} onChange={v => onPatch({ label: v })} placeholder="Defaults to field name" /></F>
      <F label="Display"><Seg value={display} onChange={v => onPatch({ display: v })} options={DISPLAY_OPTS} /></F>
      {display === 'table' && (
        <F label="Visible fields">
          {!relatedTableId ? (
            <p className="text-2xs text-fg-faint italic px-0.5">Select a linked field first.</p>
          ) : relFields.length === 0 ? (
            <p className="text-2xs text-fg-faint italic px-0.5">No fields.</p>
          ) : (
            <div className="space-y-0.5 max-h-40 overflow-y-auto pr-1">
              {relFields.map(f => (
                <button key={f.id} type="button" onClick={() => toggle(f.id)}
                  className="w-full flex items-center gap-2 px-1.5 py-1 rounded-lg text-left hover:bg-surface">
                  {isOn(f.id)
                    ? <CheckSquare size={14} className="shrink-0 text-accent" />
                    : <Square size={14} className="shrink-0 text-fg-faint" />}
                  <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} className="shrink-0 text-fg-faint" />
                  <span className="min-w-0 flex-1 text-xs text-fg truncate">{f.title}</span>
                </button>
              ))}
            </div>
          )}
        </F>
      )}
      <button type="button"
        onClick={() => onPatch({ attachment: attachment ? null : { fieldId: '', mode: 'thumbnails', position: 'right' } })}
        className="w-full flex items-center gap-2 px-1.5 py-1 rounded-lg text-left hover:bg-surface">
        {attachment
          ? <CheckSquare size={14} className="shrink-0 text-accent" />
          : <Square size={14} className="shrink-0 text-fg-faint" />}
        <span className="min-w-0 flex-1 text-xs text-fg">Attachments panel</span>
      </button>
      {attachment && (
        <div className="pl-2 space-y-2 border-l-2 border-line">
          <F label="Attachment field"><FS value={attachment.fieldId} onChange={v => onPatch({ attachment: { ...attachment, fieldId: v } })} options={attFieldOpts} /></F>
          <F label="Mode"><Seg value={attachment.mode} onChange={v => onPatch({ attachment: { ...attachment, mode: v } })} options={ATT_MODE_OPTS} /></F>
          <F label="Position"><Seg value={attachment.position} onChange={v => onPatch({ attachment: { ...attachment, position: v } })} options={ATT_POS_OPTS} /></F>
        </div>
      )}
    </div>
  );
}

export default TabConfigCard;
