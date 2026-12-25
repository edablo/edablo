// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/DisplayTabs.jsx
// Display / appearance / visibility / interaction tab + section components for
// WidgetConfigPanel. Extracted from WidgetConfigPanel.jsx (WCP slice 5).
import { useRef, useState } from "react";
import { ROW_HEIGHT, MARGIN } from "../../constants";
import { apiFetch } from "../../api/client";
import { uploadError } from '../../utils/uploadTarget.js';   // T1556
import { F, FI, IcoBtn, Seg, Ico, Toggle, RolePicker, SetupGroup } from "./PanelPrimitives";
import { viewPerms } from "../../utils/roles";
import IconPickerButton from "../IconPicker";
import SearchableSelect from "../SearchableSelect";
import ColorRulesEditor from "../../widgets/StatTile/ColorRulesEditor";
import TableColorRulesEditor from "../TableColorRulesEditor";
import HeightModeControl from "./HeightModeControl";   // T1136 S2b: shared control, Fill-aware
import { NumberFormatBlock } from "../../widgets/StatTile/Config";   // T1777 S2: format moved out of Data
import RowHeightControl from './RowHeightControl';   // T1387
import { rowHeightPx, ROW_HEIGHT_DEFAULT } from '../table/tableHelpers';   // T1387/T1389: one px map, one default
import { STAT_SIZE_OPTS } from "../../utils/textSizes";
import { SIDEBAR_COLORS, sidebarColorSwatchDark } from "../sidebarColors";
import { useTheme } from "../../context/ThemeContext";
import {
  Trash2, Database,
  Slash, Upload, Link2, Printer, Image as ImageIcon,
} from "lucide-react";
import { FRow } from "./CommonFields";
import PdfSettingsBlock from "../PdfSettingsBlock";
import { pdfFromView, pdfFromSection } from "../../utils/pdfConfig";
import { snapshotPrintStates } from "../../state/printRegistry";
import { HelpNote } from "../../help/HelpText";   // T1128 S2: the locked drill source says why it is locked
export { CommonFields } from "./CommonFields";
export { InteractionsTab, OpRow } from "./InteractionsTab";   // T1241: OpRow, so the linked panel's Link/Unlink rows are the SAME row as every other operation
// T1220: the field widget's setup is three components now, one per tab.
export { FieldWidgetDisplayCfg, FieldDataCfg, FieldTitleFrameCfg, VisibleWhenCfg as FormVisibleWhenCfg } from "./FieldWidgetDisplayCfg";
import CalendarDisplayCfg from "./viewDisplayCfgs/CalendarDisplayCfg";
import RecordDetailDisplayCfg from "./viewDisplayCfgs/RecordDetailDisplayCfg";
import ListDisplayCfg from "./viewDisplayCfgs/ListDisplayCfg";
import ChartDisplayCfg from "./viewDisplayCfgs/ChartDisplayCfg";
import KanbanDisplayCfg from "./viewDisplayCfgs/KanbanDisplayCfg";
import GalleryDisplayCfg from "./viewDisplayCfgs/GalleryDisplayCfg";
import TimelineDisplayCfg from "./viewDisplayCfgs/TimelineDisplayCfg";
import GridChromeCfg from "./viewDisplayCfgs/GridChromeCfg";   // T1140
import HierarchyCfg from "./viewDisplayCfgs/HierarchyCfg";   // T2085
import { IMAGE_LOAD_ERROR, IMAGE_LINK_HINT } from "../../widgets/Image";   // T2180
import { fileTokenQS } from '../../utils/attachmentThumb';   // T2615
import { useImageDomains, proxiedImageSrc } from '../../utils/imageDomains';

const DECIMAL_OPTS_CFG = [
  {value:0,label:'0 (1)'},{value:1,label:'1 (1.0)'},{value:2,label:'2 (1.00)'},
  {value:3,label:'3 (1.000)'},{value:4,label:'4 (1.0000)'},
];
const SEPARATOR_OPTS_CFG = [
  {value:'no_formatting',label:'No formatting'},
  {value:'space_comma',  label:'Space, comma (1 000 000,00)'},
  {value:'space_period', label:'Space, period (1 000 000.00)'},
  {value:'comma_period', label:'Comma, period (1,000,000.00)'},
  {value:'period_comma', label:'Period, comma (1.000.000,00)'},
];
const VALUE_SIZES_CFG = STAT_SIZE_OPTS;   // T1946: stat value picker has XS


