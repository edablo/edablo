// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ParentFieldPick.jsx -- T2742: which field of the parent record a
// form field starts from. A form does not know what it will be opened from, but it can only
// be a record this table links to, so the offer is the fields of those tables.
import { useEffect, useState } from 'react';
import { getBrFields, getBrTables } from '../../api/baserow';
import { canTakeFromParent } from '../../utils/parentLinks';
import { emptyOption, MiniSelect } from './PanelPrimitives';

export default function ParentFieldPick({ schemaMap, uidt, value, onChange }) {
  const [options, setOptions] = useState(null);
  const targets = [...new Set(Object.values(schemaMap || {}).map((f) => f?.link_row_table_id).filter((t) => t != null))].sort().join(',');
  useEffect(() => {
    let live = true;
    const ids = targets ? targets.split(',') : [];
    Promise.all([getBrTables(), ...ids.map((id) => getBrFields(id))]).then(([tables, ...found]) => {
      if (!live) return;
      const list = Array.isArray(tables) ? tables : (tables?.tables || tables?.list || []);
      const name = (id) => { const t = list.find((x) => String(x.id) === String(id)); return t?.title || t?.name || `Table ${id}`; };
      setOptions(ids.flatMap((id, i) => (found[i]?.fields ?? []).filter((f) => canTakeFromParent(f, uidt))
        .map((f) => ({ value: String(f.id), label: `${name(id)}: ${f.title}` }))));
    }).catch(() => { if (live) setOptions([]); });
    return () => { live = false; };
  }, [targets, uidt]);
  return (<>
    <MiniSelect value={value || ''} onChange={onChange} options={[emptyOption('(choose field)'), ...(options || [])]} disabled={!options?.length} settled={options != null} />
    <p className="text-xs text-fg-faint">{options && !options.length
      ? 'Needs a link field in this table to the table the form is opened from.'
      : 'Copied when the form opens from such a record, for example the usual order quantity of an article. People can change it. Empty when the form is opened on its own.'}</p>
  </>);
}
