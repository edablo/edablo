// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/UrlActionFields.jsx -- T1956: where an "Open URL" button
// takes its address from.
//   Fixed address   -- action.url (what every existing button has; the default)
//   From a field    -- action.urlFieldId: the record's own URL/text/formula value
//   Template        -- action.urlTemplate with {field_N} placeholders
//   Open at section -- action.urlSection: appended as ?section=<id>, so a link into
//                      the panel opens the target card at that section
// The address is resolved on the SERVER from the record the button sits on
// (backend/action_url.py); this screen only names WHAT to read. "From a field" and
// "Template" need a record, so they are offered only on a record surface (tableId).
import { useEffect, useState } from 'react';
import { F, FI, FS } from './PanelPrimitives';
import { getBrFields } from '../../api/baserow';

export default function UrlActionFields({ a, setAction, tableId }) {
  const src = a.urlSource || 'static';
  const [fields, setFields] = useState(null);
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFields([]); return undefined; }
    getBrFields(tableId)
      .then(r => { if (alive) setFields(Array.isArray(r) ? r : (r?.fields ?? r?.list ?? [])); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);
  const sources = [{ value: 'static', label: 'Fixed address' }]
    .concat(tableId ? [{ value: 'field', label: "From a field of this record" }, { value: 'template', label: 'Template with record fields' }] : []);
  const fieldOpts = [{ value: '', label: 'Choose a field…' }].concat((fields ?? []).map(f => ({ value: f.id, label: f.title || f.name || f.id })));
  return (
    <>
      <F label="Address">
        <FS value={src} onChange={(v) => setAction({ urlSource: v === 'static' ? undefined : v })} options={sources} />
      </F>
      {src === 'static' && (
        <F label="URL (opens in a new tab)">
          <FI value={a.url || ''} onChange={(v) => setAction({ url: v })} placeholder="https://example.com" />
        </F>
      )}
      {src === 'field' && (
        <F label="Field holding the address">
          <FS value={a.urlFieldId || ''} onChange={(v) => setAction({ urlFieldId: v || undefined })} options={fieldOpts} />
        </F>
      )}
      {src === 'template' && (
        <F label="Template ({field_N} = that field of this record)">
          <FI value={a.urlTemplate || ''} onChange={(v) => setAction({ urlTemplate: v })}
            placeholder="https://panel.example.com/panel/pg_x/r/857/{field_9085}/rl_default" />
        </F>
      )}
      {src !== 'static' && (
        <F label="Open the card at section (id, optional)">
          <FI value={a.urlSection || ''} onChange={(v) => setAction({ urlSection: v || undefined })} placeholder="sec_..." />
        </F>
      )}
      {src !== 'static' && (
        <p className="text-2xs text-fg-faint px-0.5">An address inside this panel opens in the same tab; any other site opens in a new one.</p>
      )}
    </>
  );
}
