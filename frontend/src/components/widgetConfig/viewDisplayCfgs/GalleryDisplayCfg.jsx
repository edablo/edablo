// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/GalleryDisplayCfg.jsx
// Per-view "View display" tab for the Gallery view type (F17 S2).
// Edits view.typeConfig through the WCP envelope routing (c=flat draft,
// ch=applyChange). Gallery keeps the LINES card model
//   lines: [{ size:'main'|'small', fields:[{fieldId}], visibility:'always'|'hover' }]
// (decision 2026-06-11): per-line visibility REPLACES the Airtable
// Minimal/Simple/Rich presets -- 'always' renders on the card, 'hover' lines
// render as the no-reflow overlay card (F17 S3). photoFieldId is a string
// field_XXXX (D3); empty = auto (first Attachment field of the table).
// cardSize S/M/L -> photo box 64/128/256 px (column count is always auto).
// allowEnlarge lives in the Interactions tab.
// DnD reorder added for lines.
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Trash2, X, Plus, GripVertical } from "lucide-react";
import { DndContext, closestCenter } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy, arrayMove } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { F, Seg } from "../PanelPrimitives";
import HeightModeControl from "../HeightModeControl";
import SearchableSelect from "../../SearchableSelect";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { isAttachmentField } from "../../../utils/fieldMeta";
import NumberProgressCfg, { PROGRESS_UIDTS } from "../NumberProgressCfg";
import { HelpTip } from "../../../help/HelpText";   // T1112: shared help registry

const SIZES = [{v:'S',l:'S'},{v:'M',l:'M'},{v:'L',l:'L'}];

function SortableLine({ id, ln, i, titleOf, fields, patchLine, removeLine, removeFieldFromLine, addFieldToLine, numericOf, patchField }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } =
    useSortable({ id });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.4 : 1 };
  return (
    <div ref={setNodeRef} style={style} className="rounded-lg border border-line p-2 space-y-1.5">
      {/* T2385: wraps -- at the default width of the setup window the two switches ran out of the frame */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span {...attributes} {...listeners}
          className="shrink-0 text-fg-faint hover:text-fg cursor-grab active:cursor-grabbing p-0.5 touch-none">
          <GripVertical size={12} />
        </span>
        <span className="text-xs font-semibold text-fg-muted shrink-0">Line {i + 1}</span>
        <div className="w-[104px] shrink-0">
          <Seg value={ln.size === 'main' ? 'main' : 'small'} onChange={v => patchLine(i, { size: v })}
            options={[{ value: 'main', label: 'Main' }, { value: 'small', label: 'Small' }]} />
        </div>
        <div className="w-[136px] shrink-0">
          <Seg value={ln.visibility === 'hover' ? 'hover' : 'always'} onChange={v => patchLine(i, { visibility: v })}
            options={[{ value: 'always', label: 'Always' }, { value: 'hover', label: 'On hover' }]} />
        </div>
        <button onClick={() => removeLine(i)} title="Remove line"
          className="ml-auto shrink-0 text-fg-faint hover:text-red-500 p-0.5"><Trash2 size={12} /></button>
      </div>
      {(ln.fields || []).length > 0 && (
        <div className="flex flex-wrap gap-1">
          {(ln.fields || []).map((cell, ci) => (
            <span key={ci} className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded-lg bg-canvas border border-line text-xs text-fg-2">
              {titleOf(cell.fieldId)}
              <button onClick={() => removeFieldFromLine(i, ci)} className="text-fg-faint hover:text-red-500"><X size={12} /></button>
            </span>
          ))}
        </div>
      )}
      {(ln.fields || []).map((cell, ci) => numericOf(cell.fieldId) ? (
        <div key={'pb' + ci} className="rounded-lg border border-line/70 p-1.5 space-y-1">
          <div className="text-2xs font-medium text-fg-muted truncate">{titleOf(cell.fieldId)}</div>
          <NumberProgressCfg c={cell} ch={patch => patchField(i, ci, patch)} />
        </div>
      ) : null)}
      <SearchableSelect value="" onChange={fid => addFieldToLine(i, fid)}
        placeholder="+ add field" options={fields.filter(f => !(ln.fields || []).some(x => String(x.fieldId) === String(f.id))).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))} />
    </div>
  );
}