const SIZE_CAPS_CFG = { S: 4, M: 8, L: 16, XL: 100 };
// T1387: PX_MAP_CFG was a byte-identical copy of tableHelpers.PX_MAP -- one
// visual constant, one source (T964). calcTableH reads the shared map now.
const GRID_UNIT    = ROW_HEIGHT + MARGIN[1]; // grid pitch (T94: 6+8=14, was a stale hardcoded 38)
const HEADER_PX    = 80;
function calcTableH(widgetSize, rowHeight) {
  const cap = SIZE_CAPS_CFG[widgetSize] ?? 8;
  const px  = rowHeightPx(rowHeight);
  return Math.ceil((cap * px + HEADER_PX) / GRID_UNIT);
}
function TableCfg({c, ch, to, isEmbedded}){
  return(
    <div className="space-y-3">
      <F label="Table">{isEmbedded
        // T1128 S2: locked, and now it says WHY rather than just refusing to
        // open. The reason is one registry entry, not a sentence written here --
        // the same fact appears in the drill's Filters tab and would otherwise
        // exist in two wordings by spring (T1112).
        ? (()=>{ const tName=to.find(t=>t.value===c.tableId)?.label??c.tableId??'—'; return (<>
            <div className="flex items-center gap-2 px-3 py-2 text-xs rounded-lg border border-line bg-canvas text-fg-faint cursor-not-allowed"><Database size={14} className="shrink-0" /><span className="text-xs">{tName}</span></div>
            <HelpNote id="drill.dataSource"/>
          </>); })()
        : <SearchableSelect value={c.tableId ?? ''} onChange={v=>ch({tableId:v,columns:undefined,colOrder:undefined,grouping:[]})} options={to}/>
      }</F>

    </div>
  );
}

function GridCfg({c,ch,to}){
  return(<div className="space-y-3">
    <F label="Table"><SearchableSelect value={c.tableId ?? ''} onChange={v=>ch({tableId:v,grouping:[]})} options={to}/></F>
    <F label="Load (records)"><FI value={c.pageSize??200} onChange={v=>ch({pageSize:parseInt(v)||200})} placeholder="200" type="number"/></F>
    {/* T1053 S10: Row height -> View display (GridAppearanceCfg). This tab is
        the grid's DATA: which table and how many rows to load. */}
  </div>);
}

// FrameControl — shared Frame (None/Border/Card) + Background picker. Single
// source of truth for the framing UI; reused by SectionHeaderCfg and the Stat/
// Text/Image display tabs. Render is handled by WidgetFrame / SectionedCanvas
// using the same frameStyle/bgColor keys.
function FrameControl({c,ch,noBg=false}){   // T2182: noBg -- widgets that paint their own surface take the border only
  const { theme } = useTheme();
  const frame=c.frameStyle??'none';
  const fill=c.bgColor??'none';
  return(<>
    <FRow label="Frame" labelW="w-28"><Seg value={frame} onChange={v=>ch({frameStyle:v})}
      options={[{value:'none',label:'None'},{value:'border',label:'Border'},{value:'card',label:'Card'}]}/></FRow>
    {!noBg && <F label="Background">
      <div className="flex flex-wrap gap-1.5">
        <button onClick={()=>ch({bgColor:'none'})} title="No background"
          className={'w-6 h-6 rounded-lg border flex items-center justify-center transition-colors '+(fill==='none'?'border-accent ring-2 ring-accent/30':'border-line hover:border-accent/60')}><Slash size={12} className="text-fg-faint"/></button>
        {SIDEBAR_COLORS.map(col=>(
          <button key={col.id} onClick={()=>ch({bgColor:col.id})} title={col.label}
            style={{backgroundColor:theme==='dark'?(sidebarColorSwatchDark(col.id)??col.light):col.light}}
            className={'w-6 h-6 rounded-lg border transition-colors '+(fill===col.id?'border-accent ring-2 ring-accent/30':'border-line hover:border-accent/60')}/>
        ))}
      </div>
    </F>}
  </>);
}

