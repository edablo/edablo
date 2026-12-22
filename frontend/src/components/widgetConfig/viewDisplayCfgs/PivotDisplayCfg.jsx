// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/PivotDisplayCfg.jsx
// T1031 S2/S5: Display tab of the standalone Pivot widget. Three sections:
//   Rows    -- the bucket dimension (field + date bucket + order + gapless
//              axis with an optional YYYY-MM / YYYY range override),
//   Metrics -- an editable, DRAG-REORDERABLE list of columns, each
//              {label, agg, value field, suffix, filter}. Per-metric filter is
//              the SAME FilterControl tree as the widget filter; the widget
//              serializes it with toWhereString and the backend compiles it
//              into a per-aggregate FILTER (WHERE ...) clause (T1031 S1).
//              S5: drag handle (dnd-kit sortable, the FilterGroup idiom) +
//              a duplicate button, so building "one column per select option"
//              is copy -> tweak one condition instead of re-clicking it all.
//              Each metric gets a stable `_id` (stamped lazily on the first
//              mutating action) -- dnd needs identity that survives reorder.
//   Appearance -- title, mirroring ChartDisplayCfg's keys (title / titleMode).
import { useEffect, useState } from "react";
import { DndContext, closestCenter } from "@dnd-kit/core";
import { SortableContext, verticalListSortingStrategy, useSortable, arrayMove } from "@dnd-kit/sortable";
import useDndSensors from "../../../hooks/useDndSensors";
import { F, FI, FS, Seg, Toggle, RolePicker } from "../PanelPrimitives";
import HeightModeControl from "../HeightModeControl";   // T1096: the full-bleed height hint
// T1031 S17: the StatTile number-format vocabulary, verbatim -- one list
// of decimal/separator choices across the product.
import { DECIMAL_OPTS_CFG, SEPARATOR_OPTS_CFG } from "../DisplayTabs";
import SearchableSelect from "../../SearchableSelect";
import StaleFieldNote from "../StaleFieldNote";
import FilterControl from "../../FilterControl";
import LinkedDimensionFilter, { linkTargetOf } from "../LinkedDimensionFilter";   // T1109
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { dirLabels } from "../../../utils/sortDirLabels";   // T1093 S3
import { Plus, Trash2, Copy, ChevronDown, ChevronRight, GripVertical } from "lucide-react";

const AGG_OPTS=[{value:'count',label:'Count of records'},{value:'sum',label:'Sum'},{value:'avg',label:'Average'},{value:'median',label:'Median'},{value:'min',label:'Min'},{value:'max',label:'Max'},{value:'distinct',label:'Distinct count'}];
// 'auto' first: an unset metric keeps inheriting the value field's format.
// T1031 S18: called at RENDER time, not spread at module init -- both option
// lists come from DisplayTabs, which sits in an 11-hop import cycle with this
// file, and an imported binding read while the module initialises throws
// "Cannot access X before initialization" the moment the bundler reorders the
// chunk (T791 class, edablo-lint check_import_cycles). A function body only
// runs once something calls it, by which time every module is live.
const decOptsAuto=()=>[{value:'',label:'Auto (from field)'},...DECIMAL_OPTS_CFG];
const sepOptsAuto=()=>[{value:'',label:'Auto (from field)'},...SEPARATOR_OPTS_CFG];
const COUNT_AGGS=['count','distinct'];
const BUCKET_OPTS=[{value:'day',label:'Day'},{value:'week',label:'Week'},{value:'month',label:'Month'},{value:'year',label:'Year'}];

const _mid=()=>'m'+Math.random().toString(36).slice(2,8)+Date.now().toString(36).slice(-3);
// Render-time identity: prefer the stamped _id, fall back to a positional key
// for legacy metrics saved before S5 (stable until the first reorder, which
// stamps real ids for the whole list).
const idOf=(m,i)=>(m&&m._id)||('mi'+i);

function SortableMetric({ id, children }){
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style={
    transform: transform?`translate3d(${transform.x}px, ${transform.y}px, 0)`:undefined,
    transition,
    opacity: isDragging?0.4:1,
  };
  return (
    <div ref={setNodeRef} style={style}>
      {children({ dragHandleProps: { ...attributes, ...listeners } })}
    </div>
  );
}

