// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateMappingForm.jsx — T1542 / T2294: map a PAGE
// template onto the tenant's own tables.
//
// This is the second step of the old TemplatePickerModal, moved into the
// gallery unchanged in what it guards. The maintainer, 2026-09-08: "a silent template
// that attaches itself to the wrong table is worse than an empty page" — a
// layout pointed at a table with no status field does not fail, it renders
// empty, and the owner concludes the panel does not work.
//
// WHO DECIDES WHAT IS VALID: the SERVER. The field dropdowns pre-filter to the
// required Baserow type, which is a convenience so the reader is not offered
// twenty fields when three can work — but it is not the gate. Apply always asks
// the server, and its refusal (422 {problems:[...]}) is rendered verbatim,
// because it names the requirement in the template's own words. A client-side
// filter that quietly hid the mismatch would leave the person unable to see WHY
// their table is unsuitable.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { AlertCircle } from 'lucide-react';
import { applyTemplate } from '../../api/system';
import { getBrTables, getBrFields } from '../../api/baserow';
// T1740: the template declares a Baserow MODEL name ('singleselectfield'); the
// schema endpoint answers a uidt ('SingleSelect'). One map already exists for
// exactly this translation -- a second one here would be the copy that drifts.
import { modelTypeToUidt } from '../../utils/fieldTypeIcon';

const SELECT_CLS = 'mt-1 w-full rounded-lg border border-line bg-surface px-2 py-1.5 text-sm text-fg disabled:opacity-50';

export default function TemplateMappingForm({ template, onApplied }) {
  const { t, i18n } = useTranslation('templates');
  const lang = (i18n.resolvedLanguage || i18n.language || 'en').slice(0, 2);
  const [tables, setTables] = useState(null);        // null = still asking
  const [fields, setFields] = useState({});          // tableId -> [{id,title,uidt}]
  const [mapping, setMapping] = useState({ tables: {}, fields: {} });
  const [problems, setProblems] = useState([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    // ⚠ `r.tables`, not `r.list || r`: the endpoint answers {tables:[...]}, and
    // the old expression fell through to the OBJECT, whose `.map` is not a
    // function -- the mapping step crashed the page on every tenant (T1740).
    // A failed lookup ends as [] too: "could not ask" must also stop the spinner.
    getBrTables().then(r => { if (live) setTables(r?.tables || []); })
                 .catch(() => { if (live) setTables([]); });
    return () => { live = false; };
  }, []);

  const loadFields = (tableId) => {
    if (!tableId || fields[tableId]) return;
    getBrFields(tableId)
      .then(r => setFields(f => ({ ...f, [tableId]: (r?.fields || []) })))
      .catch(() => setFields(f => ({ ...f, [tableId]: [] })));
  };
  const pickTable = (key, tableId) => {
    setProblems([]);
    setMapping(m => ({ ...m, tables: { ...m.tables, [key]: tableId } }));
    loadFields(tableId);
  };
  // T1740: the schema endpoint answers ids as "field_15459"; the SERVER wants the
  // bare number (router_templates does int(fid) -- the prefixed form raises, and
  // the refusal arrives as a 500 instead of the named 422 this form renders).
  const pickField = (key, fieldId) => {
    setProblems([]);
    const bare = String(fieldId || '').replace(/^field_/, '');
    setMapping(m => ({ ...m, fields: { ...m.fields, [key]: bare } }));
  };

  const reqs = template?.requires || [];
  const tableReqs = reqs.filter(r => r.kind === 'table');
  const fieldReqs = reqs.filter(r => r.kind !== 'table');
  const ready = tableReqs.every(r => mapping.tables[r.key]) && fieldReqs.every(r => mapping.fields[r.key]);

  const apply = async () => {
    setBusy(true); setProblems([]);
    try {
      const res = await applyTemplate(template.id, mapping, lang);
      onApplied({ pageId: res.pageId, label: template.label, menu: res.menu || null });
    } catch (e) {
      const p = e?.body?.detail?.problems || e?.detail?.problems;
      setProblems(Array.isArray(p) && p.length ? p : [e?.message || t('map.failed')]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3" data-template-mapping={template.id}>
      <p className="text-xs text-fg-faint">{t('map.intro')}</p>
      {tableReqs.map(r => (
        <label key={r.key} className="block">
          <span className="text-xs text-fg-2">{r.label}</span>
          <select value={mapping.tables[r.key] || ''} onChange={e => pickTable(r.key, e.target.value)}
            data-map-table={r.key} className={SELECT_CLS}>
            <option value="">{tables === null ? t('map.loadingTables') : t('map.pickTable')}</option>
            {/* `title`, not `name`: that is the key the endpoint answers with (T1740). */}
            {(tables || []).map(tb => <option key={tb.id} value={tb.id}>{tb.title}</option>)}
          </select>
        </label>
      ))}
      {fieldReqs.map(r => {
        const host = mapping.tables[r.table || 'main'];
        const all = fields[host] || [];
        // Convenience filter only -- see the header. The server decides.
        const wants = (r.fieldTypeAnyOf || (r.fieldType ? [r.fieldType] : [])).map(modelTypeToUidt);
        const fit = wants.length ? all.filter(f => wants.includes(f.uidt || f.type)) : all;
        return (
          <label key={r.key} className="block">
            <span className="text-xs text-fg-2">{r.label}</span>
            <select value={mapping.fields[r.key] ? `field_${mapping.fields[r.key]}` : ''}
              onChange={e => pickField(r.key, e.target.value)} disabled={!host}
              data-map-field={r.key} className={SELECT_CLS}>
              <option value="">{host ? t('map.pickField') : t('map.pickTableFirst')}</option>
              {fit.map(f => <option key={f.id} value={f.id}>{f.title}</option>)}
            </select>
            {host && fields[host] && fit.length === 0 && (
              <span className="text-xs text-danger mt-1 block">{t('map.noMatch')}</span>
            )}
          </label>
        );
      })}

      {problems.length > 0 && (
        <div className="rounded-xl border border-danger/40 bg-danger/5 p-3 space-y-1" data-map-problems="1">
          <div className="flex items-center gap-2 text-xs font-medium text-danger">
            <AlertCircle size={14} /> {t('map.refused')}
          </div>
          {problems.map((p, i) => <div key={i} className="text-xs text-fg-2">• {p}</div>)}
        </div>
      )}

      <div className="flex justify-end">
        <button onClick={apply} disabled={!ready || busy} data-map-apply="1"
          className="rounded-lg bg-accent px-3 py-2 text-xs font-medium text-accent-fg disabled:opacity-50 min-h-[40px]">
          {busy ? t('map.applying') : t('map.createPage')}
        </button>
      </div>
    </div>
  );
}