function SectionHeaderCfg({c,ch}){
  const on=!!(c.defaultCollapsed);
  // T1051 S1: the two unnamed hairlines that used to sit here separated three
  // concerns without ever saying what they were, which is exactly the complaint
  // this ticket is about. They are now SetupGroups. Nothing here changes what a
  // control writes -- same keys, same handlers.
  //
  // T1075: naming them made it obvious that two of the three did not belong in
  // a tab called "Title & frame" at all. The PDF group and the section filter
  // editor left for rail slots of their own (SectionPdfCfg below /
  // SectionUserFiltersCfg, its own file since T1142); what stays here IS the section's appearance, so the component now
  // matches the tab that mounts it. Stored keys untouched -- pure relocation.
  return(<div className="space-y-3">
    <SetupGroup label="Appearance">
      <FRow label="Default state" labelW="w-28"><Seg value={on?'collapsed':'expanded'} onChange={v=>ch({defaultCollapsed:v==='collapsed'})}
        options={[{value:'expanded',label:'Expanded'},{value:'collapsed',label:'Collapsed'}]}/></FRow>
      <FrameControl c={c} ch={ch}/>
    </SetupGroup>
  </div>);
}


// T1075: the section's PDF block, mounted in the INTERACTIONS tab -- the tab
// where every widget's PdfSettingsBlock has always lived (InteractionsTab).
// A section kept its copy in Display, so the identical block sat in two
// different tabs depending on whether you clicked a widget or a section.
// Three hosts mount this: WidgetConfigPanel (page section_header),
// SectionInspector (record section container), WidgetInspector (record
// section_header) -- all three, because pulling it out of one would have
// deleted the settings from the other two.
function SectionPdfCfg({c,ch,isRecord=false,tableId=null,rowId=null}){
  const pdfCfg=pdfFromSection(c);
  // Canonical write (T755 S2): the whole resolved object goes back under `pdf`,
  // so a half-legacy config becomes canonical the first time it is touched.
  const setPdf=(patch)=>ch({pdf:{...pdfCfg,...patch}});
  return(<div className="space-y-3">
    {/* Caption is "PDF", not "PDF export", so it does not echo the row inside it. */}
    <SetupGroup label="PDF">
      {/* T821: label says "Export" (there is no separate print action since T782 --
          the only consumer of this flag is the PDF renderer), the stored key stays
          `print` so no saved page needs a migration. */}
      {('print' in c) && (
        <FRow label="Export" labelW="w-28"><Seg value={c.print===false?'exclude':'include'} onChange={v=>ch({print:v!=='exclude'})}
          options={[{value:'include',label:'Include'},{value:'exclude',label:'Exclude'}]}/></FRow>
      )}
      {/* T741 S5 / T755 S2: exporting ONE section is a property of the section, not
          a button carrying an action -- and its settings are the SAME block every
          other export surface uses, so the three can no longer drift apart.
          T1075: "Visible to" inside the block stays where it is on purpose. It
          writes pdf.visibleTo, read by _pdf_export_allowed in router_pdf, so it
          gates the export BUTTON -- it is not the section's own visibility and
          must not be tidied into the Visibility tab. */}
      <PdfSettingsBlock
        value={pdfCfg}
        scope={isRecord ? 'recordSection' : 'section'}
        tableId={tableId}
        rowId={rowId}
        inheritName={(c.title || '').trim() || null}
        onChange={(patch) => setPdf(patch)} />
    </SetupGroup>
  </div>);
}


// T1075: the section's runtime filter controls live in the USER FILTERS tab.
// Deliberately `user_filters` and not `filters` (the maintainer 2026-08-18): in the
// widget taxonomy `filters` is the designer's baseline condition on a data
// source, while `user_filters` is a control the viewer operates at runtime. A
// section owns no data source, and these ARE runtime controls pinned to a table,
// so they belong to the second family. Do not "fix" this to `filters` later --
// the id is the decision, not an accident.
//
// T1142: the component itself moved out to widgetConfig/SectionUserFiltersCfg
// when the section stopped having a private editor and started mounting the
// SHARED UserFiltersTab. Re-exported from here because all three hosts (WCP,
// SectionInspector, WidgetInspector) already import their section blocks from
// this file, and the import site is not what this ticket is about.
export { default as SectionUserFiltersCfg } from "./SectionUserFiltersCfg";


