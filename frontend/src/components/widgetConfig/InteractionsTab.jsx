// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/InteractionsTab.jsx
// T81 S7 (AUD-13 finish): InteractionsTab (per view-type user-action toggles)
// + its RecordLayoutControl companion, relocated 1:1 from DisplayTabs.jsx.
// DisplayTabs re-exports both, so every existing importer keeps working.
import { sectionLabel, viewsOf } from '../../utils/recordViews';   // T684
import { hrefRefusal } from '../../utils/safeUrl';   // T2448: say why a link is not used
import { useState, useEffect, Fragment } from 'react';
import { F, FI, Toggle, RolePicker, MiniSelect, PickerRow, NEW_PICK, PLACEHOLDER } from './PanelPrimitives';   // T1053 S7: F + FI for the image branch
import { getRecordLayouts, getManualOrders, getRecordForms } from '../../api/builder';
import { resolveAddActions, writeAddActions } from '../../utils/addActions';   // T302
import PdfSettingsBlock from '../PdfSettingsBlock';        // T839: per-widget export settings
import PdfNameField from '../PdfNameField';               // T839: CSV/XLSX name template
import { pdfFromWidget } from '../../utils/pdfConfig';     // T839
import {
  Search, Layers, Grid3x3, Funnel, ArrowUpDown, AlignJustify,
  Sigma, Settings2, FoldHorizontal, FileUp, FileDown, Printer, LayoutList,
  SquareArrowOutUpRight, BookmarkPlus,
} from 'lucide-react';
import StatJumpTarget from './StatJumpTarget';             // T859: page/section/widget/view target
import { interactionsFor } from './interactions';           // T1477: which interactions a type has, declared next to the type
import { HelpTip } from '../../help/HelpText';             // T1112: shared help registry

export function RecordLayoutControl({c,ch}){
  const tableId = c.tableId;
  // T935: three-state (null = not loaded yet), so the picker can tell "this table
  // has no layouts" from "the list has not arrived" -- only the former makes a
  // pinned-but-absent id an error worth shouting about. Same shape as
  // AddFormPicker / PublicLinkFormPicker below (and T897 in the manager).
  const [layouts,setLayouts] = useState(null);
  // T910: this used to auto-PUT a layout named "New layout" and bind it when the
  // table had none -- an artifact nobody asked for. It now just reports what
  // exists; creating is an explicit act via "+ New layout".
  useEffect(()=>{
    setLayouts(null);                       // T935: never judge a pin against the PREVIOUS table's list
    if(!tableId){ setLayouts([]); return; }
    let alive = true;
    const load = async ()=>{
      try{
        const res = await getRecordLayouts(tableId);
        if(!alive) return;
        // T935: a response without the expected array is a FAILED read, not an
        // empty table -- and a failed read must stay UNKNOWN (null), or one 401
        // blink would report every existing layout as missing (T897/T928 in the
        // UI: the gate stands idle rather than accusing).
        setLayouts(Array.isArray(res?.layouts)?res.layouts:null);
      }catch(e){ if(alive) setLayouts(null); }
    };
    load();
    const onChanged = (e)=>{ if(String(e.detail?.tableId)===String(tableId)) load(); };
    window.addEventListener('edablo:record-layouts-changed', onChanged);
    return ()=>{ alive=false; window.removeEventListener('edablo:record-layouts-changed', onChanged); };
  },[tableId]);
  const openLayouts = ()=>window.dispatchEvent(new CustomEvent('edablo:open-record-layouts',{detail:{tableId,initialKind:'layouts'}}));
  // T248: titled sections of the CHOSEN layout -> optional "open at section"
  // deep-link (expand + scroll on open). Sections-mode reads sections[].header;
  // legacy flat layouts read section_header widgets in grid order.
  // T910: strictly the chosen layout -- it used to fall back to the default/first
  // one, offering sections belonging to a layout this widget does not open.
  const _selLayout = (layouts??[]).find(l=>l.layoutId===c.recordLayoutId) || null;
  const _sectionOpts = (()=>{
    if(!_selLayout) return [];
    if(Array.isArray(_selLayout.sections))
      return _selLayout.sections
        .filter(s=>String(s?.header?.title??'').trim()!=='')
        .map(s=>({id:s.id,title:sectionLabel(s,viewsOf(_selLayout))}));
    const w=_selLayout.widgets||{};
    return (_selLayout.grid||[])
      .filter(g=>w[g.i]?.type==='section_header' && String(w[g.i]?.config?.title??'').trim()!=='')
      .sort((a,b)=>(a.y??0)-(b.y??0)||(a.x??0)-(b.x??0))
      .map(g=>({id:g.i,title:w[g.i].config.title}));
  })();
  const _cur = c.recordLayoutId||'';
  const _opts = [
    ...(_cur ? [] : [{value:'',label:PLACEHOLDER}]),
    ...(layouts??[]).map(l=>({value:l.layoutId,label:l.name||l.layoutId})),
    {value:NEW_PICK,label:'+ New layout'},
  ];
  return(
    <>
      <PickerRow label="Layout"
        aux={<button type="button" onClick={openLayouts} title="Manage layouts" className="text-fg-faint hover:text-fg-2"><Settings2 size={14}/></button>}>
        <MiniSelect value={_cur} settled={layouts!==null}
          onChange={v=>{ if(v===NEW_PICK){ openLayouts(); return; } ch({recordLayoutId:v||undefined,recordSectionId:undefined}); }}
          options={_opts}/>
      </PickerRow>
      {/* T935: the picker now names a dead pin instead of painting it with the
          first layout's label; this line says what to do about it. */}
      {layouts!==null && _cur && !_selLayout && (
        <p className="text-xs text-red-600 leading-snug pb-1.5">This widget points at a layout that no longer exists &mdash; records will not open until you pick one.</p>
      )}
      {_sectionOpts.length>0 && (
        <PickerRow label="Opens at">
          <MiniSelect value={c.recordSectionId||''}
            onChange={v=>ch({recordSectionId:v||undefined})}
            title="Open at section -- the record opens with this section expanded and scrolled to the top"
            options={[{value:'',label:'Top of the record'},..._sectionOpts.map(s=>({value:s.id,label:'\u21B3 '+s.title}))]}/>
        </PickerRow>
      )}
    </>
  );
}

