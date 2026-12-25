// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/AlsoSetFields.jsx -- T2602: "Also set in linked records".
// One editor for both hosts, a set-values button and a record form. The setting is
// {link field id: {field id: value}}; the values are edited by SetValuesFields, the
// same editor the button uses for its own record.
import { useEffect, useState } from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { F, FS } from './PanelPrimitives';
import SetValuesFields from './SetValuesFields';
import { getBrFields } from '../../api/baserow';

const isLink = (f) => f.uidt === 'LinkToAnotherRecord' && f.link_row_table_id;

export default function AlsoSetFields({ value, onChange, tableId }) {
  const [links, setLinks] = useState(null);
  useEffect(() => {
    let alive = true;
    getBrFields(tableId)
      .then((r) => { if (alive) setLinks((r?.fields ?? []).filter(isLink)); })
      .catch(() => { if (alive) setLinks([]); });
    return () => { alive = false; };
  }, [tableId]);

  const also = value && typeof value === 'object' ? value : {};
  const used = Object.keys(also);
  const byId = Object.fromEntries((links || []).map((f) => [String(f.id), f]));
  const free = (links || []).filter((f) => also[String(f.id)] === undefined);
  const drop = (id) => { const next = { ...also }; delete next[id]; onChange(next); };
  if (links && !links.length && !used.length) return null;   // nothing is linked from this table

  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-fg-2 px-0.5">Also set in linked records</p>
      {used.map((id) => (
        <div key={id} className="space-y-2 rounded-lg border border-line p-2">
          <div className="flex items-end gap-2">
            <div className="flex-1 min-w-0">
              <F label="Records linked in">
                <FS value={id} onChange={(v) => { if (v !== id) { const next = { ...also }; delete next[id]; onChange({ ...next, [v]: {} }); } }}
                  options={[...(byId[id] ? [byId[id]] : []), ...free].map((f) => ({ value: String(f.id), label: f.title }))} />
              </F>
            </div>
            <button type="button" onClick={() => drop(id)} title="Remove this link"
              className="mb-1.5 text-fg-faint hover:text-danger"><Trash2 size={14} /></button>
          </div>
          {byId[id] && (
            <SetValuesFields a={{ values: also[id] }} tableId={byId[id].link_row_table_id}
              setAction={({ values }) => onChange({ ...also, [id]: values })} />
          )}
        </div>
      ))}
      <button type="button" disabled={!free.length} onClick={() => onChange({ ...also, [String(free[0].id)]: {} })}
        className="flex items-center gap-1.5 text-xs font-medium text-accent hover:text-accent-strong disabled:opacity-50">
        <Plus size={14} /> Add linked record
      </button>
    </div>
  );
}