// ExportControl (T45 S3, renamed from PrintControl in T821) -- per-widget "does
// this widget go into the exported PDF". Deliberately WIDGET-level, not
// view-level: whether a tile belongs on paper is a property of the tile, not of
// which view tab happens to be open (envelopeMachinery routes `print` into
// `shared`, next to frameStyle/bgColor, for enveloped widgets). Since T782 the
// server-rendered PDF is the ONLY export path (the client print engine is gone;
// "Print" now lives inside PdfPreviewModal), so the UI says "Export" -- but the
// stored key stays `print` (pdf_render.widget_prints reads it) to avoid
// migrating every saved page. Default = include.
// Section-level Export lives in SectionPdfCfg (the section's own header.print,
// in the Interactions tab since T1075), which is why section_header does not
// get this control.
function ExportControl({c,ch}){
  const on = c.print !== false;
  return(
    <div className="space-y-1 pt-3 border-t border-line">
      <label className="flex items-center justify-between py-1 cursor-pointer select-none">
        <div className="flex items-center gap-2 text-xs text-fg-2"><span className="text-fg-faint"><Printer size={14}/></span>Include in PDF export</div>
        <Toggle checked={on} onChange={v=>ch({print:v})}/>
      </label>
      {!on && <p className="text-xs text-fg-faint leading-snug">Hidden in the exported PDF.</p>}
    </div>
  );
}