// T195 kind=native: pseudo-entry id for Baserow's OWN global row order. Never
// stored in the registry -- there is no field to provision and nothing to
// manage, so it exists only as a picker choice denormalized into typeConfig.
const NATIVE_ORDER_ID = '__native__';

export function ManualOrderControl({c,ch,registryTableId,linkFieldId=null,linkFieldName=null}){
  // T195: picks which manual-order entry this view uses. Plain table widgets
  // bind kind='field' entries of their own table; linked-records widgets bind
  // kind='list' entries of the PARENT table scoped to one link field. The
  // choice is denormalized into typeConfig (manualOrderFieldId/Kind) so the
  // runtime grid never has to fetch the registry.
  const kind = linkFieldId ? 'list' : 'field';
  const [orders,setOrders] = useState(null);   // T935: null = not loaded / read failed
  useEffect(()=>{
    setOrders(null);
    if(!registryTableId){ setOrders([]); return; }
    let alive = true;
    const load = async ()=>{
      try{
        const res = await getManualOrders(registryTableId);
        if(!alive) return;
        // T935: a shape that is not the expected array is a failed read (UNKNOWN),
        // not an empty registry -- see RecordLayoutControl above.
        if(!Array.isArray(res?.orders)){ setOrders(null); return; }
        setOrders(res.orders.filter(o=> kind==='list' ? (o.kind==='list' && o.linkFieldId===linkFieldId) : (o.kind!=='list')));
      }catch(e){ if(alive) setOrders(null); }
    };
    load();
    const onChanged = (e)=>{ if(String(e.detail?.tableId)===String(registryTableId)) load(); };
    // T195 UX: the manager announces freshly created entries; auto-select the
    // first one from THIS picker's scope so create -> bound in one flow.
    const onCreated = (e)=>{
      if(String(e.detail?.tableId)!==String(registryTableId)) return;
      const ids = Array.isArray(e.detail?.orderIds) ? e.detail.orderIds : [];
      if(!ids.length) return;
      getManualOrders(registryTableId).then(res=>{
        if(!alive) return;
        const all = Array.isArray(res?.orders)?res.orders:[];
        const scoped = all.filter(o=> kind==='list' ? (o.kind==='list' && o.linkFieldId===linkFieldId) : (o.kind!=='list'));
        setOrders(scoped);
        const hit = scoped.find(o=>ids.includes(o.orderId));
        if(hit) ch({manualOrderId:hit.orderId, manualOrderFieldId:hit.fieldId||undefined, manualOrderKind:hit.kind||'field'});
      }).catch(()=>{});
    };
    window.addEventListener('edablo:manual-orders-changed', onChanged);
    window.addEventListener('edablo:manual-order-created', onCreated);
    return ()=>{ alive=false; window.removeEventListener('edablo:manual-orders-changed', onChanged); window.removeEventListener('edablo:manual-order-created', onCreated); };
  },[registryTableId, linkFieldId, kind, ch]);
  const openMgr = ()=>window.dispatchEvent(new CustomEvent('edablo:open-manual-orders',{detail:{tableId:registryTableId, linkFieldId: linkFieldId||undefined, linkFieldName: linkFieldName||undefined}}));
  const pick = (v)=>{
    if(!v){ ch({manualOrderId:undefined, manualOrderFieldId:undefined, manualOrderKind:undefined}); return; }
    // kind=native: one global order per TABLE, carried by Baserow's own `order`
    // column. No field is created; the panel, the Baserow grid and n8n all read
    // the same sequence. Not offered for linked records (there the order must be
    // per-parent -- that is kind=list).
    if(v===NATIVE_ORDER_ID){ ch({manualOrderId:NATIVE_ORDER_ID, manualOrderFieldId:undefined, manualOrderKind:'native'}); return; }
    const o = (orders??[]).find(x=>x.orderId===v);
    ch({manualOrderId:v, manualOrderFieldId:o?.fieldId||undefined, manualOrderKind:o?.kind||'field'});
  };
  const opts = [
    {value:'', label:(orders?.length || kind!=='list') ? '\u2014 select \u2014' : 'none yet'},
    ...(kind!=='list' ? [{value:NATIVE_ORDER_ID, label:'Global (Baserow row order)'}] : []),
    ...(orders??[]).map(o=>({value:o.orderId, label:o.name||o.orderId})),
  ];
  return(
    <PickerRow label="Order"
      aux={<button type="button" onClick={openMgr} title="Manage manual orders" className="text-fg-faint hover:text-fg-2"><Settings2 size={14}/></button>}>
      <MiniSelect value={c.manualOrderId||''} onChange={pick} options={opts} settled={orders!==null}/>
    </PickerRow>
  );
}

