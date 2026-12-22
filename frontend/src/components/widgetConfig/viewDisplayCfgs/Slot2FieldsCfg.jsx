// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/Slot2FieldsCfg.jsx
// T1245 -- the "Rows 2-3 -- labels + values" card-slot editor, ONE implementation
// for every card host: CardContentCfg (miniatures / list / levels / link picker)
// and KanbanDisplayCfg. Kanban used to hand-roll its own copy of this list and
// therefore silently lacked BOTH things the shared row grew over time: the drag
// handle that reorders the slots and the tombstone for a field deleted from the
// table (T68 S5). Same class as T1241 -- a hand-rolled copy next to a shared row
// quietly loses what the row does; the fix is to delete the copy, not to patch it.
// Contract: the host owns the field list (it already fetched it) and the write
// channel; this component owns the slot array shape ({fieldId,label,...progress}).
// `loaded` gates the dead-field detection so the async fetch gap never
// false-flags a live field as removed.
import { Trash2, GripVertical, AlertTriangle } from "lucide-react";
import { DndContext, closestCenter } from "@dnd-kit/core";
import { SortableContext, useSortable, verticalListSortingStrategy, arrayMove } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { F } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import NumberProgressCfg, { PROGRESS_UIDTS } from "../NumberProgressCfg";

function Slot2Row({ cell, i, titleOf, updateSlot2Label, removeSlot2Field, dead, numeric, patchCell }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } =
    useSortable({ id: cell.fieldId });
  const style = { transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.4 : 1 };
  const fTitle = titleOf(cell.fieldId);
  return (
    <div ref={setNodeRef} style={style} className="flex flex-col gap-1">
      <div className="flex items-center gap-1.5">
      <span {...attributes} {...listeners}
        className="shrink-0 text-fg-faint hover:text-fg cursor-grab active:cursor-grabbing p-0.5 touch-none">
        <GripVertical size={12} />
      </span>
      {dead && <AlertTriangle size={12} className="shrink-0 text-amber-600" title="This field no longer exists — remove it." />}
      <span className={"text-xs font-medium flex-1 min-w-0 truncate " + (dead ? "text-amber-700 line-through" : "text-fg")}
        title={dead ? "This field no longer exists" : undefined}>
        {dead ? (cell.label || fTitle) : fTitle}{dead ? " (removed)" : ""}
      </span>
      <input value={cell.label || ''} onChange={e => updateSlot2Label(i, e.target.value)} placeholder={fTitle}
        className="w-28 shrink-0 text-xs border border-line rounded-lg px-1.5 py-0.5 bg-surface text-fg focus:outline-none focus:border-accent" />
      <button onClick={() => removeSlot2Field(i)} className="shrink-0 text-fg-faint hover:text-red-500 p-0.5">
        <Trash2 size={12} />
      </button>
      </div>
      {numeric && !dead && (
        <div className="pl-5 pr-1">
          <NumberProgressCfg c={cell} ch={patchCell} />
        </div>
      )}
    </div>
  );
}

// T2311: `label` / `emptyText` let a host that is not a card (the Scanner's hit)
// name the same list in its own words; the defaults are the card's.
function Slot2FieldsCfg({ fields, loaded, value, onChange, label = 'Rows 2–3 — labels + values', emptyText = 'No fields. Labels in row 2, values in row 3.', help }) {
  const slot2Fields = Array.isArray(value) ? value : [];
  const titleOf = (id) => fields.find(f => String(f.id) === String(id))?.title ?? ('#' + id);
  const isDead = (id) => loaded && id != null && id !== '' && !fields.some(f => String(f.id) === String(id));
  const uidtOf = (id) => fields.find(f => String(f.id) === String(id))?.uidt ?? '';
  const isNumeric = (id) => PROGRESS_UIDTS.has(uidtOf(id));

  const addSlot2Field = (fid) => { if (!fid || slot2Fields.some(x => x.fieldId === fid)) return; onChange([...slot2Fields, { fieldId: fid, label: '' }]); };
  const removeSlot2Field = (i) => onChange(slot2Fields.filter((_, j) => j !== i));
  const updateSlot2Label = (i, lbl) => onChange(slot2Fields.map((x, j) => j === i ? { ...x, label: lbl } : x));
  const updateSlot2Cell = (i, patch) => onChange(slot2Fields.map((x, j) => j === i ? { ...x, ...patch } : x));
  const handleSlot2DragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    const oldIdx = slot2Fields.findIndex(x => x.fieldId === active.id);
    const newIdx = slot2Fields.findIndex(x => x.fieldId === over.id);
    if (oldIdx !== -1 && newIdx !== -1) onChange(arrayMove(slot2Fields, oldIdx, newIdx));
  };

  return (
    <F label={label} help={help}>
      <div className="space-y-1.5">
        {slot2Fields.length === 0 && <p className="text-xs text-fg-faint italic">{emptyText}</p>}
        <DndContext collisionDetection={closestCenter} onDragEnd={handleSlot2DragEnd}>
          <SortableContext items={slot2Fields.map(x => x.fieldId)} strategy={verticalListSortingStrategy}>
            {slot2Fields.map((cell, i) => (
              <Slot2Row key={cell.fieldId} cell={cell} i={i} dead={isDead(cell.fieldId)}
                titleOf={titleOf} updateSlot2Label={updateSlot2Label} removeSlot2Field={removeSlot2Field}
                numeric={isNumeric(cell.fieldId)} patchCell={(patch) => updateSlot2Cell(i, patch)} />
            ))}
          </SortableContext>
        </DndContext>
        <SearchableSelect value="" onChange={addSlot2Field} options={[{ value: '', label: '+ add field' }, ...fields.filter(f => !slot2Fields.some(x => x.fieldId === String(f.id))).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))]} />
      </div>
    </F>
  );
}

export default Slot2FieldsCfg;
