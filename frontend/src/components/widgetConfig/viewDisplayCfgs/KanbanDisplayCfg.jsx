// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/KanbanDisplayCfg.jsx
// Per-view "View display" tab for the Kanban view type (F16 S2).
// Edits view.typeConfig through the WCP envelope routing (c=flat draft,
// ch=applyChange). Card content reuses the SAME keys as MiniaturesDisplayCfg
// (photoFieldId / slot1FieldId / slot2Fields) so the shared MiniatureCard
// renders both; the photo is always on top in Kanban (vertical variant), so
// there is no Left/Right side control and the photo is optional.
// Kanban-only keys: stackFieldId (single-select, string field_XXXX per D3),
// swimlaneFieldId (T16 -- group rows into horizontal lanes, any field type,
// empty = single axis), showUncategorized (default true), hideEmptyStacks
// (default false), showEmptyLanes (default false), showCount (default true),
// columnOrder + hiddenColumns (T86 -- per-view board column order/visibility,
// keyed by select-option ID; the "Columns" list below is the panel entry point,
// the on-board header drag is the other. Both write the same two keys through
// the SAME reconcile helper, widgets/Kanban/columnLayout.js).
// allowDrag/allowEnlarge live in Interactions.
import { useEffect, useState } from "react";
import { Eye, EyeOff, GripVertical, RotateCcw } from "lucide-react";
import { DndContext, closestCenter } from "@dnd-kit/core";
import { SortableContext, useSortable, arrayMove, verticalListSortingStrategy } from "@dnd-kit/sortable";
import StaleFieldNote from "../StaleFieldNote";
import { F, Toggle } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { isAttachmentField } from "../../../utils/fieldMeta";
import Slot2FieldsCfg from "./Slot2FieldsCfg";
import { stackColumnLayout, toggleHidden } from "../../../widgets/Kanban/columnLayout";
import { brHex, textOnBg } from "../../table/columnHelpers";
import { HelpTip } from "../../../help/HelpText";   // T1112: shared help registry

// T86 S1: one row of the board-columns list (Arrange zone parity with the
// table's ColumnsSection: grip + label + eye). A row is a single-select OPTION
// (or the Uncategorized sentinel), not a field -- so it carries the option's
// chip color instead of a field-type icon.
function ColumnRow({ col, onToggle }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: col.id });
  const style = transform ? { transform: `translate3d(${transform.x}px,${transform.y}px,0)`, transition, opacity: isDragging ? 0.5 : 1 } : {};
  const hex = col.uncategorized ? null : brHex(col.color);
  return (
    <div ref={setNodeRef} style={style} className="flex items-center gap-1 py-0.5 px-1 rounded-lg hover:bg-canvas">
      <span {...attributes} {...listeners} className="cursor-grab text-fg-faint flex-shrink-0 touch-none"><GripVertical size={12} /></span>
      {hex
        ? <span className="text-2xs px-1.5 py-0.5 rounded-full truncate max-w-[140px]" style={{ background: hex, color: textOnBg(hex), opacity: col.hidden ? 0.45 : 1 }} title={col.title}>{col.title}</span>
        : <span className={'text-2xs px-1.5 py-0.5 rounded-full truncate max-w-[140px] bg-surface border border-line text-fg-muted' + (col.hidden ? ' opacity-45' : '')} title={col.title}>{col.title}</span>}
      <span className="flex-1" />
      <button onClick={() => onToggle(col.id)} title={col.hidden ? 'Show column' : 'Hide column'}
        className={'p-1 rounded-lg flex-shrink-0 transition-colors ' + (col.hidden ? 'text-fg-faint hover:text-fg-muted' : 'text-accent hover:text-accent')}>
        {col.hidden ? <EyeOff size={16} /> : <Eye size={16} />}
      </button>
    </div>
  );
}