// T273b/T293/T302: which form the "Create record" action opens -- SHARED by every
// data widget (calendar, list/master-detail, table), so creation is configured
// the same way everywhere. '' = the table's default form, synthesized from its
// fields when none is designed (RecordFormModal T286); a formId pins one. There
// is no "blank" option any more: blank adding is its own toggle (Add row, T302).
// Options load lazily from the same /api/record-forms the runtime uses.
export function AddFormPicker({ c, ch }) {
  const [forms, setForms] = useState(null);   // null = loading
  useEffect(() => {
    let alive = true;
    const load = () => {
      if (!c.tableId) { setForms([]); return; }
      getRecordForms(c.tableId)
        // T935: a failed / unusable read stays UNKNOWN (null) -- it must not be
        // collapsed to "this table has no forms", which would make every pinned
        // form look missing after one blink of a 401.
        .then((r) => { if (alive) setForms(Array.isArray(r?.forms) ? r.forms : null); })
        .catch(() => { if (alive) setForms(null); });
    };
    load();
    // T901: a form designed in the manager (opened by the gear below) shows up
    // here without reopening the setup panel -- same listener as
    // PublicLinkFormPicker. Without it the gear is a one-way trip.
    window.addEventListener('edablo:record-forms-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:record-forms-changed', load); };
  }, [c.tableId]);
  // T901: parity with Layout / Order / Public link form -- every other picker in
  // this panel can reach its manager, so this one does too.
  const openFormsMgr = () => window.dispatchEvent(
    new CustomEvent('edablo:open-record-layouts', { detail: { tableId: c.tableId, initialKind: 'forms' } }));
  // T910: real forms only -- no "Default form" phantom. Unset shows a
  // placeholder that vanishes once a form is chosen; "+ New form" opens the
  // manager, which is the whole answer for a table with none yet.
  const cur = String(c.addFormId ?? '');
  const opts = [
    ...(cur && cur !== 'none' ? [] : [{ value: '', label: PLACEHOLDER }]),
    ...(forms ?? []).map((f) => ({ value: String(f.formId), label: f.name || 'Form' })),
    { value: NEW_PICK, label: '+ New form' },
  ];
  return (
    <>
      <PickerRow label="Form"
        aux={<button type="button" onClick={openFormsMgr} title="Manage forms" className="text-fg-faint hover:text-fg-2"><Settings2 size={14}/></button>}>
        <MiniSelect value={cur === 'none' ? '' : cur} settled={forms !== null}
          onChange={(v) => { if (v === NEW_PICK) { openFormsMgr(); return; } ch({ addFormId: v || undefined }); }}
          options={opts} />
      </PickerRow>
      {forms !== null && forms.length === 0 && (
        <p className="text-xs text-fg-faint leading-snug pb-1.5">This table has no designed forms yet &mdash; use &quot;+ New form&quot; to create one.</p>
      )}
    </>
  );
}