function GalleryDisplayCfg({ c, ch, fullBleed = false }) {
  const { t } = useTranslation('wcp');
  const tableId = c.tableId;
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId).then(res => { if (alive) setFields(res?.fields ?? []); }).catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);
  if (!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const attachmentFields = fields.filter(isAttachmentField);
  const photoOpts = [{ value: '', label: '(auto: first attachment)' }, ...attachmentFields.map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  const titleOf = (id) => fields.find(f => String(f.id) === String(id))?.title ?? ('#' + id);

  const lines = Array.isArray(c.lines) ? c.lines : [];
  const setLines = (next) => ch({ lines: next });
  const addLine = () => setLines([...lines, { size: lines.length ? 'small' : 'main', fields: [], visibility: 'always' }]);
  const removeLine = (i) => setLines(lines.filter((_, j) => j !== i));
  const patchLine = (i, p) => setLines(lines.map((ln, j) => j === i ? { ...ln, ...p } : ln));
  const addFieldToLine = (i, fid) => {
    if (!fid) return;
    const ln = lines[i];
    if ((ln.fields || []).some(x => String(x.fieldId) === String(fid))) return;
    patchLine(i, { fields: [...(ln.fields || []), { fieldId: fid }] });
  };
  const removeFieldFromLine = (i, ci) => {
    const ln = lines[i];
    patchLine(i, { fields: (ln.fields || []).filter((_, j) => j !== ci) });
  };
  const patchFieldInLine = (i, ci, patch) => {
    const ln = lines[i];
    patchLine(i, { fields: (ln.fields || []).map((x, j) => j === ci ? { ...x, ...patch } : x) });
  };
  const uidtOf = (id) => fields.find(f => String(f.id) === String(id))?.uidt ?? '';
  const numericOf = (id) => PROGRESS_UIDTS.has(uidtOf(id));
  const handleLinesDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const oldIdx = parseInt(active.id);
    const newIdx = parseInt(over.id);
    if (!isNaN(oldIdx) && !isNaN(newIdx)) setLines(arrayMove(lines, oldIdx, newIdx));
  };

  return (
    <div className="space-y-3 pt-3 border-t border-line">
      <F label="Card size">
        <div className="flex gap-1.5">
          {SIZES.map(s => (<button key={s.v} onClick={() => ch({ cardSize: s.v })}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + ((c.cardSize ?? 'M') === s.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{s.l}</button>))}
        </div>
        <p className="text-xs text-fg-faint mt-1">Photo box S 64 / M 128 / L 256 px.<HelpTip id="cards.photoSize" /></p>
      </F>
      <HeightModeControl c={c} ch={ch} defaultAuto fullBleed={fullBleed} />
      <F label="Photo (top of card)">
        <SearchableSelect value={c.photoFieldId ? String(c.photoFieldId) : ''} onChange={v => ch({ photoFieldId: v || null })} options={photoOpts} />
        {attachmentFields.length === 0 && <p className="text-xs text-fg-faint mt-1">This table has no attachment field -- cards render without a photo.</p>}
      </F>
      {/* T2618: absent = the whole picture, so existing galleries do not change */}
      <F label={<>{t('photoFit.label')}<HelpTip id="cards.photoFit" /></>}>
        <Seg value={c.photoFit === 'cover' ? 'cover' : 'contain'} onChange={v => ch({ photoFit: v })}
          options={[{ value: 'contain', label: t('photoFit.whole') }, { value: 'cover', label: t('photoFit.fill') }]} />
      </F>
      <F label={<>Lines (under the photo)<HelpTip id="cards.hoverLines" /></>}>
        <div className="space-y-1.5">
          {lines.length === 0 && <p className="text-xs text-fg-faint italic">No lines configured -- the primary field is shown.</p>}
          <DndContext collisionDetection={closestCenter} onDragEnd={handleLinesDragEnd}>
            <SortableContext items={lines.map((_, i) => String(i))} strategy={verticalListSortingStrategy}>
              {lines.map((ln, i) => (
                <SortableLine key={i} id={String(i)} ln={ln} i={i}
                  titleOf={titleOf} fields={fields}
                  patchLine={patchLine} removeLine={removeLine}
                  removeFieldFromLine={removeFieldFromLine} addFieldToLine={addFieldToLine}
                  numericOf={numericOf} patchField={patchFieldInLine} />
              ))}
            </SortableContext>
          </DndContext>
          <button onClick={addLine} className="w-full flex items-center justify-center gap-1 py-1.5 text-xs font-medium rounded-lg border border-dashed border-line text-fg-faint hover:border-accent/60 hover:text-accent transition-colors">
            <Plus size={12} /> Add line
          </button>
          <p className="text-xs text-fg-faint">The photo is always visible.</p>
        </div>
      </F>
    </div>
  );
}

export default GalleryDisplayCfg;
