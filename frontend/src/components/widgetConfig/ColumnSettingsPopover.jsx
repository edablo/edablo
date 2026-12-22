// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/ColumnSettingsPopover.jsx
// Unified per-column settings popover: visible, lock, format (this view) + Arrange (session) + global field actions.
// E18-S8: per-widget Label (customLabel) and per-widget "Visible to roles" (visibleTo) removed.
// T264 (partial E18-S8 revert, the maintainer 2026-07-29): per-widget Label RESTORED — chain is
//   LOCAL customLabel > GLOBAL field_meta displayLabel > field title; empty local = inherit.
//   visibleTo stays removed (role-access remains global-only).
// E18-S9d: GlobalRoleAccess (Shield) + per-view checkbox/rating style pickers removed.
//   Role-access = ONLY in FieldEditorModal. Style = ONLY in FieldEditorModal.
//   Toggle renamed: "Visible" → "Show in this view".
// Triggered by the gear icon in ColumnsSection ColRow.
import { useState, useRef, useEffect } from 'react';
import CodeColumnCfg from './CodeColumnCfg';   // T1530
import { COMPUTED_UIDTS } from '../../utils/readOnlyFields';   // T1364
import { Settings2, RotateCcw, Pencil, Eye, Trash2, Workflow, ChevronLeft, ChevronRight, Copy, Filter, ListFilter, Key, Pin, PinOff, ArrowDownAZ, ArrowDownZA, Layers } from 'lucide-react';
import { ACCENT } from '../../constants';
import { resolveProgressMode } from '../../utils/progressColor';
import SmartPortal from '../SmartPortal';
import LinkFilterModal from './LinkFilterModal';
import LinkMiniatureBuilder from './LinkMiniatureBuilder';
import AddLinkedOverrideCfg from './AddLinkedOverrideCfg';   // T2332
import { useAuth } from '../../context/AuthContext';
import { selectCls } from '../fieldDensity';
import { HelpTip } from '../../help/HelpText';               // T1112: shared help registry
import { canBuild } from '../../utils/roles';   // T2416

const NUM_UIDTS  = new Set(['Currency','Decimal','Number','Percent','FormulaNumber']);
const LINK_UIDTS = new Set(['Links','LinkToAnotherRecord']);
// T1364: shared reading (was byte-identical in two files).
const READONLY_UIDTS = COMPUTED_UIDTS;

const SEL_CLS = selectCls('inline', 'text-fg-2');