// T846: default form for public links minted from this widget's row menu. '' =
// ask on each link (the modal opens with no preselection). A formId preselects
// that form in the modal; the person minting can still switch per link. Reads
// the same /api/record-forms source as AddFormPicker above.
export function PublicLinkFormPicker({ c, ch }) {
  const [forms, setForms] = useState(null);   // null = loading
  useEffect(() => {
    let alive = true;
    const load = () => {
      if (!c.tableId) { setForms([]); return; }
      getRecordForms(c.tableId)
        // T935: failed / unusable read = UNKNOWN (null), never "no forms".
        .then((r) => { if (alive) setForms(Array.isArray(r?.forms) ? r.forms : null); })
        .catch(() => { if (alive) setForms(null); });
    };
    load();
    // T846: a form added/renamed in the manager shows up here without reopening
    // the setup panel (the manager fires this on every save).
    window.addEventListener('edablo:record-forms-changed', load);
    return () => { alive = false; window.removeEventListener('edablo:record-forms-changed', load); };
  }, [c.tableId]);
  const openFormsMgr = () => window.dispatchEvent(
    new CustomEvent('edablo:open-record-layouts', { detail: { tableId: c.tableId, initialKind: 'forms' } }));
  // T910: "Ask on each link" is a MODE, not a default -- it means the mint modal
  // opens with nothing preselected -- so it stays. The row label lost the word
  // "Default", which now means something the panel no longer offers.
  const opts = [
    { value: '', label: 'Ask on each link' },
    ...(forms ?? []).map((f) => ({ value: String(f.formId), label: f.name || 'Form' })),
    { value: NEW_PICK, label: '+ New form' },
  ];
  return (
    <>
      <PickerRow label="Preset form"
        aux={<button type="button" onClick={openFormsMgr} title="Manage forms" className="text-fg-faint hover:text-fg-2"><Settings2 size={14}/></button>}>
        <MiniSelect value={String(c.publicLinkFormId ?? '')} settled={forms !== null}
          onChange={(v) => { if (v === NEW_PICK) { openFormsMgr(); return; } ch({ publicLinkFormId: v || undefined }); }}
          options={opts} />
      </PickerRow>
      {forms !== null && forms.length === 0 && (
        <p className="text-xs text-fg-faint leading-snug pb-1.5">This table has no designed forms yet &mdash; links fall back to picking fields manually.</p>
      )}
    </>
  );
}

// ---- one operation row, the single source of its chrome ------------------
// T1241: module-level and EXPORTED. These used to be closures inside
// InteractionsTab, which is why the linked-records panel could not reuse them:
// its Link / Unlink pair lives in LinkedWidgetConfig (InteractionsTab has no
// concept of a HOST record's link field), so that section hand-rolled its own
// <label> markup -- and that is exactly how those two ended up the only
// operations in the whole tab with no role gate at all, for as long as the tab
// has existed. A row is a row wherever it is rendered.
//
// T837: `defaultOn` picks the READING of the toggle key, because the same key is
// default-OFF in one branch and default-ON in another -- the table reads
// `!!c.allowUserSearch`, the kanban viewer toolbar reads `c.allowUserSearch !== false`.
// Hard-coding `!!` in this shared renderer would silently flip the kanban toolbar off.
// T853: a row may override where its state and its perms live. Export PDF keeps
// both inside the canonical `pdf` object (utils/pdfConfig PDF_SHAPE) rather than
// in a flat key + a `<key>Perms` sibling -- and the role picker MUST keep writing
// pdf.visibleTo / pdf.ownerOnly, because that is exactly where the server reads
// it (_pdf_export_allowed in router_pdf). A picker writing anywhere else would be
// an affordance with no enforcement behind it.
export const opChecked = (row, c) => (row.get ? row.get(c)
                          : (row.addKind ? resolveAddActions(c)[row.addKind]
                                        : (row.defaultOn ? c[row.key] !== false : !!c[row.key])));
const opChange  = (row, c, ch, v) => ch(row.set ? row.set(c, v)
                                : (row.addKind ? writeAddActions(c, { [row.addKind]: v })
                                               : { [row.key]: v }));
const opPerms     = (row, c) => (row.permsGet ? row.permsGet(c) : c[row.permKey]);
const opPermsSet  = (row, c, ch, np) => ch(row.permsSet ? row.permsSet(c, np) : { [row.permKey]: np });

