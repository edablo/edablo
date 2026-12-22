// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/RecordDetailDisplayCfg.jsx
// Extracted 1:1 from DisplayTabs.jsx (AUD-13); re-exported there for back-compat.
import { useEffect, useRef, useState } from "react";
import { F, FS, NEW_PICK, PLACEHOLDER } from "../PanelPrimitives";
import HeightModeControl from "../HeightModeControl";
import SmartPortal from "../../SmartPortal";
import { getBrRowOptions } from "../../../api/baserow";
import { getRecordLayouts } from "../../../api/builder";
import { Settings2, X } from "lucide-react";

// T959: "Pinned row" picker -- search the table's own rows by their primary
// field and bind ONE (config-time control; designers do not know raw row ids).
// Options come from /rows/options; the saved id's label is resolved via the
// same endpoint's `ids` union, so a stored pin never shows as a bare number.
function PinnedRowPicker({ tableId, value, onChange }) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [options, setOptions] = useState([]);
  const [loading, setLoading] = useState(false);
  const [label, setLabel] = useState(null);
  const btnRef = useRef(null);
  const inputRef = useRef(null);

  // Resolve the saved pin's label (also confirms the row still exists).
  useEffect(() => {
    if (!tableId || !value) { setLabel(null); return; }
    let alive = true;
    getBrRowOptions(tableId, '', [value])
      .then(r => {
        if (!alive) return;
        const hit = (Array.isArray(r) ? r : []).find(o => String(o.id) === String(value));
        setLabel(hit ? hit.label : null);
      })
      .catch(() => { if (alive) setLabel(null); });
    return () => { alive = false; };
  }, [tableId, value]);

  useEffect(() => {
    if (!open || !tableId) return;
    setLoading(true);
    getBrRowOptions(tableId, search)
      .then(r => setOptions(Array.isArray(r) ? r : []))
      .catch(() => setOptions([]))
      .finally(() => setLoading(false));
  }, [open, search, tableId]);

  useEffect(() => { if (open && inputRef.current) inputRef.current.focus(); }, [open]);

  return (
    <div className="relative">
      <div className="flex items-center gap-1.5">
        <button ref={btnRef} onClick={() => setOpen(v => !v)}
          className="flex-1 min-w-0 text-left text-sm px-3 py-2 border border-line rounded-lg bg-surface hover:border-accent/60 focus:outline-none truncate">
          {value
            ? <span className="text-fg">{label ?? `#${value}`}<span className="text-fg-faint text-xs"> · #{value}</span></span>
            : <span className="text-fg-faint">Pick a record…</span>}
        </button>
        {value != null && value !== '' && (
          <button onClick={() => onChange(undefined)} title="Clear pinned record"
            className="shrink-0 p-1.5 rounded-lg border border-line text-fg-faint hover:text-red-400 hover:border-red-300">
            <X size={12} />
          </button>
        )}
      </div>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div style={{ width: '256px' }} className="bg-popover border border-line rounded-xl shadow-menu" data-dropdown-keep="true">
            <div className="p-2 border-b border-line">
              <input ref={inputRef} value={search} onChange={e => setSearch(e.target.value)}
                placeholder="Search records..." type="text"
                className="w-full text-xs px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent" />
            </div>
            <div className="max-h-44 overflow-y-auto">
              {loading && <p className="text-xs text-fg-faint px-3 py-2">Loading...</p>}
              {!loading && options.length === 0 && (
                <p className="text-xs text-fg-faint px-3 py-2">No records found</p>
              )}
              {!loading && options.map(opt => (
                <button key={opt.id}
                  onClick={() => { onChange(opt.id); setOpen(false); setSearch(''); }}
                  className="w-full text-left px-3 py-1.5 text-xs hover:bg-accent-bg hover:text-accent-strong transition-colors truncate block">
                  {opt.label} <span className="text-fg-faint">#{opt.id}</span>
                </button>
              ))}
            </div>
          </div>
        </SmartPortal>
      )}
    </div>
  );
}