function Sel({value,onChange,options,className}){
  return(
    <select value={value??''} onChange={e=>onChange(e.target.value)} className={className||SEL_CLS}>
      {options.map(o=><option key={o.v} value={o.v}>{o.l}</option>)}
    </select>
  );
}
function Row({label,children}){
  return(
    <div className="flex items-center gap-2">
      <span className="text-xs text-fg-faint w-14 flex-shrink-0">{label}</span>
      {children}
    </div>
  );
}
function Divider(){return <div className="h-px bg-surface-2 my-1.5"/>; }
function SectionLabel({children}){return <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide mb-1">{children}</p>;}
// E18-S6: top-level group header — bolder/darker than SectionLabel so the menu
// zones (session actions / this view / field everywhere) read as distinct.
// `hint` teaches scope: "this widget only" (local) vs "all views" (global).
function GroupHeader({children,hint}){
  return(
    <div className="flex items-baseline gap-1.5 mb-0.5">
      <span className="text-xs font-bold text-fg-2 uppercase tracking-wide">{children}</span>
      {hint&&<span className="text-2xs text-fg-faint normal-case">· {hint}</span>}
    </div>
  );
}
function Toggle({checked,onChange,label,disabled=false,title}){
  return(
    <button type="button" disabled={disabled} title={title} onClick={()=>{ if(!disabled) onChange(!checked); }}
      className={`flex items-center justify-between w-full px-2 py-1.5 rounded-lg text-xs transition-colors ${disabled?'opacity-60 cursor-not-allowed':''} ${checked?'text-accent bg-accent-bg':'text-fg-2 hover:bg-canvas'}`}>
      <span>{label}</span>
      <span className={`w-7 h-4 rounded-full relative transition-colors flex-shrink-0 ${checked?'bg-accent':'bg-surface-2'}`}>
        <span className={`absolute top-0.5 w-3 h-3 rounded-full bg-surface shadow-sm transition-all ${checked?'left-3.5':'left-0.5'}`}/>
      </span>
    </button>
  );
}

// T2332: the "Linked records" block of the popover, lifted out unchanged plus the
// "+ New" row. It owns its filter-modal state and reads only what is passed in;
// the host function was at its size cap.
function LinkedColSection({colData,onColPatch,mayBuild,linkTableId,tableId,fieldTitle,fieldSchema}){
  const [filterOpen,setFilterOpen]=useState(false);
  const _lf=colData?.linkFilter;
  const hasLinkFilter=!!(_lf&&Array.isArray(_lf.conditions)&&_lf.conditions.length);
  const linkFilterCount=hasLinkFilter?_lf.conditions.length:0;
  const _mc=colData?.linkMiniatureConfig??{};
  return (
  <div className="space-y-1.5">
    <SectionLabel>Linked records</SectionLabel>
    <Row label="Picker">
      <Sel value={colData?.linkDisplay||'list'}
        options={[{v:'list',l:'List'},{v:'miniatures',l:'Cards'}]}
        onChange={v=>onColPatch({linkDisplay:(v&&v!=='list')?v:undefined})}/>
    </Row>
    {mayBuild&&(
      <div className="flex items-center">
        <Toggle checked={colData?.aiSuggest===true} onChange={v=>onColPatch({aiSuggest:v?true:undefined})}
          label="AI suggest"/>
        {/* T1112: the wording lives in help/registry.js under
            link.pickerSearchAi -- the same entry the linked-widget
            and record-form configs read. Three hand-written copies
            had already drifted (one claimed ~1s, two did not). */}
        <HelpTip id="link.pickerSearchAi" />
      </div>
    )}
    <Row label="Filter">
      <button type="button" onClick={()=>setFilterOpen(true)} title="Narrow which records can be picked in THIS widget (ANDed with the field's global filter)"
        className="flex items-center gap-1.5 px-2 py-1 text-xs rounded-lg border transition-colors hover:border-accent/60"
        style={hasLinkFilter?{color:ACCENT,borderColor:ACCENT}:{borderColor:'var(--line)'}}>
        <Filter size={12}/>{hasLinkFilter?`Filtered \u00b7 ${linkFilterCount}`:'Set filter'}
      </button>
    </Row>
    {/* T2332: "+ New from picker" keeps its DEFAULT on the field; this
        column may only narrow it (inherit / off / a subset of roles). */}
    <Row label="+ New">
      <div className="flex-1 min-w-0">
        <AddLinkedOverrideCfg field={fieldSchema} value={colData?.addLinked}
          onChange={v=>onColPatch({addLinked:v})}/>
      </div>
    </Row>
    {filterOpen&&(
      <LinkFilterModal tableId={linkTableId} sourceTableId={tableId} value={colData?.linkFilter} fieldTitle={fieldTitle}
        onChange={v=>onColPatch({linkFilter:(v&&Array.isArray(v.conditions)&&v.conditions.length)?v:undefined})}
        onClose={()=>setFilterOpen(false)}/>
    )}
    {colData?.linkDisplay==='miniatures'&&linkTableId&&(
      <LinkMiniatureBuilder tableId={linkTableId} value={_mc} onChange={mc=>onColPatch({linkMiniatureConfig:mc})}/>
    )}
  </div>
  );
}

export default function ColumnSettingsPopover({
  fieldId,fieldTitle,uidt,isVis,
  fieldSchema=null,                      // T1530: carries field_meta.location -- see the Code section

  colData,fieldFormat,locked,
  inheritedLabel=null,                   // T264: value an empty local Label inherits (global displayLabel > title)
  onLockToggle,onToggle,
  onColPatch,onFormatPatch,onFormatReset,
  linkTableId,
  forceOpen,onForceClose,
  hideTrigger,externalAnchor,
  onEditField=null,onDeleteField=null,   // E12 S1: database schema actions (owner, DEV)
  selCount=0,onDeleteSelected=null,      // T1091 S2/S6: header multi-selection group actions
  onShowDependencies=null,               // E12-display D3: where-used (browse)
  onInsertLeft=null,onInsertRight=null,  // E12-display D4: insert field left/right (canEditSchema)
  onDuplicate=null,                      // E12-display D4: duplicate field (canEditSchema)
  onCreateFilter=null,                   // E12-display D4: add condition on this field (canBrowse)
  onSetPrimary=null,                     // set this field as primary (owner, raw data)
  isPrimary=false,                       // true when this field is already primary
  onSetFreezeUpToHere=null,             // extend frozen panel to include this column
  onResetFreeze=null,                    // reset frozen panel back to primary only
  isFrozenEnd=false,                     // true when this column is the last frozen column
  tableId=null,                          // host table (for schema actions)
  onSortAsc=null,onSortDesc=null,        // E18-S6: session sort (null when allowUserSort off)
  onGroupBy=null,                        // E18-S6: session group-by (null when allowUserGrouping off)
  rawColMenu=false,                      // Raw Data rules: lock primary's "Show in this view" ON + hide "Allow editing"
  editMode=true,                         // E18-S6: dev+owner edit surface. When false (plain user or
                                         // View-As preview) ALL config zones (This view + Field everywhere)
                                         // are hidden — only the capability-gated Arrange zone shows.
}){
  const [open,setOpen]=useState(false);
  useEffect(()=>{ if(forceOpen)setOpen(true); },[forceOpen]);
  const btnRef=useRef(null);
  const ff=fieldFormat??{};
  const formatDirty=Object.keys(ff).length>0;

  // T101-S6: LOCAL (per-widget) picker filter -- AND-combined server-side with
  // the field's GLOBAL field_meta.linkFilter (the global one stays superordinate;
  // this layer only narrows it further for THIS widget).
  // T74: "AI suggest" enable is owner-only (cost control) -- real role, the
  // popover only renders on the dev/owner edit surface anyway.
  const { user } = useAuth();
  const mayBuild = canBuild(user);   // T2416: owner or designer (AI suggest is a builder setting)

  // T264: LOCAL per-view label draft. Committed on blur AND on popover close
  // (click-outside/Escape unmounts without firing input blur, so the close path
  // must flush too). Committing an empty/whitespace value DELETES the key ->
  // the column inherits the global displayLabel > title again. Re-synced when
  // the single popover instance is re-anchored to another column.
  const [labelDraft,setLabelDraft]=useState(colData?.customLabel??'');
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(()=>{ setLabelDraft(colData?.customLabel??''); },[fieldId,open]);
  const commitLabel=()=>{
    const v=labelDraft.trim();
    if(v!==String(colData?.customLabel??'')) onColPatch({customLabel:v||undefined});
  };

  return(
    <>
      {!hideTrigger && (
        <button ref={btnRef} type="button" onClick={()=>setOpen(o=>!o)} title="Column settings"
          className={`p-1 rounded-lg flex-shrink-0 transition-colors ${open?'text-accent':'text-fg-faint hover:text-fg-2'}`}>
          <Settings2 size={14}/>
        </button>
      )}
      {open&&(
        <SmartPortal anchor={hideTrigger ? externalAnchor : btnRef} placement="bottom-end" onClose={()=>{ commitLabel(); setOpen(false); onForceClose?.(); }} zIndex={10100}>
          {/* T870: opt into SmartPortal's computed available space (--sp-max-h, see
              SmartPortal.jsx size() middleware / T316) — without it, tall content
              (esp. Links fields: This view + Linked records + LinkMiniatureBuilder's
              Preview/Photo/Row config) overflowed the viewport with no way to scroll. */}
          <div className="bg-popover border border-line rounded-xl shadow-menu p-3 space-y-2"
            style={{minWidth:240,maxWidth:280,maxHeight:'var(--sp-max-h, 85vh)',overflowY:'auto'}} onMouseDown={e=>e.stopPropagation()}>

            {/* ── T1091 S2/S6: group actions for a header multi-selection. Sits at
                 the TOP because when several columns are selected it is the reason
                 the menu was opened; everything below still acts on the ONE field
                 that was right-clicked, which is why this label spells out the
                 count. Absent (null handler) whenever the selection is 0 or 1. ── */}
            {selCount>1&&onDeleteSelected&&(<>
              <GroupHeader hint={`${selCount} columns`}>Selection</GroupHeader>
              <div className="space-y-0.5">
                <button type="button"
                  onClick={()=>{ setOpen(false); onForceClose?.(); onDeleteSelected(); }}
                  className="w-full flex items-center gap-2 px-2 py-1.5 text-xs rounded-lg transition-colors text-left hover:bg-canvas"
                  style={{color:'#dc2626'}}>
                  <Trash2 size={14}/> Delete {selCount} fields…
                </button>
              </div>
              <Divider/>
            </>)}

            {/* ── Session actions (E18-S6) — operate on the live grid for THIS
                 session only. Each renders ONLY when the widget grants the
                 matching user capability (handler is null upstream when off):
                 sort → allowUserSort, group → allowUserGrouping, filter →
                 user-filter button. Absent in the plain WCP gear (no handlers).
                 Order = Group, Filter, Sort — matches the widget toolbar. ── */}
            {(onSortAsc||onSortDesc||onGroupBy||onCreateFilter)&&(<>
              <GroupHeader hint="this session">Arrange</GroupHeader>
              <div className="space-y-0.5">
                {onGroupBy&&(
                  <button type="button" onClick={()=>{ setOpen(false); onForceClose?.(); onGroupBy(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <Layers size={14}/> Group by this field
                  </button>
                )}
                {onCreateFilter&&(
                  <button type="button" onClick={()=>{ setOpen(false); onForceClose?.(); onCreateFilter(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <ListFilter size={14}/> Filter by this field
                  </button>
                )}
                {onSortAsc&&(
                  <button type="button" onClick={()=>{ setOpen(false); onForceClose?.(); onSortAsc(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <ArrowDownAZ size={14}/> Sort A→Z
                  </button>
                )}
                {onSortDesc&&(
                  <button type="button" onClick={()=>{ setOpen(false); onForceClose?.(); onSortDesc(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <ArrowDownZA size={14}/> Sort Z→A
                  </button>
                )}
              </div>
              {editMode&&<Divider/>}
            </>)}

            {/* ── THIS VIEW — per-widget DEV settings (editMode only); changing them
                 affects only this widget. A plain user / View-As preview gets just the
                 capability-gated Arrange zone above and nothing here. ── */}
            {editMode&&(<>
            <GroupHeader hint="this widget only">This view</GroupHeader>

            {/* Label (this view) — T264 LOCAL override. Placeholder shows the
                inherited value (global field_meta displayLabel > field title);
                clearing the input restores inheritance. Hidden in Raw Data
                (truth mode: real field names only). */}
            {!rawColMenu&&(
              <div className="space-y-1 pb-0.5">
                <SectionLabel>Label <span className="normal-case font-normal text-fg-faint">(this view)</span></SectionLabel>
                <input value={labelDraft}
                  onChange={e=>setLabelDraft(e.target.value)}
                  onBlur={commitLabel}
                  onKeyDown={e=>{ if(e.key==='Enter') e.target.blur(); }}
                  placeholder={inheritedLabel||fieldTitle||''}
                  className="w-full text-xs border border-line rounded-lg px-1.5 py-1 bg-surface text-fg-2 placeholder:text-fg-faint focus:border-accent outline-none"/>
              </div>
            )}

            {/* Show in this view + Lock toggles */}
            <div className="space-y-0.5">
              <Toggle checked={isVis} onChange={()=>onToggle(fieldId)}
                disabled={rawColMenu&&isPrimary}
                title={rawColMenu&&isPrimary?'Primary field — always visible':undefined}
                label={<span className="flex items-center gap-1.5"><Eye size={12} style={{color:isVis?ACCENT:"var(--fg-faint)"}}/>Show in this view</span>}/>
              {/* "Allow editing" lock is hidden in Raw Data (rawColMenu): the raw
                  editor is fully editable by design, so a per-column lock is
                  meaningless there. */}
              {!rawColMenu&&(READONLY_UIDTS.has(uidt)
                ?<div className="flex items-center gap-2 px-2 py-1.5"><Pencil size={12} style={{color:'var(--fg-faint)'}}/><span className="text-xs text-fg-faint">Read-only field</span></div>
                :<Toggle checked={!locked} onChange={val=>onLockToggle(fieldId,!val)}
                  label={<span className="flex items-center gap-1.5"><Pencil size={12} style={{color:!locked?ACCENT:'var(--fg-faint)'}}/>Allow editing</span>}/>
              )}
            </div>

            {/* Freeze columns. Raw Data: per-browser count, primary stays frozen. T1941:
                a widget writes its view's frozenCols (every reader), unfreezes to none. */}
            {((onSetFreezeUpToHere&&!isFrozenEnd)||(onResetFreeze&&isFrozenEnd&&(!isPrimary||!rawColMenu)))&&(
              <div className="space-y-0.5 pt-0.5">
                {onSetFreezeUpToHere&&!isFrozenEnd&&(
                  <div className="flex items-center"><button type="button" onClick={()=>{ setOpen(false); onForceClose?.(); onSetFreezeUpToHere(fieldId); }}
                    className="flex-1 min-w-0 flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <Pin size={14}/> Freeze up to here
                  </button><HelpTip id="table.freeze" /></div>
                )}
                {onResetFreeze&&isFrozenEnd&&(!isPrimary||!rawColMenu)&&(
                  <button type="button" onClick={()=>{ setOpen(false); onForceClose?.(); onResetFreeze(); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <PinOff size={14}/> Unfreeze from here
                  </button>
                )}
              </div>
            )}

            {/* Progress bar — per-view DISPLAY MODE only (Value / Bar / Bar+value).
                The bar appearance (colours + max) is a GLOBAL field property edited
                in FieldEditorModal. Shown in Raw Data too (per Raw Data saved view). */}
            {NUM_UIDTS.has(uidt)&&(<>
              <Divider/>
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <SectionLabel>Progress <span className="normal-case font-normal text-fg-faint">(this view)</span></SectionLabel>
                  {formatDirty&&<button type="button" onClick={onFormatReset} title="Reset" className="text-fg-faint hover:text-accent mb-1"><RotateCcw size={12}/></button>}
                </div>
                <Row label="Show as">
                  <Sel value={resolveProgressMode(ff)}
                    options={[{v:'value',l:'Value'},{v:'bar',l:'Bar'},{v:'barValue',l:'Bar + value'}]}
                    onChange={v=>onFormatPatch({progressMode:v})}/>
                </Row>
              </div>
            </>)}

            <CodeColumnCfg uidt={uidt} colData={colData} fieldSchema={fieldSchema}
              SectionLabel={SectionLabel} Divider={Divider} onColPatch={onColPatch}/>

            {/* Attachment */}
            {uidt==='Attachment'&&(<>
              <Divider/>
              <div className="space-y-1.5">
                <SectionLabel>Attachment</SectionLabel>
                <Row label="Mode">
                  <Sel value={colData?.attachmentDisplayMode??'thumbnails'}
                    options={[{v:'thumbnails',l:'Thumbnails'},{v:'list',l:'List'}]}
                    onChange={v=>onColPatch({attachmentDisplayMode:v||undefined})}/>
                </Row>
              </div>
            </>)}

            {/* Link row — per-widget: picker display (List/Cards) + LOCAL picker
                filter (T101-S6, the maintainer 2026-07-02: dual-layer restored). The LOCAL
                filter is AND-combined server-side with the field's GLOBAL
                field_meta.linkFilter (FieldEditorModal) — global superordinate,
                local only narrows. "+New from picker": default on the field,
                narrowed per column since T2332 (AddLinkedOverrideCfg). Hidden
                in Raw Data (rawColMenu): display mode is meaningless there and
                the synthetic client-side envelope breaks the filter round-trip
                (known "Add condition" bug) — the global filter covers Raw Data. */}
            {LINK_UIDTS.has(uidt)&&!rawColMenu&&(<>
              <Divider/>
              <LinkedColSection colData={colData} onColPatch={onColPatch} mayBuild={mayBuild} linkTableId={linkTableId}
                tableId={tableId} fieldTitle={fieldTitle} fieldSchema={fieldSchema}/>
            </>)}

            {/* E18-S10: "Allow negative values" removed — negative is a GLOBAL
                native field property (number_negative), edited in FieldEditorModal
                ("Edit field…") and enforced server-side. */}

            {/* T101-S2: "Allow adding options inline" removed — the select "+New
                value" affordance is now a GLOBAL field property (allowAddOptions),
                edited in FieldEditorModal ("Edit field…"), role-gated by addRoles
                and enforced server-side (add_select_option). */}


            {/* Lookup: E18-S10 — "Sort A→Z" removed (now global sortAlphabetically in FieldEditorModal) */}
            </>)}

            {/* E12 S1 — schema actions on the real Baserow field (owner, DEV).
                This popover is the surface people actually open on a column
                header (right-click / gear) — the schema entry points live here
                so edit/delete are discoverable.
                E18-S9d: GlobalRoleAccess (Shield) removed — role-access edited
                ONLY in FieldEditorModal ("Edit field…"). */}
            {editMode&&(onEditField||onDeleteField||onShowDependencies||onInsertLeft||onInsertRight||onDuplicate||onSetPrimary)&&/^field_\d+$/.test(String(fieldId))&&(<>
              <Divider/>
              <div className="space-y-0.5">
                <GroupHeader hint="all views">Field — everywhere</GroupHeader>
                {onInsertLeft&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onInsertLeft(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <ChevronLeft size={14}/> Insert field left
                  </button>
                )}
                {onInsertRight&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onInsertRight(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <ChevronRight size={14}/> Insert field right
                  </button>
                )}
                {onDuplicate&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onDuplicate(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <Copy size={14}/> Duplicate field
                  </button>
                )}
                {onShowDependencies&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onShowDependencies(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <Workflow size={14}/> Show dependencies…
                  </button>
                )}
                {onSetPrimary&&!isPrimary&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onSetPrimary(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <Key size={14}/> Set as primary field
                  </button>
                )}
                {isPrimary&&onSetPrimary&&(
                  <div className="flex items-center gap-2 px-2 py-1.5 text-xs text-fg-faint select-none">
                    <Key size={14}/> Primary field
                  </div>
                )}
                {onEditField&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onEditField(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs text-fg-2 hover:bg-canvas rounded-lg transition-colors text-left">
                    <Pencil size={14}/> Edit field…
                  </button>
                )}
                {onDeleteField&&(
                  <button type="button"
                    onClick={()=>{ setOpen(false); onForceClose?.(); onDeleteField(fieldId); }}
                    className="w-full flex items-center gap-2 px-2 py-1.5 text-xs rounded-lg transition-colors text-left hover:bg-canvas"
                    style={{color:'#dc2626'}}>
                    <Trash2 size={14}/> Delete field…
                  </button>
                )}
              </div>
            </>)}

          </div>
        </SmartPortal>
      )}
    </>
  );
}
