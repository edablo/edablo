// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/CalendarDisplayCfg.jsx
// Extracted 1:1 from DisplayTabs.jsx (AUD-13); re-exported there for back-compat.
import { useEffect, useState } from "react";
import { F, IcoBtn, Ico, Toggle } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import StaleFieldNote from "../StaleFieldNote";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { HelpTip } from "../../../help/HelpText";   // T1112: shared help registry
import CalendarSpecialDaysCfg from "./CalendarSpecialDaysCfg";   // T2050: marker days from another table
import CalendarHoursCfg from "./CalendarHoursCfg";   // T2608: day, 3 days and week with hours

// Calendar view display config (Phase 2 multi-view slice 5). Fetches the source
// table schema itself (same getBrFields the renderer uses) to populate field
// pickers. Keys land in view.typeConfig via applyEnvelopeChange, which is exactly
// where widgets/Calendar/index.jsx reads them. (Deferred to a later slice:
// extra "·"-joined label fields.)
// T272: labelImageFieldId + labelImageSide -- an attachment thumbnail rendered
// INSIDE the event chip, left or right of the text (Airtable "Label image"
// parity). The side control is the SAME IcoBtn alignL/alignR pair the miniature
// card uses (CardContentCfg photoSide), so "decide the side" behaves identically
// on both surfaces.
// T276: the COLOR section is GONE from this tab -- it duplicated the standalone
// Colors tab (rail), whose TableColorRulesEditor now carries a per-channel
// "Color by single-select" fallback. Legacy keys colorMode/colorByFieldId are
// still read by the renderer as a fallback and get migrated + cleared on the
// first edit in the Colors tab (see ColorsTab in DisplayTabs.jsx).
const CAL_DATE_UIDTS = ['Date','DateTime','CreatedTime','LastModifiedTime','FormulaDate'];
// 'auto' is not a height -- it tells the renderer to size each week row to its
// busiest day. Unknown values fall back to M in the renderer, so an older build
// reading an 'auto' view degrades to a normal medium calendar instead of NaN.
const CAL_SIZES = [{v:'S',l:'S'},{v:'M',l:'M'},{v:'L',l:'L'},{v:'auto',l:'Auto'}];
// T280 event size = the CHIP box, a separate axis from row height. Same
// fallback contract as above: an unknown value lands on M in the renderer, so a
// view saved with XL still renders on an older build instead of breaking.
const CAL_EVENT_SIZES = [{v:'XS',l:'XS'},{v:'S',l:'S'},{v:'M',l:'M'},{v:'L',l:'L'},{v:'XL',l:'XL'}];
// T278 default time scale. This is the DESIGNER's default only -- the viewer's
// own pick (the toolbar dropdown) persists in localStorage and wins over it.
const CAL_SCALES = [
  {v:'day',l:'Day'},{v:'3day',l:'3 day'},{v:'week',l:'Week'},
  {v:'2week',l:'2 week'},{v:'month',l:'Month'},
  {v:'custom',l:'Custom days'},{v:'customWeeks',l:'Custom weeks'},
];
// T284 weekend axis: the designer's default + an optional lock, mirroring the
// Default view contract. 'show' is the absent-key default (forward-compat: an
// older build ignores the new keys and keeps today's behaviour). Weekend modes
// only mean anything on week-aligned scales (week / 2 week / month / custom
// weeks) -- the renderer ignores them on rolling day strips.
const CAL_WKND = [{v:'show',l:'Show'},{v:'collapse',l:'Collapse'},{v:'hide',l:'Hide'}];
function CalendarDisplayCfg({c,ch}){
  const tableId=c.tableId;
  const [fields,setFields]=useState([]);
  useEffect(()=>{
    let alive=true;
    if(!tableId){ setFields([]); return; }
    getBrFields(tableId).then(res=>{ if(alive) setFields(res?.fields??[]); }).catch(()=>{ if(alive) setFields([]); });
    return ()=>{ alive=false; };
  },[tableId]);

  if(!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const dateOpts =fields.filter(f=>CAL_DATE_UIDTS.includes(f.uidt)).map(f=>({value:f.id,label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}));
  const titleOpts=[{value:'',label:'(none)'},...fields.map(f=>({value:f.id,label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  // T272b: what can carry a picture is NOT just a native Attachment field.  //  - `attachment_lookup` (backend flag, router_baserow_schema: a Lookup/Formula
  //    whose array_formula_type is "single_file") -- e.g. "Zdjecie" looked up from
  //    a linked table. Airtable offers these in its Label image picker too.
  //  - `URL` -- an address of an EXTERNAL image, used as the <img> src directly.
  // Everything else stays out: a text field that happens to hold a link is not
  // declared as a URL, and guessing from values would be a lottery per row.
  const imageFields=fields.filter(f=>f.uidt==='Attachment'||f.attachment_lookup===true||f.uidt==='URL');
  const imageOpts=[{value:'',label:'(none)'},...imageFields.map(f=>({value:f.id,label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  const titleOf=(id)=>fields.find(f=>String(f.id)===String(id))?.title??null;
  // T68: a picker's stored field is "dead" when it is no longer in that picker's
  // current (type-filtered) option list -- covers both a deleted field and one
  // whose type changed away from what the picker requires. Guarded by a loaded
  // schema so a still-loading fields list is not mistaken for a deletion.
  const inOpts=(opts,v)=>opts.some(o=>o.value!==''&&String(o.value)===String(v));
  const dateDead =c.dateFieldId!=null   &&c.dateFieldId!==''   &&fields.length>0&&!inOpts(dateOpts,c.dateFieldId);
  // T1804 S5: the END of a multi-day event. Same type filter as the start --
  // an interval's two ends have to be the same kind of thing -- minus whichever
  // field is already the start, because a field cannot be both ends of itself.
  const endOpts =[{value:'',label:'(none)'},...dateOpts.filter(o=>String(o.value)!==String(c.dateFieldId))];
  const endDead  =c.endFieldId!=null    &&c.endFieldId!==''    &&fields.length>0&&!inOpts(endOpts,c.endFieldId);
  const titleDead=c.titleFieldId!=null  &&c.titleFieldId!==''  &&fields.length>0&&!fields.some(f=>String(f.id)===String(c.titleFieldId));
  const imageDead=c.labelImageFieldId!=null&&c.labelImageFieldId!==''&&fields.length>0&&!inOpts(imageOpts,c.labelImageFieldId);
  const hasImage=c.labelImageFieldId!=null&&c.labelImageFieldId!==''&&!imageDead;
  const imageSide=c.labelImageSide==='right'?'right':'left';
  const clearImage=()=>ch({labelImageFieldId:undefined,labelImageFieldLabel:undefined});

  return(
    <div className="space-y-3 pt-3 border-t border-line">
      <F label="Date field">
        <SearchableSelect value={dateDead?'':(c.dateFieldId??'')} onChange={v=>ch({dateFieldId:v||undefined,dateFieldLabel:v?titleOf(v):undefined})} options={dateOpts}/>
        {dateDead&&<StaleFieldNote label={c.dateFieldLabel} reason="is no longer a date field" onClear={()=>ch({dateFieldId:undefined,dateFieldLabel:undefined})}/>}
        {!c.dateFieldId&&!dateDead&&<p className="text-xs text-accent mt-1">Required — events are placed on this date.</p>}
      </F>
      {/* T1804 S5 -- THE LAST STAGE, and it is last on purpose. This ticket's own
          warning: a control added before the renderer can honour it promises
          behaviour that does not exist. The renderer now draws a run across the
          days it covers (S2), moves it in one piece (S3) and stretches it by
          either end (S4), so the promise this picker makes is one the grid keeps.
          Empty is the default and means what it has always meant: every event is
          a single day. */}
      <F label={<>End date field<HelpTip id="calendar.endField" /></>}>
        <SearchableSelect value={endDead?'':(c.endFieldId??'')} onChange={v=>ch({endFieldId:v||undefined,endFieldLabel:v?titleOf(v):undefined})} options={endOpts}/>
        {endDead&&<StaleFieldNote label={c.endFieldLabel} reason="is no longer a date field" onClear={()=>ch({endFieldId:undefined,endFieldLabel:undefined})}/>}
        {!c.endFieldId&&!endDead&&<p className="text-xs text-fg-faint mt-1">Optional. With it, an event spans from its date to this one and can be dragged or stretched by either end. Without it, every event is a single day.</p>}
        {dateOpts.length<2&&!c.endFieldId&&<p className="text-xs text-fg-faint mt-1">This table has only one date field, so there is nothing to end on yet.</p>}
      </F>
      <F label="Event label">
        <SearchableSelect value={titleDead?'':(c.titleFieldId??'')} onChange={v=>ch({titleFieldId:v||undefined,titleFieldLabel:v?titleOf(v):undefined})} options={titleOpts}/>
        {titleDead&&<StaleFieldNote label={c.titleFieldLabel} onClear={()=>ch({titleFieldId:undefined,titleFieldLabel:undefined})}/>}
      </F>
      <F label="Label image">
        <SearchableSelect value={imageDead?'':(c.labelImageFieldId??'')} onChange={v=>ch({labelImageFieldId:v||undefined,labelImageFieldLabel:v?titleOf(v):undefined})} options={imageOpts}/>
        {imageDead&&<StaleFieldNote label={c.labelImageFieldLabel} reason="can no longer hold an image" onClear={clearImage}/>}
        {hasImage&&(
          <div className="flex items-center gap-1 mt-1.5">
            <span className="text-xs text-fg-faint mr-1">Side</span>
            <IcoBtn ico={Ico.alignL} active={imageSide==='left'}  onClick={()=>ch({labelImageSide:'left'})}  title="Left" sq/>
            <IcoBtn ico={Ico.alignR} active={imageSide==='right'} onClick={()=>ch({labelImageSide:'right'})} title="Right" sq/>
            <button onClick={clearImage} className="ml-2 text-xs text-fg-faint hover:text-red-500">Remove</button>
          </div>
        )}
        {imageFields.length===0
          ? <p className="text-xs text-fg-faint mt-1">This table has no attachment, attachment-lookup or URL field — events render text only.</p>
          : !hasImage&&!imageDead&&<p className="text-xs text-fg-faint mt-1">Optional thumbnail shown inside the event chip. Attachments, looked-up attachments and image URLs all work.</p>}
      </F>
      <F label={<>Row height<HelpTip id="calendar.rowHeight" /></>}>
        <div className="flex gap-1.5">
          {CAL_SIZES.map(s=>(<button key={s.v} onClick={()=>ch({size:s.v})}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors '+((c.size??'M')===s.v?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>{s.l}</button>))}
        </div>
        <p className="text-xs text-fg-faint mt-1">How many events a day cell budgets before "+N more".</p>
      </F>
      <F label={<>Event size<HelpTip id="calendar.eventSize" /></>}>
        <div className="flex gap-1.5">
          {CAL_EVENT_SIZES.map(s=>(<button key={s.v} onClick={()=>ch({eventSize:s.v})}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors '+((c.eventSize??'M')===s.v?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>{s.l}</button>))}
        </div>
        <p className="text-xs text-fg-faint mt-1">How big one event is drawn -- thumbnail and label.</p>
      </F>
      <F label="Default view">
        <SearchableSelect value={c.defaultScale??'month'} onChange={v=>ch({defaultScale:v||undefined})}
          options={CAL_SCALES.map(s=>({value:s.v,label:s.l}))}/>
        {(c.defaultScale??'month')==='custom'&&(
          <div className="flex items-center gap-2 mt-1.5">
            <span className="text-xs text-fg-faint">Days</span>
            <input type="number" min={1} max={6} value={c.defaultCustomDays??3}
              onChange={e=>{const n=Math.min(6,Math.max(1,parseInt(e.target.value,10)||3));ch({defaultCustomDays:n});}}
              className="w-16 px-1.5 py-1 text-xs border border-line rounded-lg bg-surface text-fg-2"/>
            <span className="text-xs text-fg-faint">max 6 — beyond that use Custom weeks</span>
          </div>
        )}
        {(c.defaultScale??'month')==='customWeeks'&&(
          <div className="flex items-center gap-2 mt-1.5">
            <span className="text-xs text-fg-faint">Weeks</span>
            <input type="number" min={1} max={12} value={c.defaultCustomWeeks??3}
              onChange={e=>{const n=Math.min(12,Math.max(1,parseInt(e.target.value,10)||3));ch({defaultCustomWeeks:n});}}
              className="w-16 px-1.5 py-1 text-xs border border-line rounded-lg bg-surface text-fg-2"/>
            <span className="text-xs text-fg-faint">max 12</span>
          </div>
        )}
        <label className="flex items-center justify-between mt-2 cursor-pointer select-none">
          <span className="text-xs text-fg-2">Viewers can switch the view</span>
          <Toggle checked={!c.lockScale} onChange={v=>ch({lockScale:v?undefined:true})}/>
        </label>
        <p className="text-xs text-fg-faint mt-1">
          {c.lockScale ? 'Locked \u2014 viewers always see this scale.' : 'Viewers can switch scales in the toolbar.'}
          <HelpTip id="calendar.defaultScale" params={{ locked: !!c.lockScale }} />
        </p>
      </F>
      <CalendarHoursCfg c={c} ch={ch} fields={fields} />
      <F label="Weekends">
        <div className="flex gap-1.5">
          {CAL_WKND.map(s=>(<button key={s.v} onClick={()=>ch({defaultWeekendMode:s.v==='show'?undefined:s.v})}
            className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors '+((c.defaultWeekendMode??'show')===s.v?'bg-accent-tint/10 text-accent border-accent':'bg-surface text-fg-faint border-line hover:border-accent/60')}>{s.l}</button>))}
        </div>
        <label className="flex items-center justify-between mt-2 cursor-pointer select-none">
          <span className="text-xs text-fg-2">Viewers can change weekend display</span>
          <Toggle checked={!c.lockWeekend} onChange={v=>ch({lockWeekend:v?undefined:true})}/>
        </label>
        <p className="text-xs text-fg-faint mt-1">
          {c.lockWeekend ? 'Locked \u2014 weekends always render this way.' : 'Viewers can change it in the toolbar.'}
          <HelpTip id="calendar.weekends" params={{ locked: !!c.lockWeekend }} />
        </p>
      </F>
      <CalendarSpecialDaysCfg c={c} ch={ch} />
    </div>
  );
}

export default CalendarDisplayCfg;