function PivotDisplayCfg({c,ch,section,fullBleed=false}){
  // T1031 S13: 'matrix' renders Rows + Metrics (the Metrics tab),
  // 'appearance' renders the Appearance block (Display / View display tab);
  // unset renders both, so any caller not yet passing the prop keeps the
  // full panel.
  const showMatrix = section !== 'appearance';
  const showAppearance = section !== 'matrix';
  const tableId=c.tableId;
  const [fields,setFields]=useState([]);
  const [openId,setOpenId]=useState(null);
  const sensors=useDndSensors();
  useEffect(()=>{
    let alive=true;
    if(!tableId){ setFields([]); return; }
    getBrFields(tableId).then(r=>{ if(alive) setFields(r?.fields??[]); }).catch(()=>{ if(alive) setFields([]); });
    return ()=>{ alive=false; };
  },[tableId]);
  if(!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const rows=c.rows||{};
  const metrics=Array.isArray(c.metrics)?c.metrics:[];
  const ids=metrics.map(idOf);
  const fieldOpts=[{value:'',label:'(select field)'},...fields.map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  const titleOf=(id)=>fields.find(f=>String(f.id)===String(id))?.title??null;
  const isDead=(v)=>v!=null&&v!==''&&fields.length>0&&!fields.some(f=>String(f.id)===String(v));

  const rowsField=fields.find(f=>String(f.id)===rows.fieldId);
  const isDateRows=!!(rowsField && /date|time/i.test(rowsField.uidt||''));
  // T1093 S3: derived from the live field, never stored -- switching Rows>Field
  // must relabel the Order toggle on the spot.
  const rowsDirLabels=dirLabels(rowsField?.uidt||'');
  const bucket=rows.dateBucket||'month';
  const canFill=isDateRows&&(bucket==='month'||bucket==='year');
  const setRows=(pp)=>ch({rows:{...rows,...pp}});
  const rowsDead=isDead(rows.fieldId);
  // T1095: a link rows dimension can carry conditions on the LINKED table's own
  // fields -- the same thing PivotGroupingCfg offers for a link group. T1109:
  // both render the SAME component, so the wording and the guard cannot drift.
  const rowsLinkTid=linkTargetOf(rowsField);

  // Every mutating write stamps _id on the WHOLE list, so after the first
  // touch each metric has durable identity (dnd, duplicate, delete all agree).
  const stamped=()=>metrics.map((m,i)=>(m&&m._id)?m:{...m,_id:idOf(m,i)==='mi'+i?_mid():idOf(m,i)});
  const setMetric=(i,pp)=>{ const ms=stamped(); ms[i]={...ms[i],...pp}; ch({metrics:ms}); };
  const addMetric=()=>{ const nid=_mid(); ch({metrics:[...stamped(),{_id:nid,label:'',agg:'count',suffix:'',filter:null}]}); setOpenId(nid); };
  const dupMetric=(i)=>{ const ms=stamped(); const clone=JSON.parse(JSON.stringify(ms[i])); clone._id=_mid(); ms.splice(i+1,0,clone); ch({metrics:ms}); setOpenId(clone._id); };
  const removeMetric=(i)=>{ const ms=stamped(); const removedId=ms[i]._id; ms.splice(i,1); ch({metrics:ms}); if(openId===removedId) setOpenId(null); };
  const condCount=(f)=>Array.isArray(f?.conditions)?f.conditions.length:0;
  const onDragEnd=(ev)=>{
    const {active,over}=ev;
    if(!over||active.id===over.id) return;
    const from=ids.indexOf(active.id), to=ids.indexOf(over.id);
    if(from<0||to<0) return;
    ch({metrics:arrayMove(stamped(),from,to)});
  };

  return(
    <div className="space-y-3 pt-3 border-t border-line">
      {/* Grouping moved to its own nav tab (PivotGroupingCfg, T1031 S8) --
          same slot the data widgets use, per the maintainer's ask. */}
      {showMatrix && (<>
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5">Rows</p>
      <F label="Field">
        {/* T1095: changing the field also drops rows.filter -- a tree compiled
            against table A left on a field pointing at table B makes the backend
            answer 400 (PivotGroupingCfg drops it the same way on pick). */}
        <SearchableSelect value={rowsDead?'':(rows.fieldId||'')} onChange={v=>setRows({fieldId:v||undefined,fieldLabel:v?titleOf(v):undefined,filter:null})} options={fieldOpts} placeholder="Search field"/>
        {rowsDead&&<StaleFieldNote label={rows.fieldLabel} onClear={()=>setRows({fieldId:undefined,fieldLabel:undefined,filter:null})}/>}
      </F>
      {rowsLinkTid!=null && (
        <LinkedDimensionFilter linkTableId={rowsLinkTid} value={rows.filter} onChange={f=>setRows({filter:f})}
          surface="axis"/>
      )}
      {isDateRows && (
        <F label="Date grouping">
          <FS value={bucket} onChange={v=>setRows({dateBucket:v})} options={BUCKET_OPTS}/>
        </F>
      )}
      <F label="Order">
        {/* T1093 S3: was hardcoded "Newest first"/"Oldest first" on an axis that
            is usually text -- a pivot grouped by surname promised a chronology
            it does not have (the maintainer 2026-08-21). The stored value is still
            desc/asc; only the label follows the field. */}
        <Seg value={rows.order||'desc'} onChange={v=>setRows({order:v})} options={[{value:'desc',label:rowsDirLabels.desc},{value:'asc',label:rowsDirLabels.asc}]}/>
      </F>
      {canFill && (
        <>
          <label className="flex items-center justify-between py-1.5 cursor-pointer select-none">
            <span className="text-xs text-fg-2">Fill empty periods</span>
            <Toggle checked={rows.fillEmpty!==false} onChange={v=>setRows({fillEmpty:v})}/>
          </label>
          {rows.fillEmpty!==false && (
            <div className="grid grid-cols-2 gap-2">
              <F label="From">
                <FI value={rows.rangeFrom||''} onChange={v=>setRows({rangeFrom:v||undefined})} placeholder={bucket==='year'?'2024':'2025-01'}/>
              </F>
              <F label="To">
                <FI value={rows.rangeTo||''} onChange={v=>setRows({rangeTo:v||undefined})} placeholder={bucket==='year'?'2026':'2026-12'}/>
              </F>
            </div>
          )}
        </>
      )}

      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Metrics (columns)</p>
      {metrics.length===0 && <p className="text-xs text-fg-faint px-0.5">No metrics yet - the table needs at least one column.</p>}
      <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
        <SortableContext items={ids} strategy={verticalListSortingStrategy}>
          <div className="space-y-2">
            {metrics.map((m,i)=>{
              const mid=ids[i];
              const open=openId===mid;
              const agg=m.agg||'count';
              const needsField=agg!=='count';
              const fDead=needsField&&isDead(m.fieldId);
              const nCond=condCount(m.filter);
              return(
                <SortableMetric key={mid} id={mid}>
                  {({dragHandleProps})=>(
                    <div className="border border-line rounded-lg bg-surface">
                      <div className="flex items-center gap-1 pr-2 pl-1 py-1.5 cursor-pointer select-none" onClick={()=>setOpenId(open?null:mid)}>
                        <div {...dragHandleProps} onClick={(e)=>e.stopPropagation()}
                          className="flex items-center justify-center w-5 h-5 shrink-0 text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing" title="Drag to reorder">
                          <GripVertical size={14}/>
                        </div>
                        {open?<ChevronDown size={12} className="shrink-0 text-fg-muted"/>:<ChevronRight size={12} className="shrink-0 text-fg-muted"/>}
                        <span className="text-xs font-medium text-fg-2 truncate flex-1">{m.label||agg}{nCond>0&&<span className="text-fg-faint font-normal"> &middot; {nCond} filter{nCond>1?'s':''}</span>}</span>
                        <button type="button" className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted" onClick={(e)=>{e.stopPropagation();dupMetric(i);}} title="Duplicate metric"><Copy size={12}/></button>
                        <button type="button" className="p-1 rounded-lg hover:bg-surface-2 text-fg-muted" onClick={(e)=>{e.stopPropagation();removeMetric(i);}} title="Remove metric"><Trash2 size={12}/></button>
                      </div>
                      {open && (
                        <div className="px-2 pb-2 space-y-2 border-t border-line pt-2">
                          <F label="Label">
                            <FI value={m.label||''} onChange={v=>setMetric(i,{label:v})} placeholder="e.g. EP"/>
                          </F>
                          <div className="grid grid-cols-3 gap-2">
                            <F label="Aggregate">
                              <FS value={agg} onChange={v=>setMetric(i,{agg:v})} options={AGG_OPTS}/>
                            </F>
                            {/* T1779: "Auto (from field)", the same words the two
                                selects below use -- these said a terse "auto",
                                which is the same promise in a weaker voice and
                                reads as a default value rather than as
                                inheritance. Pivot/index.jsx:500 does exactly
                                what the wording now claims: the metric's prefix
                                wins, the field's is used when it is blank. */}
                            <F label="Prefix">
                              <FI value={m.prefix||''} onChange={v=>setMetric(i,{prefix:v})} placeholder="Auto (from field)"/>
                            </F>
                            <F label="Suffix">
                              <FI value={m.suffix||''} onChange={v=>setMetric(i,{suffix:v})} placeholder="Auto (from field)"/>
                            </F>
                          </div>
                          <div className="grid grid-cols-2 gap-2">
                            <F label="Decimal places">
                              <FS value={m.decimals ?? ''} onChange={v=>setMetric(i,{decimals: v===''?undefined:Number(v)})} options={decOptsAuto()}/>
                            </F>
                            <F label="Separator">
                              <FS value={m.separator ?? ''} onChange={v=>setMetric(i,{separator: v||undefined})} options={sepOptsAuto()}/>
                            </F>
                          </div>
                          <p className="text-2xs text-fg-faint px-0.5">
                            {COUNT_AGGS.includes(agg)
                              ? 'A count is a number of records, so it inherits nothing from the value field \u2014 set what you need here.'
                              : 'Left on auto, every setting follows the value field (the same format the grid shows); type or pick here to override.'}
                          </p>
                          {needsField && (
                            <F label="Value field">
                              <SearchableSelect value={fDead?'':(m.fieldId||'')} onChange={v=>setMetric(i,{fieldId:v||undefined,fieldLabel:v?titleOf(v):undefined})} options={fieldOpts} placeholder="Search field"/>
                              {fDead&&<StaleFieldNote label={m.fieldLabel} onClear={()=>setMetric(i,{fieldId:undefined,fieldLabel:undefined})}/>}
                            </F>
                          )}
                          <F label="Filter (this column only)">
                            <FilterControl tableId={tableId} value={m.filter||undefined} onChange={f=>setMetric(i,{filter:f})}/>
                          </F>
                          {/* T1031 S11: the ButtonsTab precedent -- per-metric role
                              gate, the canonical RolePicker (T1099) in the label's aux
                              slot. ownerOnly makes no sense for a column (Pivot reads
                              visibleTo only), so the picker is told not to offer it:
                              the last role stays checked instead of flipping to
                              "everyone" the way the old adapter silently did. */}
                          <F label="Visible to" aux={
                            <RolePicker title="Roles that see this column" ownerOnlyAllowed={false}
                              value={{ visibleTo: m.visibleTo || [], ownerOnly: false }}
                              onChange={p=>setMetric(i,{visibleTo: p.visibleTo || []})} />
                          } />
                        </div>
                      )}
                    </div>
                  )}
                </SortableMetric>
              );
            })}
          </div>
        </SortableContext>
      </DndContext>
      <button type="button" onClick={addMetric}
        className="w-full flex items-center justify-center gap-1 text-xs text-fg-2 border border-dashed border-line rounded-lg py-1.5 hover:bg-surface-2">
        <Plus size={12}/> Add metric
      </button>

      </>)}
      {showAppearance && (<>
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Appearance</p>
      {/* T1031 S13b: title/description live in the STANDARD Display slot
          (CommonFields at the widget/view level, like every other widget);
          this Appearance block keeps only what is pivot-specific. */}
      {/* T1031 S9: same semantics as the data widgets -- Auto grows the
          widget to its content (page scrolls), Fixed keeps the grid box
          and the table scrolls inside. */}
      {/* T1096: on a full-bleed page the height is the viewport, so the toggle
          would be inert -- show the shared hint the full-bleed table shows
          (HeightModeControl owns that copy; do not re-word it here). */}
      {fullBleed ? <HeightModeControl c={c} ch={ch} fullBleed/> : (
      <F label="Widget height">
        <Seg value={c.autoHeight?'auto':'fixed'} onChange={v=>ch({autoHeight:v==='auto'})} options={[{value:'fixed',label:'Fixed'},{value:'auto',label:'Auto (fit content)'}]}/>
      </F>
      )}

      {c.colWidths && Object.keys(c.colWidths).length>0 && (
        <button type="button" onClick={()=>ch({colWidths:null})}
          className="w-full flex items-center justify-center gap-1 text-xs text-fg-2 border border-line rounded-lg py-1.5 hover:bg-surface-2">
          Reset column widths (fit to widget)
        </button>
      )}
      </>)}
    </div>
  );
}

export default PivotDisplayCfg;
