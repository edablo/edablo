// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/SectionAlsoTablesCfg.jsx
// T2168: "what filters what" for a section's LINK dropdowns.
//
// A dropdown on a link field (to table P) filters the section's source table --
// and every other table in the section that has its own link to P. This block
// lists those tables per dropdown and says, for each, one of:
//   filtered by <field>   (picked here; picked FOR the designer when the table
//                          has exactly one link to P)
//   pick a field          (several links to P: nothing is filtered until one is
//                          chosen -- guessing between "Supplier" and "Carrier"
//                          would be a silent wrong answer)
//   no link to P          (cannot be filtered; the widget says so in Live)
// The choice is STORED on the dropdown (`alsoTables`), not worked out in the
// browser at runtime: the server can then tell the designer's mapping from a
// reader's own filter, and the cascade needs no schema of the other tables.
import { useContext, useEffect, useMemo, useState } from 'react';
import { getBrFields } from '../../api/baserow';
import { F, FS, SetupGroup } from './PanelPrimitives';
import { HelpTip } from '../../help/HelpText';
import { SectionTablesContext } from '../../context/SectionTablesContext';
import { isLinkDropdown, alsoTableState, autoAlsoTables, withAlsoField } from '../../utils/sectionLinkFilters';

const NOTE = 'text-2xs text-fg-faint leading-snug';

export default function SectionAlsoTablesCfg({ c, ch, tables = [] }) {
  const sectionTables = useContext(SectionTablesContext);
  const src = c.filterTableId == null ? '' : String(c.filterTableId);
  const linkDrops = useMemo(() => (c.userDropdowns ?? []).filter(isLinkDropdown), [c.userDropdowns]);
  // Keyed on the CONTENT: the host builds a fresh array on every render.
  const tablesKey = (sectionTables ?? []).join(',');
  const others = useMemo(() => (tablesKey ? tablesKey.split(',') : []).filter((t) => t !== src), [tablesKey, src]);
  const othersKey = others.join(',');
  const active = sectionTables !== null && !!src && linkDrops.length > 0 && others.length > 0;

  // Schemas: the source table (which table P each dropdown links to) and every
  // other table of the section (its link fields).
  const [schemas, setSchemas] = useState(null);
  useEffect(() => {
    if (!active) { setSchemas(null); return undefined; }
    let alive = true;
    const ids = [src, ...othersKey.split(',')];
    Promise.all(ids.map((tid) => getBrFields(tid).then((r) => r?.fields ?? []).catch(() => [])))
      .then((lists) => {
        if (!alive) return;
        const map = {};
        ids.forEach((tid, i) => { map[tid] = lists[i]; });
        setSchemas(map);
      });
    return () => { alive = false; };
  }, [active, src, othersKey]);

  // { dropId: { tableId: [{id,title}] } } -- link fields of each other table
  // that point at the SAME table the dropdown's own field points at.
  const candidates = useMemo(() => {
    if (!schemas) return null;
    const out = {};
    linkDrops.forEach((dd) => {
      const own = (schemas[src] ?? []).find((f) => String(f.id) === String(dd.fieldId));
      const target = own?.link_row_table_id ?? dd.linkRowTableId ?? null;
      const per = {};
      others.forEach((tid) => {
        per[tid] = target == null ? [] : (schemas[tid] ?? [])
          .filter((f) => f.link_row_table_id != null && String(f.link_row_table_id) === String(target))
          .map((f) => ({ id: f.id, title: f.title }));
      });
      out[dd.id] = per;
    });
    return out;
  }, [schemas, linkDrops, others, src]);

  // One link to P = picked for the designer. Written once: autoAlsoTables
  // returns null as soon as every such table has an entry, picked or off.
  useEffect(() => {
    if (!candidates) return;
    let changed = false;
    const next = (c.userDropdowns ?? []).map((dd) => {
      const auto = candidates[dd.id] ? autoAlsoTables(dd, candidates[dd.id]) : null;
      if (!auto) return dd;
      changed = true;
      return { ...dd, alsoTables: auto };
    });
    if (changed) ch({ userDropdowns: next });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [candidates]);

  const tableName = (tid) => tables.find((t) => String(t.value) === String(tid))?.label ?? ('Table ' + tid);
  const setField = (dd, tid, fieldId) => ch({
    userDropdowns: (c.userDropdowns ?? []).map((d) => (d.id === dd.id
      ? { ...d, alsoTables: withAlsoField(d, tid, fieldId) } : d)),
  });

  let body;
  if (sectionTables === null) {
    body = <p className={NOTE}>Section filters work on pages. On a record card a section does not filter its widgets.</p>;
  } else if (!src || linkDrops.length === 0) {
    body = <p className={NOTE}>Add a dropdown on a link field below. It can then filter the widgets of other tables that link to the same table.</p>;
  } else if (others.length === 0) {
    body = <p className={NOTE}>Every widget in this section reads the source table.</p>;
  } else if (!candidates) {
    body = <p className={NOTE}>Loading tables…</p>;
  } else {
    body = linkDrops.map((dd) => (
      <div key={dd.id} className="space-y-2" data-also-drop={dd.id}>
        <div className="text-xs font-medium text-fg-2">{dd.label || 'Dropdown'}</div>
        {others.map((tid) => {
          const fields = candidates[dd.id]?.[tid] ?? [];
          const st = alsoTableState(dd, tid, fields);
          const hint = st.state === 'filtered' ? 'Filtered by this field.'
            : st.state === 'off' ? 'Not filtered — switched off here.'
            : st.state === 'choose' ? 'Pick a field. Until then this table is not filtered.'
            : 'No link to the same table — not filtered.';
          return (
            <div key={tid} data-also-table={tid} data-also-state={st.state}>
              <F label={tableName(tid)} hint={hint}>
                {fields.length > 0 && (
                  <FS value={st.fieldId ?? ''} onChange={(v) => setField(dd, tid, v || null)}
                    options={[{ value: '', label: '— not filtered —' }, ...fields.map((f) => ({ value: f.id, label: f.title }))]} />
                )}
              </F>
            </div>
          );
        })}
      </div>
    ));
  }

  return (
    <SetupGroup label={<>Other tables in this section<HelpTip id="filters.sectionAlsoTables" /></>}>
      <div className={sectionTables === null ? 'opacity-50' : 'space-y-3'}>{body}</div>
    </SetupGroup>
  );
}