function KanbanDisplayCfg({c,ch}){
  const tableId=c.tableId;
  const [fields,setFields]=useState([]);
  const [loaded,setLoaded]=useState(false);
  useEffect(()=>{
    let alive=true;
    setLoaded(false);
    if(!tableId){ setFields([]); return; }
    getBrFields(tableId).then(res=>{ if(alive){ setFields(res?.fields??[]); setLoaded(true); } }).catch(()=>{ if(alive){ setFields([]); setLoaded(true); } });
    return ()=>{ alive=false; };
  },[tableId]);
  if(!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const selectFields=fields.filter(f=>f.uidt==='SingleSelect');
  const stackOpts=[{value:'',label:'(auto: first single select)'},...selectFields.map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  const photoOpts=[{value:'',label:'(none)'},...fields.filter(isAttachmentField).map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  const titleOf=(id)=> fields.find(f=>String(f.id)===String(id))?.title ?? ('#'+id);
  // T68: stale "Stack by" ref -- a field was chosen but is no longer a live
  // single-select (deleted or type-changed). Only flag once the schema loaded
  // (an empty fields list means still-loading, not deleted).
  const stackSet=c.stackFieldId!=null && c.stackFieldId!=='';
  const stackDead=stackSet && fields.length>0 && !selectFields.some(f=>String(f.id)===String(c.stackFieldId));

  const slot1FieldId = c.slot1FieldId ?? null;
  const slot2Fields = Array.isArray(c.slot2Fields) ? c.slot2Fields : [];

  const hasPhoto = c.photoFieldId!=null && c.photoFieldId!=='';
  const hasSwim = c.swimlaneFieldId!=null && c.swimlaneFieldId!=='';
  const groupOpts=[{value:'',label:'(none — single axis)'},...fields.filter(f=>f.uidt!=='Attachment').map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];

  // T86 S1: board columns (the stacking field's OPTIONS + Uncategorized) --
  // per-view order + visibility, keyed by option id (columnLayout.js). The list
  // mirrors the board left-to-right; the same layout drives the on-board drag
  // (S2). "(auto)" resolves to the first single-select, exactly like the widget.
  const stackFieldObj = stackSet ? (stackDead ? null : selectFields.find(f=>String(f.id)===String(c.stackFieldId))) : (selectFields[0] ?? null);
  const colLayout = stackColumnLayout(stackFieldObj?.options, {
    columnOrder: c.columnOrder, hiddenColumns: c.hiddenColumns, showUncategorized: c.showUncategorized!==false,
  });
  const colIds = colLayout.all.map(x=>x.id);
  const hasColLayout = (Array.isArray(c.columnOrder)&&c.columnOrder.length>0) || (Array.isArray(c.hiddenColumns)&&c.hiddenColumns.length>0);
  const onColDragEnd=({active,over})=>{
    if(!over||active.id===over.id)return;
    const from=colIds.indexOf(active.id), to=colIds.indexOf(over.id);
    if(from<0||to<0)return;
    ch({columnOrder:arrayMove(colIds,from,to)});
  };
  const onColToggle=(id)=>ch({hiddenColumns:toggleHidden(c.hiddenColumns,id)});
  const resetColumns=()=>ch({columnOrder:[],hiddenColumns:[]});

  const boardToggles=[
    {key:'showUncategorized', label:'Uncategorized stack',  hint:'Leading column for records with an empty value', val:c.showUncategorized!==false},
    {key:'hideEmptyStacks',   label:'Hide empty stacks',    hint:'Skip select options with zero records',          val:!!c.hideEmptyStacks},
    ...(hasSwim ? [{key:'showEmptyLanes', label:'Show empty lanes', hint:'Keep single-select option lanes with zero records', val:!!c.showEmptyLanes}] : []),
    {key:'showCount',         label:'Record count',         hint:'Count badge in each stack header',               val:c.showCount!==false},
  ];

  return(
    <div className="space-y-3 pt-3 border-t border-line">
      <F label="Widget height">
        <div className="flex gap-1.5">
          {[{v:true,l:'Auto'},{v:false,l:'Fixed'}].map(r=>(
            <button key={String(r.v)} onClick={()=>ch({autoHeight:r.v})}
              className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors '+(((c.autoHeight ?? (c.widgetSize==='XL'))===r.v)?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>{r.l}</button>
          ))}
        </div>
        <p className="text-xs text-fg-faint mt-1">{(c.autoHeight ?? (c.widgetSize==='XL')) ? 'Grows to the tallest column.' : 'Fixed height; taller columns scroll.'}<HelpTip id="kanban.autoHeight" params={{ auto: !!(c.autoHeight ?? (c.widgetSize==='XL')) }} /></p>
      </F>
      <F label="Stack by">
        <SearchableSelect value={stackDead?'':(c.stackFieldId?String(c.stackFieldId):'')} onChange={v=>ch({stackFieldId:v||null, stackFieldLabel:v?(titleOf(v)||null):null})} options={stackOpts}/>
        {stackDead && <StaleFieldNote label={c.stackFieldLabel} reason="is no longer a single-select" onClear={()=>ch({stackFieldId:null, stackFieldLabel:null})}/>}
        {selectFields.length===0 && !stackDead && <p className="text-xs text-fg-faint mt-1">This table has no single-select field — add one in Baserow to use the Kanban view.</p>}
      </F>
      <F label={<>Group rows by<HelpTip id="kanban.swimlanes" /></>}>
        <SearchableSelect clearable value={c.swimlaneFieldId?String(c.swimlaneFieldId):''} onChange={v=>ch({swimlaneFieldId:v||null})} options={groupOpts}/>
      </F>
      <F label="Board">
        <div className="flex flex-col gap-0">
          {boardToggles.map(row=>(
            <label key={row.key} className="flex items-center justify-between py-2 cursor-pointer select-none border-b border-line last:border-0">
              <div className="min-w-0">
                <div className="text-xs text-fg-2">{row.label}</div>
                <div className="text-xs text-fg-faint">{row.hint}</div>
              </div>
              <Toggle checked={row.val} onChange={v=>ch({[row.key]:v})}/>
            </label>
          ))}
        </div>
      </F>
      {colLayout.all.length>0 && (
        <F label="Columns">
          <div className="flex items-center gap-1 pb-1">
            <p className="text-xs text-fg-faint flex-1">Drag to reorder, eye to hide.<HelpTip id="kanban.columns" /></p>
            {hasColLayout && (
              <button onClick={resetColumns} title="Reset to the field's option order"
                className="shrink-0 flex items-center gap-1 text-xs px-1.5 py-0.5 rounded-lg border border-line text-fg-muted hover:border-accent/60 hover:text-accent transition-colors">
                <RotateCcw size={12}/>Reset
              </button>
            )}
          </div>
          <div className="space-y-0.5">
            <DndContext collisionDetection={closestCenter} onDragEnd={onColDragEnd}>
              <SortableContext items={colIds} strategy={verticalListSortingStrategy}>
                {colLayout.all.map(col=><ColumnRow key={col.id} col={col} onToggle={onColToggle}/>)}
              </SortableContext>
            </DndContext>
          </div>
        </F>
      )}
      <F label="Photo (top of card)">
        <SearchableSelect value={hasPhoto?String(c.photoFieldId):''} onChange={v=>ch({photoFieldId:v||null})} options={photoOpts}/>
        {hasPhoto && (
          <button onClick={()=>ch({photoFieldId:null})} className="mt-1.5 text-xs text-fg-faint hover:text-red-500">Remove</button>
        )}
      </F>
      <F label="Row 1 — big value">
        <SearchableSelect value={slot1FieldId||''} onChange={v=>ch({slot1FieldId:v||null})} options={[{value:'',label:'(primary field)'},...fields.map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))]}/>
      </F>
      <Slot2FieldsCfg fields={fields} loaded={loaded} value={slot2Fields} onChange={(next)=>ch({slot2Fields: next})} />
    </div>
  );
}

export default KanbanDisplayCfg;