function VisibilityTab({c,ch,noun='widget',ownerHide=true}){
  // The control and the tri-state transitions live in RolePicker
  // (PanelPrimitives; RolePermsChips until T1099), shared with every other role
  // gate in the app -- this tab keeps only its row label and hint. Model
  // unchanged (T238 S2/S3):
  //   ownerOnly            -> owner only
  //   visibleTo []         -> everyone
  //   visibleTo [a,b]      -> those roles (and owner)
  const ownerOnly=!!c.ownerOnly;
  const all=!ownerOnly&&(!Array.isArray(c.visibleTo)||c.visibleTo.length===0);
  // T1916: a standalone setting, so the label sits ABOVE a full-width role
  // field (variant 'field') instead of beside a badge.
  return(
    <div className="py-1.5 space-y-1">
      <span className="block text-xs text-fg-2">{`Who can see this ${noun}`}</span>
      <RolePicker variant="field" title={`Who can see this ${noun}`} value={{visibleTo:c.visibleTo,ownerOnly:c.ownerOnly}}
        onChange={p=>ch({visibleTo:p.visibleTo,ownerOnly:p.ownerOnly})}/>
      <p className="text-2xs text-fg-faint leading-snug">{ownerOnly
        ? `Owner only — check a role to share this ${noun}.`
        : (all ? `Every role sees this ${noun} — uncheck a role to take it away.` : `Only the checked roles see this ${noun}. Owner always does.`)}</p>
      {/* T697: a view preference, not a gate -- so a switch of its own and never a
          state of the role list, where "owner" stays locked on. Off the page for a
          page tab (it has Hide of its own) and for forms (a field missing for one
          person is a wrong form). With Owner only on it would mean "nobody", so it
          is greyed there with the reason, not removed (T1123). */}
      {ownerHide && (
        <div className="pt-2">
          <label className={'flex items-center justify-between py-1 select-none ' + (ownerOnly ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer')}>
            <span className="text-xs text-fg-2">Hide from owner in Live</span>
            <Toggle checked={!ownerOnly && !!c.hideForOwner} disabled={ownerOnly} onChange={v=>ch({hideForOwner:v||undefined})}/>
          </label>
          <p className="text-2xs text-fg-faint leading-snug">{ownerOnly
            ? `Only the owner sees this ${noun}, so it cannot be hidden from the owner.`
            : `Keeps the Live view of an owner who can open Designer tidy. Everyone else still sees this ${noun}, and Designer always shows it. It does not protect data.`}</p>
        </div>
      )}
    </div>
  );
}


function ColorsTab({c,ch,widgetType,tableId}){   // T1498: `fields` had no producer
  if(widgetType==="stat") return(
    <div className="space-y-4">
      <F label="Colour conditions">
        {/* T1032 (the maintainer, colour audit): the two colour sources made explicit.
            StatTile precedence: rule bg > Display background > surface. */}
        <p className="text-xs text-fg-faint leading-relaxed">Rules colour the number. A matching rule with its background swatch ON also takes over the tile background — the Display → Background colour is the resting state.</p>
        <ColorRulesEditor rules={c.colorRules??[]} onChange={rules=>ch({colorRules:rules})}/>
      </F>
    </div>
  );
  // T1394: the tree is a row-based renderer too -- same rules, same editor.
  // T1404: the timer's entries are rows of its table -- same rules, same editor, same resolver on the row.
  // T1437: scheduler and matrix belong here too. db5d1134 gave both renderers
  // colour rules (each reads config.colorRules and paints through rowPaint) and
  // put "colors" in their rail -- but never added them to this condition, so the
  // STANDALONE widget opened the chapter and was told the feature does not exist.
  // As a VIEW it worked all along, because the envelope passes widgetType "table".
  // The timer got its branch the same day (9e03da95); these two were missed.
  // T1437: the map joins them -- RouteMap now reads colorRules and paints both the
  // pin and the stop row from them, on screen and on paper.
  if(widgetType==="table" || widgetType==="tree" || widgetType==="timer"
     || widgetType==="scheduler" || widgetType==="matrix" || widgetType==="map"){
    // T276: pre-T276 calendar configs kept their single-select in
    // c.colorByFieldId (the removed Calendar Display COLOR section). Surface it
    // here as the background channel's field so it is visible and clearable;
    // the FIRST edit in this tab migrates it into colorRules and clears the
    // legacy keys. Untouched configs keep rendering through the renderer-side
    // fallback (Calendar eventStyle). Non-calendar hosts never have the key.
    const _legacyId = c.colorByFieldId;
    const _rules = c.colorRules ?? {};
    const _shown = (_legacyId != null && _legacyId !== '' && _rules.backgroundField == null)
      ? { ..._rules, backgroundField: _legacyId, backgroundFieldLabel: c.colorByFieldLabel }
      : _rules;
    const _save = (colorRules) => ch((_legacyId != null && _legacyId !== '')
      ? { colorRules, colorByFieldId: undefined, colorByFieldLabel: undefined, colorMode: undefined }
      : { colorRules });
    return(
      <div className="space-y-4">
        <TableColorRulesEditor colorRules={_shown} onChange={_save} tableId={tableId}/>
      </div>
    );
  }
  return <div className="flex items-center justify-center h-24 text-xs text-fg-faint">Colours not available for this widget type</div>;
}


// T1128: `ListTableTab` deleted. It was the second editor over the drill list's
// `listTable` object -- the first being the drill's own gear, which opens this
// same panel embedded and writes the identical keys. Row height lives in the
// drill's View display tab, columns in its Columns tab, and the source is shown
// there locked (TableCfg's isEmbedded arm) for the same reason this tab showed
// it locked: a drill pointed at another table stops explaining its own number.

function ImageDisplayCfg({c,ch}){
  const [uploading,setUploading]=useState(false);
  const imgDomains=useImageDomains();   // T2385
  const [badPreview,setBadPreview]=useState(null);   // T2180: the src whose preview failed
  const [err,setErr]=useState('');
  const [drag,setDrag]=useState(false);
  const inputRef=useRef(null);
  const mode = c.srcMode ?? (c.src ? 'url' : 'upload');
  const preview = mode==='upload' && c.fileName
    ? `/api/file?name=${encodeURIComponent(c.fileName)}&inline=true&mime_type=${encodeURIComponent(c.mimeType||'image/png')}${fileTokenQS({name:c.fileName,sig:c.fileSig,exp:c.fileExp})}`
    : proxiedImageSrc((c.src||'').trim(), imgDomains);

  async function doUpload(file){
    if(!file) return;
    if(!String(file.type||'').startsWith('image/')){ setErr('Please choose an image file'); return; }
    setUploading(true); setErr('');
    try{
      const fd=new FormData(); fd.append('file',file);
      const res=await apiFetch('/api/upload-file',{method:'POST',body:fd,timeoutMs:0});
      if(res.status===401){ window.location.href='/panel/login'; return; }
      if(!res.ok) throw await uploadError(res);   // T1556
      const br=await res.json();
      ch({srcMode:'upload', fileName:br.name, mimeType:br.mime_type||file.type, src:undefined, alt:c.alt||br.visible_name||file.name, fileSig:br.sig, fileExp:br.exp});
    }catch(e){ setErr('Upload failed: '+String(e?.message||e).slice(0,60)); }
    finally{ setUploading(false); if(inputRef.current) inputRef.current.value=''; }
  }
  // T2180: a link the browser will not show (content policy, hot-link refusal) is
  // copied server-side into the tenant's files -- /api/upload-from-url, SSRF-guarded
  // -- and the widget switches to the uploaded copy.
  async function copyFromUrl(){
    const url=(c.src||'').trim();
    if(!url) return;
    setUploading(true); setErr('');
    try{
      const res=await apiFetch('/api/upload-from-url',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url}),timeoutMs:0});
      if(res.status===401){ window.location.href='/panel/login'; return; }
      if(!res.ok) throw await uploadError(res);
      const br=await res.json();
      if(!br.is_image && !String(br.mime_type||'').startsWith('image/')){ setErr('That link is not an image'); return; }
      ch({srcMode:'upload', fileName:br.name, mimeType:br.mime_type||'image/png', src:undefined, alt:c.alt||br.visible_name||'', fileSig:br.sig, fileExp:br.exp});
    }catch(e){ setErr('Could not copy the image: '+String(e?.message||e).slice(0,80)); }
    finally{ setUploading(false); }
  }
  function clearImg(){ ch({fileName:undefined, mimeType:undefined, src:undefined, fileSig:undefined, fileExp:undefined}); }

  return(<div className="space-y-3">
    <F label="Source">
      <div className="flex gap-1.5">
        <button onClick={()=>ch({srcMode:'upload'})} className={'flex-1 py-1.5 text-xs rounded-lg border transition-colors inline-flex items-center justify-center gap-1.5 '+(mode==='upload'?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}><Upload size={14}/>Upload</button>
        <button onClick={()=>ch({srcMode:'url'})} className={'flex-1 py-1.5 text-xs rounded-lg border transition-colors inline-flex items-center justify-center gap-1.5 '+(mode==='url'?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}><Link2 size={14}/>Link</button>
      </div>
    </F>

    {mode==='upload' ? (
      <div
        onDragOver={e=>{e.preventDefault();setDrag(true);}}
        onDragLeave={()=>setDrag(false)}
        onDrop={e=>{e.preventDefault();setDrag(false);doUpload(e.dataTransfer.files?.[0]);}}
        onClick={()=>inputRef.current?.click()}
        className={'rounded-lg border-2 border-dashed cursor-pointer transition-colors flex flex-col items-center justify-center gap-1.5 py-5 px-3 text-center '+(drag?'border-accent bg-accent-bg':'border-line hover:border-accent/60 bg-surface')}>
        {preview ? (
          <img src={preview} alt="" loading="lazy" className="max-h-24 max-w-full rounded-lg object-contain"/>
        ) : (
          <><ImageIcon size={22} className="text-fg-faint"/><span className="text-xs text-fg-faint">{uploading?'Uploading…':'Drop image here or click to upload'}</span></>
        )}
        <input ref={inputRef} type="file" accept="image/*" className="hidden" onChange={e=>doUpload(e.target.files?.[0])}/>
      </div>
    ) : (
      <F label="Image URL">
        <FI value={c.src??''} onChange={v=>ch({src:v, srcMode:'url', fileName:undefined, mimeType:undefined, fileSig:undefined, fileExp:undefined})} placeholder="https://…"/>
        {preview && badPreview!==preview && <img src={preview} alt="" loading="lazy" onError={()=>setBadPreview(preview)} className="mt-2 max-h-24 max-w-full rounded-lg object-contain border border-line"/>}
        {preview && badPreview===preview && <p className="mt-2 text-xs text-red-500">{IMAGE_LOAD_ERROR} {IMAGE_LINK_HINT}</p>}
        {preview && <button onClick={copyFromUrl} disabled={uploading} className="mt-2 text-xs text-accent hover:underline inline-flex items-center gap-1 disabled:opacity-50"><Upload size={12}/>{uploading?'Copying…':'Copy into edablo'}</button>}
      </F>
    )}
    {(mode==='upload' && c.fileName) && (
      <button onClick={clearImg} className="text-xs text-fg-faint hover:text-red-500 inline-flex items-center gap-1"><Trash2 size={12}/>Remove image</button>
    )}
    {err && <p className="text-xs text-red-400">{err}</p>}

    {/* T1053 S7: Fit and Align -> View display (ImageAppearanceCfg), "Link (open
        on click)" -> Interactions. This tab is the image's DATA: where the file
        comes from and what it is called. Keys unchanged (fit, align, href). */}
    <F label="Alt text"><FI value={c.alt??''} onChange={v=>ch({alt:v})} placeholder="Describe the image (optional)"/></F>
  </div>);
}

// T1777 S2: the tile's Display chapter gained the NUMBER FORMAT block, which
// used to sit in Data Source. It is imported from the widget rather than
// reimplemented -- the same block serves the Count and Multi types and the
// renderer honours its keys for every type, so a second copy would drift.
function StatTileDisplayCfg({c,ch}){
  // T1032: Align joins Value size so the record inspector and the page WCP share
  // ONE control (the maintainer 2026-08-16: "size i align zrob jak w pozostalych
  // kontrolkach - reuzyj"). Same IcoBtn row every other display tab uses.
  const aligns=[{v:'left',ico:Ico.alignL,t:'Left'},{v:'center',ico:Ico.alignC,t:'Centre'},{v:'right',ico:Ico.alignR,t:'Right'}];
  return(
    <div className="space-y-3 pt-3 border-t border-line">
      <NumberFormatBlock c={c} ch={ch}/>
      <F label="Value size">
        <div className="flex gap-1.5">
          {VALUE_SIZES_CFG.map(s=>(<button key={s.value} onClick={()=>ch({textSize:s.value})}
            className={'flex-1 py-1.5 text-xs font-semibold rounded-lg border transition-colors '+((c.textSize??'md')=== s.value?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>
            {s.label}</button>))}
        </div>
      </F>
      <F label="Align">
        <div className="flex items-center gap-0.5">
          {aligns.map(a=>(<IcoBtn key={a.v} ico={a.ico} active={(c.align??'center')===a.v} onClick={()=>ch({align:a.v})} title={a.t} sq/>))}
        </div>
      </F>
    </div>
  );
}

function TableDisplayCfg({c,ch,widgetId,onUpdateLayout,fullBleed=false}){
  function handleSizeChange(field,val){
    const wsize=field==='widgetSize'?val:(c.widgetSize??'M');
    const rh2  =field==='rowHeight'?val:(c.rowHeight??ROW_HEIGHT_DEFAULT);
    ch({[field]:val});
    if(onUpdateLayout)onUpdateLayout(widgetId,{h:calcTableH(wsize,rh2)});
  }
  return(
    <div className="space-y-3 pt-3 border-t border-line">
      {/* T1136 S2b: the table's height UI was an inline pre-T80-S5 copy with
          hardcoded EN strings, so it never picked up the shared control's
          Fill segment (FillModeCtx). Replaced with the shared control - same
          Auto/Fixed semantics, i18n'd copy, Fill button on eligible pages. */}
      <HeightModeControl c={c} ch={ch} fullBleed={fullBleed} />
      {/* T1387: the ladder is RowHeightControl now -- the tree's card rows use
          the same five steps, so the buttons live in one file, not two. */}
      <RowHeightControl value={c.rowHeight??ROW_HEIGHT_DEFAULT} onChange={v=>handleSizeChange('rowHeight',v)} />
      <GridChromeCfg c={c} ch={ch}/>
      <HierarchyCfg c={c} ch={ch}/>
    </div>
  );
}

function ViewAppearanceTab({c,ch}){
  const linkOn  = c.allowCopyLink !== false; // default true
  const pdfCfg  = pdfFromView(c);            // T755: resolved, canon over legacy
  // T763 S4: a view holding a master-detail always has a record selected, so the
  // token menu can offer that record's fields and the preview can sample it. The
  // widget publishes both ids in its print state already (T297), which is also
  // exactly what the export will resolve against -- one source, no second guess.
  // Only when there is exactly ONE: with two master-details a field token has no
  // single meaning, so the menu stays dates-and-names rather than picking for you.
  const mdRecord = (() => {
    let hits = [];
    try {
      hits = Object.values(snapshotPrintStates() || {}).filter(
        st => st && st.viewType === 'master_detail' && st.tableId != null && st.selectedRowId != null);
    } catch { hits = []; }
    return hits.length === 1 ? hits[0] : null;
  })();
  return(
    <div className="space-y-3">
      <F label="Label">
        <div className="flex items-center gap-1">
          <div className="flex items-center gap-0.5 flex-shrink-0">
            <IconPickerButton currentIcon={c.labelIcon ?? null} onSelect={n => ch({ labelIcon: n })} />
            {c.labelIcon && <button onClick={() => ch({ labelIcon: null })} title="Remove icon"
              className="flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2 transition-colors"><Trash2 size={12}/></button>}
          </div>
          <div className="flex-1 min-w-0">
            <FI value={c.label??""} onChange={v=>ch({label:v})} placeholder="View name"/>
          </div>
        </div>
      </F>
      {/* T113 S4b: gate the page-level action buttons for this view. T782: the
          Print toggle is gone -- printing is what the export button does now, so
          the PDF block below governs both. */}
      <div className="space-y-1 pt-3 border-t border-line">
        <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5">Page actions</p>
        <div className="flex flex-col gap-0">
          <label className="flex items-center justify-between py-2 cursor-pointer select-none">
            <div className="flex items-center gap-2 text-xs text-fg-2"><span className="text-fg-faint"><Link2 size={14} /></span>Copy link</div>
            <Toggle checked={linkOn} onChange={v => ch({ allowCopyLink: v })} />
          </label>
          {/* T755 S2: the same block the section and the record toolbar show. */}
          <PdfSettingsBlock
            value={pdfCfg}
            scope="page"
            tableId={mdRecord?.tableId ?? null}
            rowId={mdRecord?.selectedRowId ?? null}
            inheritName={(c.label || '').trim() || null}
            onChange={(patch) => ch({ pdf: { ...pdfCfg, ...patch } })} />
        </div>
      </div>
    </div>
  );
}

// T861: the view's visibility tab is the SHARED one -- same control, same
// tri-state transitions, same {visibleTo, ownerOnly} keys canSeeView /
// can_access_widget read. Until T861 this was forty lines of hand-rolled copy of
// the role control (then RolePermsChips, T244; RolePicker since T1099) that wrote its
// allowlist to `roles` and an ownerOnly toggle of its own -- pixel-identical to
// the real thing and wired to a key no reader consulted, which is precisely why
// nobody noticed the view gate did nothing. Duplication did not merely risk
// drift here; it HID a dead feature behind a control that looked alive.
// What is left is the adapter that migrates the old key forward: read the legacy
// allowlist as visibleTo (viewPerms) and drop it on the first write, so a view
// restricted before today keeps its restriction rather than springing open.
function ViewVisibilityTab({c,ch}){
  const p=viewPerms(c);
  return <VisibilityTab noun="view" ownerHide={false}
    c={{...c, visibleTo:p.visibleTo, ownerOnly:p.ownerOnly}}
    ch={patch=>ch('roles' in c ? {...patch, roles:undefined} : patch)}/>;
}


export {
  calcTableH, TableCfg, GridCfg, SectionHeaderCfg, SectionPdfCfg, FrameControl, ExportControl,
  VisibilityTab, ColorsTab,
  StatTileDisplayCfg, ImageDisplayCfg, TableDisplayCfg, CalendarDisplayCfg, ListDisplayCfg, ChartDisplayCfg, KanbanDisplayCfg, GalleryDisplayCfg, TimelineDisplayCfg, RecordDetailDisplayCfg, ViewAppearanceTab, ViewVisibilityTab,
  DECIMAL_OPTS_CFG, SEPARATOR_OPTS_CFG, VALUE_SIZES_CFG,
};
