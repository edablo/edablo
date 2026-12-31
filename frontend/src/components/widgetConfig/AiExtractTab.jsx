// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/AiExtractTab.jsx
// T25 -- per-view "AI Extract" config (view.typeConfig.aiExtract). Two source
// kinds (both served by the same T24 engine):
//   - attachment: read a PDF/image from an attachment column,
//   - fields:     derive values from OTHER columns of the same row (the
//                 selected context fields are injected as {field_XXXX}
//                 placeholders by AiExtractModal before the engine call).
// Plus an open-ended mapping of per-field extraction instructions -> target
// fields. Runtime: the row context menu (table / list views) shows an
// "AI extract" action whenever this config is valid; suggestions land in
// AiExtractModal and are written only on Apply.
//
// Shape: { sourceKind: 'attachment'|'fields', sourceFieldId: 'field_XXXX',
//          contextFieldIds: ['field_XXXX', ...], mapping: [{ label, fieldId }] }
// All refs are field_XXXX (rename-safe). NOTE: /api/baserow/.../fields returns
// {id:'field_XXXX', title, uidt} -- id is ALREADY prefixed and types are uidt
// names (Attachment / LinkToAnotherRecord / ...), not raw Baserow REST types.
import { useEffect, useState } from 'react';
import { HelpTip } from "../../help/HelpText";   // T1112: shared help registry
import { Plus, Trash2, Wand2 } from 'lucide-react';
import { F, FS, FTA, Seg, Toggle } from './PanelPrimitives';
import { getBrFields } from '../../api/baserow';

// uidt names the engine can write (mirror of _FILL_SUPPORTED_MODELS in
// backend/router_ai_fill.py, mapped through router_baserow._TYPE_MAP).
const TARGET_UIDTS = new Set([
  'SingleLineText', 'LongText', 'Decimal', 'Date', 'DateTime',
  'SingleSelect', 'MultiSelect', 'LinkToAnotherRecord',
  'Email', 'URL', 'PhoneNumber',
]);
// Context candidates for sourceKind='fields': anything with a readable column
// value. m2m (link / multi-select) has no physical column -- the engine
// resolves such placeholders to "" -- so keep them out of the picker.
const CTX_EXCLUDE = new Set(['Attachment', 'LinkToAnotherRecord', 'MultiSelect', 'Password', 'Button']);

