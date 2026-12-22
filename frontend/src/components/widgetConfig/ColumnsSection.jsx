// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect, useRef } from 'react';
import { getFieldMeta } from '../../api/builder';   // T1530
import { applyFieldMeta } from '../../utils/fieldMeta';   // T1530
import { COMPUTED_UIDTS } from '../../utils/readOnlyFields';   // T1364
import { ACCENT } from '../../constants';
import { DndContext, closestCenter } from '@dnd-kit/core';
import { SortableContext, useSortable, arrayMove, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { Eye, EyeOff, GripVertical, Pencil, Search, X, Crosshair, AlertTriangle } from 'lucide-react';
import { getBrFields, invalidateTableSchema } from '../../api/baserow';
import ColumnSettingsPopover from './ColumnSettingsPopover';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { useAuth } from '../../context/AuthContext';
import useRawAccess from '../../hooks/useRawAccess';
import useFieldIssues, { fieldIssueKey } from '../../hooks/useFieldIssues';

// T1364: shared reading (was byte-identical in two files).
const READONLY_UIDTS = COMPUTED_UIDTS;

// E18-S9d: canEditRoleAccess prop removed — role-access is global, edited only in FieldEditorModal.
// T202 Faza A / [T818]: `issue` = this column's worst health-scan finding
// (`{severity, code, brokenOf}` from useFieldIssues), or null. Renders a warning
// triangle — red when the scan knows WHICH field died, amber when Baserow
// recorded the broken dependency without a name (the count/rollup case, T694).
// It lives in the trailing icon group (just before the lock/pencil slot) rather
// than inline with the name, so the icons stay in one vertical column and long
// field names are not pushed around by it.
// The triangle is CLICKABLE only where the host wired `onShowDeps` (Raw Data,
// which mounts the per-field Dependencies modal outside this popover). In the
// widget pickers it is a plain signal + tooltip on purpose (the maintainer, 2026-08-02:
// "wystarczy sygnał, resztę sprawdzę w edit field") — a button that opens
// nothing would be a dead affordance.
function ColRow({id,title,isVis,toggle,locked,onLockToggle,colData,fieldFormat,onColPatch,onFormatPatch,onFormatReset,sortable,uidt,baseUidt,fieldSchema,linkTableId,forceOpen,onForceClose,onCreateFilter,onLocate,tableId,issue,onShowDeps,onEditField}){
  const {attributes,listeners,setNodeRef,transform,transition,isDragging}=sortable||{};
  const style=transform?{transform:`translate3d(${transform.x}px,${transform.y}px,0)`,transition,opacity:isDragging?0.5:1}:{};
  const issueColor=issue?(issue.severity==='error'?'#dc2626':'#d97706'):null;
  const issueTip=issue
    ?(issue.brokenOf?.length
        ?`Broken reference: ${issue.brokenOf.join(', ')}`
        :'Broken reference — Baserow did not record which field it pointed at')
      +(onShowDeps?' - click to open dependencies':' - open "Edit field…" for details')
    :'';
  return(
    <div ref={setNodeRef||null} style={style} className="flex items-center gap-1 py-0.5 px-1 rounded-lg hover:bg-canvas">
      {isVis&&sortable
        ?<span {...attributes} {...listeners} className="cursor-grab text-fg-faint flex-shrink-0 touch-none"><GripVertical size={12}/></span>
        :<span className="w-3 flex-shrink-0"/>}
      {/* E18-S8: per-widget label removed (display label is global, edited in the field editor). Show the real field name. */}
      <FieldTypeIcon uidt={uidt||'Text'} baseUidt={baseUidt} size={12} className="flex-shrink-0 text-fg-faint" />
      <span className="flex-1 min-w-0 truncate text-xs text-fg-muted" title={title}>{title}</span>
      {issue&&(onShowDeps
        ?<button onClick={e=>{e.stopPropagation();onShowDeps(id);}}
          title={issueTip}
          className="p-0.5 rounded-lg flex-shrink-0 hover:bg-canvas"
          style={{color:issueColor,lineHeight:0}}>
          <AlertTriangle size={12}/>
        </button>
        :<span title={issueTip} className="p-0.5 flex-shrink-0" style={{color:issueColor,lineHeight:0}}>
          <AlertTriangle size={12}/>
        </span>
      )}
      {isVis&&!READONLY_UIDTS.has(uidt)
        ?<button onClick={e=>{e.stopPropagation();onLockToggle?.(id,!locked);}} title={locked?'Unlock editing':'Lock editing'}
            className="p-1 rounded-lg flex-shrink-0 hover:bg-canvas">
            <Pencil size={14} style={{color:locked?'var(--fg-faint)':ACCENT}}/>
          </button>
        :<span className="w-[22px] flex-shrink-0"/>}
      {isVis&&onLocate&&(
        <button onClick={e=>{e.stopPropagation();onLocate(id);}} title="Scroll to column"
          className="p-1 rounded-lg flex-shrink-0 text-fg-faint hover:text-accent transition-colors">
          <Crosshair size={14}/>
        </button>
      )}
      <button onClick={()=>toggle(id)} className={'p-1 rounded-lg flex-shrink-0 transition-colors '+(isVis?'text-accent hover:text-accent':'text-fg-faint hover:text-fg-muted')}>
        {isVis?<Eye size={16}/>:<EyeOff size={16}/>}
      </button>
      <ColumnSettingsPopover
        fieldId={id} fieldTitle={title} uidt={uidt||''} isVis={isVis} fieldSchema={fieldSchema}
        colData={colData} fieldFormat={fieldFormat} locked={!!locked}
        onLockToggle={onLockToggle} onToggle={toggle}
        onColPatch={onColPatch}
        onFormatPatch={onFormatPatch} onFormatReset={onFormatReset}
        linkTableId={linkTableId}
        tableId={tableId}
        forceOpen={forceOpen} onForceClose={onForceClose}
        onCreateFilter={onCreateFilter}
        onEditField={onEditField}
      />
    </div>
  );
}
function SortableColRow(props){
  const sortable=useSortable({id:props.id});
  return <ColRow {...props} sortable={sortable}/>;
}
// [T818] `brokenFor` prop retired: the picker reads the health scan itself
// (useFieldIssues), so EVERY host of this component shows the markers, not just
// Raw Data. `onShowDeps(fieldId)` stays optional — it is the Raw-Data-only
// "click the triangle to open Dependencies" wiring (the modal must be mounted
// outside this popover to outlive its click-away close).
function ColumnsSection({c,ch,tableId,onCreateFilter,onLocate,onShowDeps}){
  const { user } = useAuth();
  const { canEdit: canEditSchema } = useRawAccess(user);
  const issuesByKey = useFieldIssues(tableId);
  const [fields,setFields]=useState([]);
  const [onlyBroken,setOnlyBroken]=useState(false);
  const [openPopoverId,setOpenPopoverId]=useState(null);
  useEffect(()=>{
    const h=e=>setOpenPopoverId(e.detail?.fieldId||null);
    window.addEventListener('edablo:open-column-settings',h);
    return()=>window.removeEventListener('edablo:open-column-settings',h);
  },[]);
  const [search,setSearch]=useState('');
  const [localOrder,setLocalOrder]=useState([]);
  const [localCols,setLocalCols]=useState({});
  const colsRef=useRef({});
  const orderRef=useRef([]);
  const chTimerRef=useRef(null);
  const debouncedCh=()=>{
    if(chTimerRef.current)clearTimeout(chTimerRef.current);
    chTimerRef.current=setTimeout(()=>{
      ch({columns:colsRef.current,colOrder:orderRef.current});
    },150);
  };
  useEffect(()=>{
    if(!tableId)return;
    let alive=true;
    // The panel is only mounted while the user is LOOKING at the column list, so
    // every load here is a hard refresh: drop the cached fields first, or a column
    // created in another window stays invisible. This component fetched once per
    // tableId and never listened for schema changes, so without the invalidation
    // its list could stay wrong for the entire life of the panel -- the 30s TTL
    // never even gets a chance to expire it, because there is no second fetch.
    const load=()=>{
      invalidateTableSchema(tableId);
      getBrFields(tableId)
        .then(r=>{
          if(!alive)return;
          const all=(r?.fields??[]).filter(f=>!f.system&&f.uidt!=='ID');
          setFields(all);
          // T1530: the Code option has to know whether a column paints its own
          // cell, and Location is marked by field_meta rather than by uidt -- a
          // VIRTUAL type on a text column. Same helper the grid uses (T829 S5),
          // never a second reading of the same data. Fail-open: without it the
          // option is offered where it may not work, which is the state before
          // this existed, rather than hidden everywhere.
          getFieldMeta(tableId)
            .then(fm=>{ if(alive) setFields(all.map(f=>applyFieldMeta(f, (fm||{})[f.id]||{}))); })
            .catch(()=>{});
          if(!c.colOrder){
            const hc={};all.forEach(f=>{hc[f.id]={visible:false};});
            const ord=all.map(f=>f.id);
            colsRef.current=hc; orderRef.current=ord;
            setLocalOrder(ord);setLocalCols(hc);
            ch({colOrder:ord,columns:hc});   // widget has NO column config yet -> must persist
          } else {
            const existingSet=new Set(c.colOrder);
            const newFs=all.filter(f=>!existingSet.has(f.id));
            const mergedOrder=[...c.colOrder,...newFs.map(f=>f.id)];
            const mergedCols={...(c.columns??{})};
            newFs.forEach(f=>{mergedCols[f.id]={visible:false};});
            colsRef.current=mergedCols; orderRef.current=mergedOrder;
            setLocalOrder(mergedOrder);setLocalCols(mergedCols);
            // Deliberately NO ch() here. Discovering a new column used to write the
            // merged config straight back, and that config patch re-rendered the
            // whole table just because the user opened the column list -- a visible
            // reload for a change nobody asked for and nobody can see, since new
            // columns arrive hidden. The merge lives in colsRef/orderRef, so the
            // first real toggle persists it; until then there is nothing to save.
          }
        })
        .catch(()=>{});
    };
    load();
    // Same-window schema edits still refresh the open panel in place.
    const onSchema=()=>load();
    window.addEventListener('edablo:schema-changed',onSchema);
    return()=>{alive=false;window.removeEventListener('edablo:schema-changed',onSchema);};
  },[tableId]);   // eslint-disable-line react-hooks/exhaustive-deps
  if(!tableId||!fields.length)return null;

  // --- column visibility ---
  const isVis=id=>colsRef.current[id]?.visible!==false;
  const toggle=id=>{
    const prev=colsRef.current;
    const prevOrder=orderRef.current;
    const wasVis=prev[id]?.visible!==false;
    const nextCols={...prev,[id]:{...(prev[id]??{}),visible:!wasVis}};
    let newOrder=[...prevOrder];
    if(!newOrder.includes(id))newOrder=[...newOrder,id];
    if(!wasVis){
      // T1290: a revealed column lands at its place in the TABLE's field order
      // (`fields`, which the server now hands back in the order of the table's
      // default Raw Data view), NOT at the end of the visible run -- appending
      // meant that ticking N boxes produced the order of CLICKING, which is the
      // one order nobody arranged. Insert before the first visible column that
      // comes after it in that order; fall back to the old append when there is
      // none (or when the field is not in the schema list at all).
      // A drag still wins: it rewrites colOrder wholesale and the columns it
      // moved keep their dragged positions -- only the column being revealed
      // right now is placed by this rule.
      newOrder=newOrder.filter(x=>x!==id);
      const canonIdx=new Map(fields.map((f,i)=>[f.id,i]));
      const myIdx=canonIdx.get(id);
      let at=-1;
      if(myIdx!==undefined){
        for(let i=0;i<newOrder.length;i++){
          const x=newOrder[i];
          if(nextCols[x]?.visible===false)continue;
          const xi=canonIdx.get(x);
          if(xi!==undefined&&xi>myIdx){at=i;break;}
        }
      }
      if(at<0){
        const lastVisIdx=newOrder.reduce((acc,x,i)=>(nextCols[x]?.visible!==false?i:acc),-1);
        at=lastVisIdx+1;
      }
      newOrder.splice(at,0,id);
    }
    colsRef.current=nextCols; orderRef.current=newOrder;
    setLocalCols(nextCols);setLocalOrder(newOrder);
    debouncedCh();
  };

  // --- roles --- (E18-S8/S9d: per-widget role-access removed; field role-access is global via field_meta/FieldEditorModal)

  // --- lock ---
  const onLockToggle=(id,val)=>{
    const nc={...localCols,[id]:{...(localCols[id]??{}),locked:val||undefined}};
    colsRef.current=nc; setLocalCols(nc);ch({columns:nc});
  };

  // --- generic column prop patch (from popover) ---
  const handleColPatch=(id,patch)=>{
    const current=colsRef.current[id]??{};
    const updated={...current};
    Object.entries(patch).forEach(([k,v])=>{
      if(v===undefined)delete updated[k];
      else updated[k]=v;
    });
    const nc={...colsRef.current,[id]:updated};
    colsRef.current=nc; setLocalCols(nc);ch({columns:nc});
  };

  // --- format patches (fieldFormats in view.typeConfig — progress-bar display only) ---
  const viewFieldFormats=c.fieldFormats??{};
  const handleFormatPatch=(id,patch)=>{
    const fmts={...viewFieldFormats};
    const next={...(fmts[id]??{}),...patch};
    Object.keys(next).forEach(k=>{if(next[k]===''||next[k]==null)delete next[k];});
    if(Object.keys(next).length===0)delete fmts[id];
    else fmts[id]=next;
    ch({fieldFormats:fmts});
  };
  const handleFormatReset=(id)=>{
    const fmts={...viewFieldFormats};
    delete fmts[id];
    ch({fieldFormats:fmts});
  };

  // --- drag reorder ---
  const onDragEnd=({active,over})=>{
    if(!over||active.id===over.id)return;
    const visIds=localOrder.filter(id=>isVis(id));
    const from=visIds.indexOf(active.id);
    const to=visIds.indexOf(over.id);
    if(from<0||to<0)return;
    const newVis=arrayMove(visIds,from,to);
    const hidIds=localOrder.filter(id=>!isVis(id));
    const newOrder=[...newVis,...hidIds];
    orderRef.current=newOrder;   // keep ref in sync so a later toggle doesn't clobber the drag reorder
    setLocalOrder(newOrder);
    ch({colOrder:newOrder});
  };

  const q=search.toLowerCase();
  // T202 Faza A / [T818]: health-scan lookup + the "only broken" quick filter.
  // Kept out of the visible/hidden split on purpose -- a broken column is a
  // schema problem, so the filtered view is one flat list regardless of
  // visibility. Both severities count here (T694 established that the unnamed
  // count/rollup breakages are real, just less specific); they differ by colour.
  const issueOf=(id)=>issuesByKey[fieldIssueKey(id)]||null;
  const brokenCount=fields.reduce((n,f)=>n+(issueOf(f.id)?1:0),0);
  const visIds=localOrder.filter(id=>isVis(id));
  const visFields=visIds.map(id=>fields.find(f=>f.id===id)).filter(Boolean);
  // Hidden columns always render in natural field order (decoupled from colOrder)
  // so toggling visibility never reshuffles them and a re-hidden column returns to
  // its sorted place instead of jumping to the top of the hidden list.
  const hidFields=fields.filter(f=>!isVis(f.id));
  const filtered=(search||onlyBroken)
    ?fields.filter(f=>(!search||f.title.toLowerCase().includes(q))&&(!onlyBroken||issueOf(f.id)))
    :null;

  const showAll=()=>{
    if(!fields.length)return;
    const ord=localOrder.length>0?localOrder:fields.map(f=>f.id);
    const nc={...localCols};
    fields.forEach(f=>{nc[f.id]={...(nc[f.id]??{}),visible:true};});
    colsRef.current=nc; orderRef.current=ord;
    setLocalCols(nc);setLocalOrder(ord);ch({columns:nc,colOrder:ord});
  };
  const hideAll=()=>{
    if(!fields.length)return;
    const ord=localOrder.length>0?localOrder:fields.map(f=>f.id);
    const nc={...localCols};
    fields.forEach(f=>{nc[f.id]={...(nc[f.id]??{}),visible:false};});
    colsRef.current=nc; orderRef.current=ord;
    setLocalCols(nc);setLocalOrder(ord);ch({columns:nc,colOrder:ord});
  };

  // [T818] "Edit field…" in the per-column popover. Dispatched as an event
  // rather than mounted here: the setup panel sits in a SmartPortal at zIndex
  // 9400 while FieldEditorModal is fixed at 9000/9001, so a modal mounted
  // INSIDE this tree would open underneath the panel that opened it. The hosts
  // (WidgetConfigPanel for all three widget pickers, RawDataPage for Raw Data)
  // own the mount. Gated on the builder capability, which View-As suppresses.
  const editField=(canEditSchema&&tableId)
    ?(fid)=>{
      const n=parseInt(String(fid).replace(/^field_/,''),10);
      if(Number.isFinite(n)&&n>0)
        window.dispatchEvent(new CustomEvent('edablo:open-field-editor',{detail:{tableId,fieldId:n}}));
    }
    :null;

  const rowProps=(f,vis)=>({
    key:f.id, id:f.id, title:f.title, isVis:vis, uidt:f.uidt, baseUidt:f.base_uidt, fieldSchema:f,
    toggle, locked:!!(localCols[f.id]?.locked), onLockToggle,
    colData:localCols[f.id],
    fieldFormat:viewFieldFormats[f.id],
    onColPatch:(patch)=>handleColPatch(f.id,patch),
    onFormatPatch:(patch)=>handleFormatPatch(f.id,patch),
    onFormatReset:()=>handleFormatReset(f.id),
    linkTableId:f.link_row_table_id,
    tableId,
    forceOpen:openPopoverId===f.id,
    onForceClose:()=>setOpenPopoverId(null),
    onCreateFilter: onCreateFilter || null,
    onLocate: onLocate || null,
    issue: issueOf(f.id),
    onShowDeps: onShowDeps || null,
    onEditField: editField,
  });

  return(
    <div className="space-y-0.5 pt-2 border-t border-line">
      <div className="flex items-center gap-1 pb-1">
        <p className="text-xs font-medium text-fg-faint uppercase tracking-wide flex-1">Columns</p>
        {brokenCount>0&&(
          <button onClick={()=>setOnlyBroken(v=>!v)}
            title={onlyBroken?'Show all columns':`Show only the ${brokenCount} broken column${brokenCount!==1?'s':''}`}
            className="inline-flex items-center gap-1 text-xs px-1.5 py-0.5 rounded-lg border transition-colors"
            style={{color:'#dc2626',borderColor:onlyBroken?'#dc2626':'var(--line)',
                    background:onlyBroken?'rgba(220,38,38,0.10)':'transparent'}}>
            <AlertTriangle size={12}/>{brokenCount}
          </button>
        )}
        <button onClick={showAll} className="text-xs px-1.5 py-0.5 rounded-lg border border-line text-fg-muted hover:border-accent/60 hover:text-accent transition-colors">Show all</button>
        <button onClick={hideAll} className="text-xs px-1.5 py-0.5 rounded-lg border border-line text-fg-muted hover:border-accent/60 hover:text-accent transition-colors">Hide all</button>
      </div>
      <div className="relative mb-1.5">
        <Search size={12} className="absolute left-1.5 top-1/2 -translate-y-1/2 text-fg-faint"/>
        <input autoFocus value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search columns..."
          className="w-full pl-6 pr-6 py-0.5 text-xs border border-line rounded-lg bg-surface focus:outline-none focus:border-accent/60"/>
        {search&&<button onClick={()=>setSearch('')} className="absolute right-1.5 top-1/2 -translate-y-1/2 text-fg-faint hover:text-fg-2"><X size={12}/></button>}
      </div>
      {!filtered
        ?<><DndContext collisionDetection={closestCenter} onDragEnd={onDragEnd}>
            <SortableContext items={visIds} strategy={verticalListSortingStrategy}>
              {visFields.map(f=><SortableColRow {...rowProps(f,true)}/>)}
            </SortableContext>
          </DndContext>
          {hidFields.length>0&&<>
            <div className="flex items-center gap-1 my-1">
              <div className="flex-1 h-px bg-surface-2"/>
              <span className="text-xs text-fg-faint">hidden</span>
              <div className="flex-1 h-px bg-surface-2"/>
            </div>
            {hidFields.map(f=><ColRow {...rowProps(f,false)}/>)}
          </>}
        </>
        :filtered.length
          ?filtered.map(f=><ColRow {...rowProps(f,isVis(f.id))}/>)
          :<p className="text-xs text-fg-faint italic px-1">
             {onlyBroken&&!search?'No broken columns.':'No columns match.'}
           </p>
      }
    </div>
  );
}
export default ColumnsSection;