// T244: per-operation ROLE gates. Each row-operation toggle can carry a
// sibling `<key>Perms` = {visibleTo, ownerOnly} -- the SAME perms shape and
// tri-state as the Visibility tab (RolePicker), stored in the view's
// typeConfig next to the toggle. ViewRouter.applyOpRoleGates forces the
// affordance off for a viewer whose roles the perms exclude (owner always
// passes; empty/absent = everyone). Keys the renderers never see -- the stat
// tile's click actions, and since T1241 Link / Unlink -- are gated where they
// are READ instead, which for those two is LinkedViewWidget.
// T1099: the gate is the canonical RolePicker badge next to the toggle -- the
// X/Y count, the accent-on-restriction and the popover are the control's own,
// so the Users button + inline chip strip pair (and the rolesOpenKey state
// that toggled the strip) are gone. The three rows outside OpRow below
// (Open record details / on card click / on event click) used to call the
// old button with a bare STRING -- the T244 signature -- after T853 had changed
// it to take a row object, so their gate read c[undefined] and wrote a key
// named "undefined": the Users icon rendered, the strip opened, nothing was
// ever stored under allowEnlargePerms / allowOpenRecordPerms, which is what
// applyOpRoleGates reads. They pass a {permKey} row now.
export function OpRoles({ c, ch, row }){
  return <RolePicker title="Roles that can use this" value={opPerms(row, c)} onChange={np=>opPermsSet(row, c, ch, np)}/>;
}

// T312: ONE renderer for every row-operation row (table / list / calendar had
// three byte-identical copies that drifted apart on spacing). Shape is fixed:
// label · [roles] · toggle, then any picker sub-row.
// T837: it now also renders the USER ACTIONS rows, which differ in exactly two
// ways -- they carry an `icon` (row ops have none) and some read default-ON
// (`defaultOn`, see opChecked). Note the row is a <div>, not a <label>: with a
// roles button inside, a label wrapper would make clicking that button toggle
// the switch. Same trade-off the row-operation rows already made.
export function OpRow({ c, ch, row }){
  const on = opChecked(row, c);
  return (
    <div className="border-b border-line last:border-0">
      <div className="flex items-center justify-between py-1.5 select-none">
        <div className="flex items-center gap-2 text-xs text-fg-2">
          {row.icon && <span className="text-fg-faint">{row.icon}</span>}
          {row.label}
        </div>
        <div className="flex items-center gap-2">
          {on && <OpRoles c={c} ch={ch} row={row}/>}
          <Toggle checked={on} onChange={v=>opChange(row, c, ch, v)}/>
        </div>
      </div>
      {row.addKind==='createRecord' && on && <AddFormPicker c={c} ch={ch}/>}
      {row.key==='allowPublicLink' && on && <PublicLinkFormPicker c={c} ch={ch}/>}
      {row.sub && on && row.sub}
    </div>
  );
}