export default function AiExtractTab({ c, ch, tableId }) {
  const [fields, setFields] = useState([]);
  useEffect(() => {
    if (!tableId) { setFields([]); return; }
    let alive = true;
    // getBrFields resolves to a {fields:[...]} WRAPPER (see list_fields in
    // router_baserow) -- unwrap, with a fallback for a bare-array shape.
    getBrFields(tableId).then(r => {
      if (!alive) return;
      setFields(Array.isArray(r?.fields) ? r.fields : (Array.isArray(r) ? r : []));
    }).catch(() => {});
    return () => { alive = false; };
  }, [tableId]);

  if (!tableId) {
    return <p className="text-xs text-fg-faint italic px-1 py-4">Select a table in the Data tab first.</p>;
  }

  const cfg = (c && typeof c.aiExtract === 'object' && c.aiExtract) || {};
  const sourceKind = cfg.sourceKind === 'fields' ? 'fields' : 'attachment';
  const mapping = Array.isArray(cfg.mapping) ? cfg.mapping : [];
  const ctxIds = Array.isArray(cfg.contextFieldIds) ? cfg.contextFieldIds : [];
  const model = ['haiku', 'sonnet', 'opus'].includes(cfg.model) ? cfg.model : 'sonnet';
  const auto = cfg.auto === true;
  const save = (patch) => ch({ aiExtract: {
    sourceKind, sourceFieldId: cfg.sourceFieldId || '', contextFieldIds: ctxIds, mapping,
    model, auto, ...patch,
  } });

  const attachFields = fields.filter(f => (f.base_uidt ?? f.uidt) === 'Attachment');
  const targetFields = fields.filter(f => TARGET_UIDTS.has(f.uidt));
  const ctxFields    = fields.filter(f => !CTX_EXCLUDE.has(f.base_uidt ?? f.uidt));
  const attachOpts = [{ value: '', label: '— select —' },
    ...attachFields.map(f => ({ value: f.id, label: f.title }))];
  const targetOpts = [{ value: '', label: '— select —' },
    ...targetFields.map(f => ({ value: f.id, label: f.title }))];

  const setRow = (i, patch) => save({ mapping: mapping.map((m, j) => j === i ? { ...m, ...patch } : m) });
  const delRow = (i) => save({ mapping: mapping.filter((_, j) => j !== i) });
  const addRow = () => save({ mapping: [...mapping, { label: '', fieldId: '' }] });
  const toggleCtx = (fid) => save({
    contextFieldIds: ctxIds.includes(fid) ? ctxIds.filter(x => x !== fid) : [...ctxIds, fid],
  });

  return (
    <div className="space-y-3">
      <div className="flex items-start gap-2 px-2.5 py-2 rounded-lg border border-line bg-canvas text-2xs text-fg-muted">
        <Wand2 size={14} className="shrink-0 mt-0.5 text-accent" />
        <span>
          Compute row values with AI -- from an attached PDF/image or from other fields of the row.
          Rows in this view get an "AI extract" action in their context menu;
          suggestions are shown first and written only on Apply.
        </span>
      </div>

      <F label="Source">
        <Seg value={sourceKind} onChange={v => save({ sourceKind: v })}
             options={[{ value: 'attachment', label: 'Attachment' }, { value: 'fields', label: 'Other fields' }]} />
      </F>

      <F label="Model">
        <Seg value={model} onChange={v => save({ model: v })}
             options={[{ value: 'haiku', label: 'Haiku (fast)' },
                       { value: 'sonnet', label: 'Sonnet' },
                       { value: 'opus', label: 'Opus (best)' }]} />
        <p className="text-2xs text-fg-faint">
          Haiku cheapest, Sonnet balanced, Opus for hard scans.<HelpTip id="aiExtract.model" />
        </p>
      </F>

      {sourceKind === 'attachment' && (
        <F label="Source attachment field">
          <FS value={cfg.sourceFieldId || ''} onChange={v => save({ sourceFieldId: v })} options={attachOpts} />
          {attachFields.length === 0 && (
            <p className="text-2xs text-fg-faint italic">This table has no attachment field.</p>
          )}
        </F>
      )}

      {sourceKind === 'fields' && (
        <F label="Context fields (what the AI reads)">
          <div className="max-h-44 overflow-y-auto rounded-lg border border-line divide-y divide-line">
            {ctxFields.map(f => (
              <label key={f.id} className="flex items-center gap-2 px-2.5 py-1.5 text-xs text-fg-2 cursor-pointer hover:bg-canvas">
                <input type="checkbox" checked={ctxIds.includes(f.id)} onChange={() => toggleCtx(f.id)}
                       className="accent-accent" />
                <span className="truncate">{f.title}</span>
              </label>
            ))}
            {ctxFields.length === 0 && (
              <p className="text-2xs text-fg-faint italic px-2.5 py-2">No usable fields.</p>
            )}
          </div>
          {ctxIds.length === 0 && (
            <p className="text-2xs text-fg-faint italic">Pick at least one field the AI should read.</p>
          )}
        </F>
      )}

      <F label="What to extract">
        <div className="space-y-2">
          {mapping.map((m, i) => (
            <div key={i} className="rounded-lg border border-line p-2 space-y-1.5 bg-canvas/40">
              <div className="flex items-center gap-1.5">
                <div className="flex-1 min-w-0">
                  <FS value={m.fieldId || ''} onChange={v => setRow(i, { fieldId: v })} options={targetOpts} />
                </div>
                <button onClick={() => delRow(i)} title="Remove"
                  className="p-1.5 rounded-lg border border-line text-fg-faint hover:text-red-500 hover:border-red-300 shrink-0">
                  <Trash2 size={12} />
                </button>
              </div>
              <FTA value={m.label} onChange={v => setRow(i, { label: v })} rows={3}
                   placeholder={'What to look for -- patterns, labels, disambiguation rules. E.g.\n"Invoice number. Formats like FV/2026/10/00123, INV-9823745. Prefer the value next to labels Faktura nr / Invoice no."'} />
            </div>
          ))}
          {mapping.length === 0 && (
            <p className="text-2xs text-fg-faint italic px-1">No mappings yet.</p>
          )}
          <button onClick={addRow}
            className="flex items-center gap-1.5 text-xs text-accent hover:underline px-1 py-0.5">
            <Plus size={12} /> Add mapping
          </button>
        </div>
      </F>

      <F label="Auto-run">
        <label className="flex items-start gap-2 cursor-pointer">
          <Toggle checked={auto} onChange={v => save({ auto: v })} />
          <span className="text-xs text-fg-2">
            Recompute automatically when the source changes (new/replaced attachment or edited
            context fields). Only EMPTY cells and cells previously filled by AI are written --
            manual edits are never overwritten.
          </span>
        </label>
        {auto && (
          <p className="text-2xs text-fg-faint">
            Auto fires on edits made through the panel. Writes that go straight to Baserow
            (n8n / external API) should call POST /api/ai/recompute-check with
            {' {tableId, rowId}'} afterwards to trigger the same check.
          </p>
        )}
      </F>

      <p className="text-2xs text-fg-faint px-1">
        Describe WHAT to find (keywords, patterns, which of several candidates wins). Output format and
        misses are handled by the engine automatically: dates land in the field's own format, selects/links
        must match existing options, and "not found" simply leaves the field untouched -- do not ask the AI
        for placeholders like "N/A". Supported targets: text, long text, number, date, single/multi select,
        link, email, url, phone.
      </p>
    </div>
  );
}