// Record-detail view display config (E1 S6). tableId + developer filter live in
// the Shared (Data/Filters) sections; here we pick the record source and which
// record layout to render. Keys land in view.typeConfig via applyEnvelopeChange,
// exactly where widgets/RecordDetailView.jsx reads them.
const REC_SOURCES = [{v:'firstOfFilter',l:'First of filter'},{v:'pinned',l:'Pinned row'}];
function RecordDetailDisplayCfg({c,ch,fullBleed=false}){
  const tableId=c.tableId;
  // T935: three-state -- null = NOT LOADED YET (or a failed read), [] = this
  // table genuinely has no layouts. Only the latter may be reported as "none";
  // one 401 blink used to paint every existing layout as missing. Same shape as
  // InteractionsTab.RecordLayoutControl / MasterDetailConfig.LayoutPicker.
  const [layouts,setLayouts]=useState(null);
  useEffect(()=>{
    setLayouts(null);                       // never judge the pin against the PREVIOUS table's list
    if(!tableId){ setLayouts([]); return; }
    let alive=true;
    const load=()=>getRecordLayouts(tableId)
      .then(r=>{ if(alive) setLayouts(Array.isArray(r?.layouts)?r.layouts:null); })
      .catch(()=>{ if(alive) setLayouts(null); });
    load();
    // The manager saves in a modal on top of this panel; without this the new
    // layout stays invisible until the config panel is closed and reopened.
    const onChanged=(e)=>{ if(String(e.detail?.tableId)===String(tableId)) load(); };
    window.addEventListener('edablo:record-layouts-changed', onChanged);
    return ()=>{ alive=false; window.removeEventListener('edablo:record-layouts-changed', onChanged); };
  },[tableId]);
  if(!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;
  const src=c.recordSource??'firstOfFilter';
  // Same gear as every other layout picker in the panel: opens the record
  // layouts manager for this table (host is mounted page-side for owners, and
  // InterfacePage suppresses the WCP outside-click close while it is open).
  const openLayouts=()=>window.dispatchEvent(
    new CustomEvent('edablo:open-record-layouts',{detail:{tableId,initialKind:'layouts'}}));
  const cur=c.recordLayoutId??'';
  const selLayout=(layouts??[]).find(l=>l.layoutId===cur)||null;
  // T910: no "(no layout)" pseudo-entry -- an unset picker shows the placeholder
  // (which disappears once a choice is made) and NEW_PICK opens the manager
  // instead of writing a value.
  const layoutOpts=[
    ...(cur?[]:[{value:'',label:PLACEHOLDER}]),
    ...(layouts??[]).map(l=>({value:l.layoutId,label:l.name||l.layoutId})),
    {value:NEW_PICK,label:'+ New layout'},
  ];
  return(
    <div className="space-y-3 pt-3 border-t border-line">
      <F label="Record source">
        <div className="flex gap-1.5">
          {REC_SOURCES.map(o=>(<button key={o.v} onClick={()=>ch({recordSource:o.v})}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors '+(src===o.v?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>{o.l}</button>))}
        </div>
        <p className="text-xs text-fg-faint mt-1">First of filter uses the Shared filter; no filter = the first record of the table. Pinned binds one fixed row.</p>
      </F>
      {src==='pinned' && (
        <F label="Pinned record">
          <PinnedRowPicker tableId={tableId} value={c.pinnedRowId??null}
            onChange={v=>ch({pinnedRowId:v??undefined})}/>
        </F>
      )}
      <F label="Record layout"
        aux={<button type="button" onClick={openLayouts} title="Manage layouts"
          className="text-fg-faint hover:text-fg-2"><Settings2 size={14}/></button>}>
        {/* T968 S2 density + the T935 orphan guard come from FS/<Select>; the
            bespoke SearchableSelect here had neither and stood a head taller
            than every other control in the panel. */}
        <FS value={cur} settled={layouts!==null}
          onChange={v=>{ if(v===NEW_PICK){ openLayouts(); return; } ch({recordLayoutId:v||undefined}); }}
          options={layoutOpts}/>
        {/* T935: name a dead pin instead of silently painting it with a label. */}
        {layouts!==null && cur && !selLayout && (
          <p className="text-xs text-red-600 leading-snug mt-1">This widget points at a layout that no longer exists &mdash; nothing will render until you pick one.</p>
        )}
        {layouts!==null && layouts.length===0 && (
          <p className="text-xs text-accent mt-1">No layouts yet &mdash; use the gear (or &quot;+ New layout&quot;) to design one.</p>
        )}
      </F>
      {/* T959: shared Auto/Fixed widget height; Auto default (a record layout has
          a natural height -- the old fixed cell clipped it). Full bleed shows the
          fills-the-page hint instead (control gated inside HeightModeControl). */}
      <HeightModeControl c={c} ch={ch} defaultAuto fullBleed={fullBleed} />
    </div>
  );
}

export default RecordDetailDisplayCfg;