function InteractionsTab({c,ch,widgetType,viewType,readOnly,isLinked,isDrill=false,moParentTableId=null,moLinkFieldId=null,moLinkFieldName=null}){
  // Search / Sort / Filter / Group — single source of truth for the viewer
  // toolbar controls, reused by the table `ua` list below, the list view and the
  // kanban viewer toolbar (kanban omits Sort: its sorting is the Card sorting
  // board action, there is no multi-field sort panel).
  // T837: each carries a permKey too, so the viewer-toolbar controls gate by role
  // exactly like the row operations below (see renderOpRow / OP_PERM_KEYS).
  const VR = {
    search:  { key:'allowUserSearch',  permKey:'allowUserSearchPerms',  icon:<Search size={14}/>,      label:'Search' },
    sort:    { key:'allowUserSort',    permKey:'allowUserSortPerms',    icon:<ArrowUpDown size={14}/>, label:'Sort' },
    filter:  { key:'userFilterButton', permKey:'userFilterButtonPerms', icon:<Funnel size={14}/>,      label:'Filter' },
    group:   { key:'allowUserGrouping',permKey:'allowUserGroupingPerms',icon:<Layers size={14}/>,      label:'Group' },
    // T1536: the viewer may NAME and KEEP a filter set of their own ("moje pilne
    // w tym tygodniu"), stored on their account rather than in this config.
    // the maintainer's decision 2026-09-08 put it here and OFF by default -- "wolalbym
    // zeby to byla decyzja designera czy pozwala na zapis wlasnych filtrow przy
    // tej tabeli", so twenty viewers cannot turn one widget's configuration into
    // twenty people's scratch space. Being the FIFTH row of this table rather
    // than a section of its own is the point: it inherits the permKey, so the
    // designer gets the second level (only these roles) without a second gate
    // being written anywhere.
    savedSets:{ key:'allowSavedFilters', permKey:'allowSavedFiltersPerms', icon:<BookmarkPlus size={14}/>, label:'Save own filters' },
  };
  const VIEWER_ROWS = [VR.search, VR.sort, VR.filter, VR.group, VR.savedSets];
  // T302: adding is TWO independent operations, each with its own toggle and its
  // own role perms -- "Add row" (blank row, instant) and "Create record" (opens a
  // form, row created on save). `addKind` marks the two so the shared row
  // renderer can read/write them through resolveAddActions/writeAddActions
  // (legacy single `allowAdd` + mode is mapped there, not migrated on disk).
  const ROW_OPS = [
    { key:'allowAddRow',       permKey:'allowAddRowPerms',       label:'Add row',       addKind:'addRow' },
    { key:'allowCreateRecord', permKey:'allowCreateRecordPerms', label:'Create record', addKind:'createRecord' },
    { key:'allowCopy',   permKey:'allowCopyPerms',   label:'Duplicating rows' },
    { key:'allowDelete', permKey:'allowDeletePerms', label:'Deleting rows' },
  ];
  // T827: bulk value edit ("Edit cells" on the selection bar). Rendered ONLY in
  // the table branch below -- no other view renderer consumes the flag yet, and
  // a toggle without a consumer reads as a broken feature (T776).
  const BULK_EDIT_OP = { key:'allowBulkEdit', permKey:'allowBulkEditPerms', label:'Bulk edit selected rows' };
  // T831: mint a public form link for one row ("Public link…" in the row menu).
  // Table branch only, same rule as BULK_EDIT_OP (a toggle without a consumer
  // reads as a broken feature -- T776).
  const PUBLIC_LINK_OP = { key:'allowPublicLink', permKey:'allowPublicLinkPerms', label:'Public form link (row menu)' };
  const renderOpRoles = (row)=><OpRoles c={c} ch={ch} row={row}/>;
  const renderOpRow  = (row)=><OpRow key={row.key} c={c} ch={ch} row={row}/>;
  // T837: every USER ACTIONS row carries a permKey. Most are PRESENTATION-only
  // affordances (search / sort / filter / group / row height / column resize /
  // summary footer), so the role gate here is the whole story. Fill handle does
  // write, but its writes go through the same server-side field gates as
  // duplicate/delete (editRoles / _reject_hidden_write), so it sits at the same
  // standing as the row ops.
  //
  // T853: Import / Export / Export PDF joined them, and they are NOT
  // presentation-only -- they cross the wire. Each one's chip has a server-side
  // mirror checked against the REAL role, which is what makes it a permission
  // rather than a decoration (that distinction is T838):
  //   Export      -> widget_op_allowed(allowExportPerms) in router_export
  //   Export PDF  -> _pdf_export_allowed(pdf.visibleTo) in router_pdf
  //   Import      -> allowImportPerms on bulk-create, when context is present
  // The icons read direction against the TABLE, not the server: what enters the
  // table points down, what leaves it points up -- so both exports share the
  // upward arrow.
  const ua = [
    VR.search,
    { key:'allowUserRowHeight',      permKey:'allowUserRowHeightPerms',     icon:<AlignJustify size={14}/>,       label:'Row height' },
    { key:'allowUserResizeColumns',  permKey:'allowUserResizeColumnsPerms', icon:<FoldHorizontal size={14}/>,  label:'Resize columns' },
    VR.sort,
    VR.filter,
    VR.group,
    VR.savedSets,     // T2541: the table's list is its own, so the row has to be named here too
    { key:'allowFillHandle',   permKey:'allowFillHandlePerms', icon:<Grid3x3 size={14}/>,   label:'Fill handle (selection mode)' },
    { key:'showFooter',        permKey:'showFooterPerms',      icon:<Sigma size={14}/>,     label:'Summary footer' },
    { key:'allowExcelImport',  permKey:'allowImportPerms',     icon:<FileUp size={14}/>,    label:'Import (CSV / XLSX / XLS)' },
    { key:'allowExport',       permKey:'allowExportPerms',     icon:<FileDown size={14}/>,  label:'Export (CSV / XLSX)',
      defaultOn:true,
      sub:(
        <div className="pb-2">
          <PdfNameField
            value={c.exportFilename || ''}
            onChange={(x)=>ch({ exportFilename: x })}
            allowTokens={['{view}', '{widget}']}
            extension=".csv / .xlsx"
            inheritName={(c.title || '').trim() || null}
            names={{ widget: (c.title || '').trim() || null }}
            label="File name (empty = table name + date)"
            placeholder="table name"
          />
        </div>
      ) },
    // The PDF row keeps its state and its perms inside the canonical `pdf` object,
    // hence the get/set overrides -- see the note on opChecked above.
    { key:'pdf', permKey:'pdfPerms', icon:<Printer size={14}/>, label:'Export PDF',
      get:(cfg)=>!!pdfFromWidget(cfg).enabled,
      set:(cfg,v)=>({ pdf: { ...pdfFromWidget(cfg), enabled: v } }),
      permsGet:(cfg)=>{ const p = pdfFromWidget(cfg); return { visibleTo: p.visibleTo, ownerOnly: p.ownerOnly }; },
      permsSet:(cfg,np)=>({ pdf: { ...pdfFromWidget(cfg), visibleTo: np?.visibleTo ?? null, ownerOnly: !!np?.ownerOnly } }),
      sub:(
        <div className="pb-2">
          <PdfSettingsBlock
            scope="widget"
            dense
            hideRoles
            hideEnabled
            value={pdfFromWidget(c)}
            onChange={(patch)=>ch({ pdf: { ...pdfFromWidget(c), ...patch } })}
            tableId={c.tableId ?? null}
            inheritName={(c.title || '').trim() || null}
          />
        </div>
      ) },
  ];
  // T1929: the drill panel's own header printer (ListPanel -> PdfButton drill=…,
  // T797) -- "what I am looking at" as one document. Offered ONLY when this
  // table config is a drill list (isDrill = ListPanel's isEmbedded), default ON
  // so every existing drill keeps printing. OFF removes the icon and the server
  // refuses /api/pdf/drill for this tile (pdf_render.drill_panel_pdf_allowed).
  const PANEL_PDF_OP = { key:'allowPanelPdf', permKey:'allowPanelPdfPerms', icon:<Printer size={14}/>,
    label:'Print / PDF of this list', defaultOn:true };
  // T859: the tile carries up to TWO independent click actions, each with its
  // own toggle and its own role perms, rendered through the shared renderOpRow
  // (same chrome as every other role-gated operation). The gate is
  // presentation-only and enforced by StatTile itself (canSeeByPerms on
  // onClickPerms / statJumpPerms) -- the stat widget never routes through
  // ViewRouter.applyOpRoleGates, so these keys deliberately stay OFF that list.
  const STAT_OPS = [
    { key:'onClickList', permKey:'onClickPerms', icon:<LayoutList size={14}/>,
      label:'On click — open filtered list',
      get:(cfg)=>cfg.onClick?.action==='filtered_list',
      set:(cfg,v)=>({ onClick:{ action: v?'filtered_list':'none' } }) },
    { key:'statJump', permKey:'statJumpPerms', icon:<SquareArrowOutUpRight size={14}/>,
      label:'On click — go to page',
      get:(cfg)=>!!cfg.statJump?.enabled,
      set:(cfg,v)=>({ statJump:{ ...(cfg.statJump??{}), enabled:v } }),
      sub:(
        <div className="pb-2">
          <StatJumpTarget value={c.statJump} onChange={patch=>ch({ statJump:{ ...(c.statJump??{}), ...patch } })}/>
        </div>
      ) },
  ];
  // T1391: the tree's own two viewer rows. Search is default-ON because the tree
  // has always shipped its search box -- the toggle exists to take it away, not
  // to grant it. Row height is default-OFF: the designer picked one in View
  // display, and letting a viewer override it is an opt-in, as in the table.
  const treeUserRows = [
    { key:'allowUserSearch',    permKey:'allowUserSearchPerms',    icon:<Search size={14}/>,       label:'Search the tree', defaultOn:true },
    { key:'allowUserRowHeight', permKey:'allowUserRowHeightPerms', icon:<AlignJustify size={14}/>, label:'Row height' },
  ];

  // ── the three controls that are genuinely one-off ──────────────────────────
  // They stay as closures rather than becoming block types: a block type used
  // once is a vocabulary word nobody else can say, and the spec's `render` escape
  // exists exactly so a single-use control does not have to invent one.
  // T1751: manual order is a WRITE affordance -- dragging a row rewrites the
  // position column -- so it takes the role badge every other write operation in
  // this panel has (`manualOrderPerms`, read by ViewRouter.applyOpRoleGates for
  // the page widget and by LinkedViewWidget for the linked one). Turning the
  // toggle off still clears the binding keys; the perms key survives that, the
  // same way allowAddPerms survives its toggle, so re-enabling does not silently
  // re-open the grip to everyone.
  const manualOrderBlock = () => ((!isLinked || (moParentTableId && moLinkFieldId)) && (
    <div className="border-t border-line">
      <div className="flex items-center justify-between py-1.5 select-none">
        <div className="flex items-center gap-2 text-xs text-fg-2">Manual order</div>
        <div className="flex items-center gap-2">
          {!!c.manualOrderEnabled && <OpRoles c={c} ch={ch} row={{ permKey: 'manualOrderPerms' }}/>}
          <Toggle checked={!!c.manualOrderEnabled} onChange={v=>ch(v?{manualOrderEnabled:true}:{manualOrderEnabled:false,manualOrderId:undefined,manualOrderFieldId:undefined,manualOrderKind:undefined})}/>
        </div>
      </div>
      {c.manualOrderEnabled && <ManualOrderControl c={c} ch={ch} registryTableId={isLinked ? moParentTableId : c.tableId} linkFieldId={isLinked ? moLinkFieldId : null} linkFieldName={isLinked ? moLinkFieldName : null}/>}
    </div>
  ));
  const imageHref = () => (
    <F label="Link (open on click)">
      <FI value={c.href??''} onChange={v=>ch({href:v})} placeholder="https://… (optional)"/>
      {hrefRefusal(c.href) && <p className="mt-1 text-xs text-danger">{hrefRefusal(c.href)}</p>}
    </F>
  );
  const hoverLinesNote = () => (
    <p className="text-xs text-fg-faint px-0.5 pt-1">Hover lines<HelpTip id="cards.hoverLines" /></p>
  );

  // ── the renderer ───────────────────────────────────────────────────────────
  // Six shapes, and the arms became data. `on` reads the same defaults the old
  // arms wrote by hand (`c.x !== false` for default-ON, `!!c.x` for default-OFF).
  const ctx = { c, ch, readOnly, isLinked, isDrill, PANEL_PDF_OP, ua, VR, VIEWER_ROWS, ROW_OPS, BULK_EDIT_OP,
                PUBLIC_LINK_OP, STAT_OPS, STAT_JUMP_OP: STAT_OPS[1], treeUserRows, manualOrderBlock, imageHref, hoverLinesNote };   // T2169: the Progress bar takes the jump row alone
  const isOn = (key, defaultOn) => (defaultOn ? c[key] !== false : !!c[key]);
  const heading = (b, i) => (
    <p key={'h'+i} className={'text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5'
      + (b.pt ? ' pt-2' : '') + (b.mb ? ' mb-1' : '')}>{b.heading}</p>
  );
  const openRecordRow = (o, i) => {
    const on = isOn(o.key, o.defaultOn);
    const row = (
      <>
        <div className="flex items-center justify-between py-1.5 select-none">
          <div className="flex items-center gap-2 text-xs text-fg-2">{o.label}</div>
          <div className="flex items-center gap-2">
            {on && renderOpRoles({permKey:o.perms})}
            <Toggle checked={on} onChange={v=>ch({[o.key]:v})}/>
          </div>
        </div>
        {on && o.layout && <RecordLayoutControl c={c} ch={ch}/>}
      </>
    );
    return o.wrap ? <div key={'o'+i} className={o.wrap}>{row}</div> : <Fragment key={'o'+i}>{row}</Fragment>;
  };
  // T1751: a toggle row that names `perms` carries the same role badge every
  // other operation in this panel has. Note the wrapper flips from <label> to
  // <div> in that case, for the reason OpRow states: with a button inside, a
  // <label> makes every click on the role badge flip the switch underneath it.
  const toggleRow = (t, i) => {
    const on = isOn(t.key, t.defaultOn);
    const Wrap = t.perms ? 'div' : 'label';
    return (
      <Fragment key={'t'+i}>
        <Wrap className={'flex items-center justify-between py-1.5 select-none'
          + (t.perms ? '' : ' cursor-pointer')
          + (t.divider ? ' border-b border-line last:border-0' : '')}>
          <div className="flex items-center gap-2 text-xs text-fg-2">{t.label}</div>
          <div className="flex items-center gap-2">
            {on && t.perms && renderOpRoles({permKey:t.perms})}
            <Toggle checked={on} onChange={v=>ch({[t.key]:v})}/>
          </div>
        </Wrap>
        {on && t.layout && <RecordLayoutControl c={c} ch={ch}/>}
      </Fragment>
    );
  };
  const renderBlock = (b, i) => {
    if (b.heading !== undefined) return heading(b, i);
    if (b.note !== undefined) return <p key={'n'+i} className="text-xs text-fg-faint px-0.5 pt-1">{b.note}</p>;
    if (b.openRecord) return openRecordRow(b.openRecord, i);
    if (b.toggle) return toggleRow(b.toggle, i);
    if (b.ops) return <Fragment key={'p'+i}>{b.ops(ctx).map(renderOpRow)}</Fragment>;
    if (b.list) return <div key={'l'+i} className="flex flex-col gap-0">{b.list.map(renderBlock)}</div>;
    if (b.group) return <div key={'g'+i}>{b.group.map(renderBlock)}</div>;
    if (b.when) return b.when(ctx) ? <Fragment key={'w'+i}>{b.blocks.map(renderBlock)}</Fragment> : null;
    if (b.render) return <Fragment key={'r'+i}>{b.render(ctx)}</Fragment>;
    return null;
  };

  const spec = interactionsFor({ widgetType, viewType });
  // The old chain's final `return`, kept as the one block the default spec holds.
  if (spec.length === 1 && spec[0].unavailable) {
    return <div className="flex items-center justify-center h-24 text-xs text-fg-faint">Interactions not available for this widget type</div>;
  }
  return <div className="space-y-3">{spec.map(renderBlock)}</div>;
}

export { InteractionsTab };
