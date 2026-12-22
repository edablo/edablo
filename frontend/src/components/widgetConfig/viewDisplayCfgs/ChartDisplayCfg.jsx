// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ChartDisplayCfg.jsx
// Extracted 1:1 from DisplayTabs.jsx (AUD-13); re-exported there for back-compat.
import { useEffect, useState } from "react";
import { F, FI, FS, Seg, Toggle } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import StaleFieldNote from "../StaleFieldNote";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import LinkedDimensionFilter, { linkTargetOf } from "../LinkedDimensionFilter";   // T1109
import { HelpTip } from "../../../help/HelpText";   // T1112: shared help registry
import ProgressDisplayCfg from "./ProgressDisplayCfg";   // T2169: the progress bar's own short chapter
import { canonChartFieldIds } from "../../../utils/chartFieldIds";   // T2214

const CHART_AGG_OPTS=[{value:'count',label:'Count of records'},{value:'sum',label:'Sum'},{value:'avg',label:'Average'},{value:'median',label:'Median'},{value:'min',label:'Min'},{value:'max',label:'Max'},{value:'distinct',label:'Distinct count'}];
const CHART_BUCKET_OPTS=[{value:'day',label:'Day'},{value:'week',label:'Week'},{value:'month',label:'Month'},{value:'year',label:'Year'}];
// T1042: 'auto' rotates once the categories get dense; the explicit angles are
// for the cases the heuristic cannot know about (long surnames vs short months).
const CHART_XLABEL_OPTS=[{value:'auto',label:'Auto'},{value:'0',label:'Horizontal'},{value:'45',label:'45\u00B0'},{value:'90',label:'Vertical'}];
const CHART_LEGEND_OPTS=[{value:'hidden',label:'Hidden'},{value:'top',label:'Top'},{value:'bottom',label:'Bottom'},{value:'left',label:'Left'},{value:'right',label:'Right'}];


function ChartDisplayCfg({c:rawC,ch, section = 'appearance' }){
  // T2214: a bare "8704" read as a deleted field (the schema answers field_8704).
  const c=canonChartFieldIds(rawC);
  const tableId=c.tableId;
  const [fields,setFields]=useState([]);
  useEffect(()=>{
    let alive=true;
    if(!tableId){ setFields([]); return; }
    getBrFields(tableId).then(r=>{ if(alive) setFields(r?.fields??[]); }).catch(()=>{ if(alive) setFields([]); });
    return ()=>{ alive=false; };
  },[tableId]);
  if(!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const x=c.x||{}; const grp=c.group||{}; const y=c.y||{};
  const fieldOpts=[{value:'',label:'(select field)'},...fields.map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  const groupOpts=[{value:'',label:'(none - single series)'},...fields.map(f=>({value:String(f.id),label:f.title,icon:<FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12}/>}))];
  const xField=fields.find(f=>String(f.id)===x.fieldId);
  const grpField=fields.find(f=>String(f.id)===String(grp.fieldId||''));
  // T1109: non-null only for a link dimension -- LinkedDimensionFilter renders
  // nothing otherwise, so no guard is repeated at the call sites below.
  const xLinkTid=linkTargetOf(xField);
  const grpLinkTid=linkTargetOf(grpField);
  const isDateX=!!(xField && /date|time/i.test(xField.uidt||''));
  const agg=y.agg||'count';
  const needsField=agg!=='count';
  const orientation=c.orientation||'vertical';
  const stacking=c.stacking||'none';
  const hasGroup=!!grp.fieldId;
  const setX=(pp)=>ch({x:{...x,...pp}});
  const setY=(pp)=>ch({y:{...y,...pp}});
  const y2=c.y2||{}; const setY2=(pp)=>ch({y2:{...y2,...pp}});
  const titleOf=(id)=>fields.find(f=>String(f.id)===String(id))?.title??null;
  // T68: a chart field picker uses the full field list, so its ref is "dead"
  // only when the field was deleted (a type change is surfaced by the canvas
  // pill, since distinct-count accepts any type). Guarded by a loaded schema.
  const isDead=(v)=>v!=null&&v!==''&&fields.length>0&&!fields.some(f=>String(f.id)===String(v));
  const xDead=isDead(x.fieldId);
  const yDead=needsField&&isDead(y.fieldId);
  const grpDead=isDead(grp.fieldId);

  // T1777 S2: the chart answers "which field splits the series" in the GROUPING
  // chapter, at the same address a table answers it. Split by SECTION rather
  // than lifted into a second component: grpDead, groupOpts and grpLinkTid are
  // all derived from `c` above, and a separate component would derive them
  // again. PivotDisplayCfg already takes a `section` for exactly this reason --
  // this is that pattern, not a new one.
  // STACKING deliberately stays in Display: it is how an EXISTING split is
  // drawn, not part of choosing the split.
  if (section === 'grouping') {
    return (
      <div className="space-y-3">

        <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Group (stacking)</p>
        <F label="Group bars by">
          <SearchableSelect clearable value={grpDead?'':(grp.fieldId||'')} onChange={v=>ch({group:v?{fieldId:v,fieldLabel:titleOf(v)}:null})} options={groupOpts} placeholder="Search field"/>
          {grpDead&&<StaleFieldNote label={grp.fieldLabel} onClear={()=>ch({group:null})}/>}
        </F>
        {/* T1109: stacking by a linked record, and filtering that link -- the
            pivot's group axis has had both since T1031; the chart refused link
            groups outright. */}
        <LinkedDimensionFilter linkTableId={grpLinkTid} label="Filter groups" value={grp.filter}
          onChange={f=>ch({group:{...grp,filter:f}})}
          surface="chart"/>
      </div>
    );
  }

  const y2Dead=!!y2.agg&&y2.agg!=='count'&&isDead(y2.fieldId);
  const isPieLike=(c.chartType||'bar')==='pie'||(c.chartType||'bar')==='donut'
    ||c.chartType==='progress';   // T2169: no axes, so no second axis either

  // T1778 (the maintainer, 2026-09-19): the chart answers "what number is this" in the
  // METRICS chapter, the address the pivot has used since T1031. Before this it
  // sat in Display between the chart type and the legend -- so one widget filed
  // the measure as a chapter and the other as an appearance setting.
  //
  // What moved is the MEASURE (aggregate + value field), for both axes. What
  // stayed is DRAWING: the axis labels, the Y2 chart type, stacking, legend.
  // The Y2 label and type still appear only once `y2.agg` is set -- and that
  // switch now lives one chapter over. Deliberate: a label for an axis that does
  // not exist is worse than a label that appears with it.
  //
  // Same `section` split as the Grouping chapter above, and for the same reason:
  // agg, y, y2, fieldOpts, yDead, y2Dead and isPieLike are all derived from `c`
  // above -- which is also why this block sits HERE and not next to the grouping
  // one: it reads y2Dead and isPieLike, declared on the two lines above. The
  // first attempt put it higher, where it read better, and check_use_before_define
  // returned three hits.
  if (section === 'metrics') {
    return (
      <div className="space-y-3">
        <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5">Y axis</p>
        <F label="Aggregate">
          <FS value={agg} onChange={v=>setY({agg:v})} options={CHART_AGG_OPTS}/>
        </F>
        {needsField && (
          <F label="Value field">
            <SearchableSelect clearable value={yDead?'':(y.fieldId||'')} onChange={v=>setY({fieldId:v||undefined,fieldLabel:v?titleOf(v):undefined})} options={fieldOpts} placeholder="Search field"/>
            {yDead&&<StaleFieldNote label={y.fieldLabel} onClear={()=>setY({fieldId:undefined,fieldLabel:undefined})}/>}
          </F>
        )}
        {!isPieLike && <>
        <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Second Y axis (combo)</p>
        <F label="Aggregate">
          <FS value={y2.agg||''} onChange={v=>ch({y2:v?{...y2,agg:v}:null})} options={[{value:'',label:'(none)'},...CHART_AGG_OPTS]}/>
        </F>
        {y2.agg && y2.agg!=='count' && (
          <F label="Value field">
            <SearchableSelect clearable value={y2Dead?'':(y2.fieldId||'')} onChange={v=>setY2({fieldId:v||undefined,fieldLabel:v?titleOf(v):undefined})} options={fieldOpts} placeholder="Search field"/>
            {y2Dead&&<StaleFieldNote label={y2.fieldLabel} onClear={()=>setY2({fieldId:undefined,fieldLabel:undefined})}/>}
          </F>
        )}
        </>}
      </div>
    );
  }


  // T2169: a progress bar answers the Display chapter with ITS settings only --
  // status field, roles, label, legend, bar order -- and none of the chart's.
  // T2418: the chart type picker stays on top of the progress chapter too --
  // 'progress' is one of its options, so hiding it there left no way back.
  const chartTypeField=(
    <F label="Chart type">
      <FS value={c.chartType||'bar'} onChange={v=>ch({chartType:v})} options={[
        {value:'bar',label:'Bar'},{value:'line',label:'Line'},{value:'area',label:'Area'},{value:'pie',label:'Pie'},
        {value:'donut',label:'Donut'},{value:'scatter',label:'Scatter'},{value:'funnel',label:'Funnel'},
        {value:'progress',label:'Progress bar'}]}/>
    </F>
  );
  if (c.chartType==='progress') return <ProgressDisplayCfg c={c} ch={ch} fields={fields} head={chartTypeField}/>;

  return(
    <div className="space-y-3 pt-3 border-t border-line">
      {chartTypeField}
      {(c.chartType||'bar')==='bar' && (
        <F label="Bar orientation">
          <Seg value={orientation} onChange={v=>ch({orientation:v})} options={[{value:'vertical',label:'Vertical'},{value:'horizontal',label:'Horizontal'}]}/>
        </F>
      )}

      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">X axis</p>
      <F label="Field">
        <SearchableSelect clearable value={xDead?'':(x.fieldId||'')} onChange={v=>setX({fieldId:v||undefined,fieldLabel:v?titleOf(v):undefined,filter:null})} options={fieldOpts} placeholder="Search field"/>
        {xDead&&<StaleFieldNote label={x.fieldLabel} onClear={()=>setX({fieldId:undefined,fieldLabel:undefined,filter:null})}/>}
      </F>
      {/* T1109: an X axis that groups by a linked record can carry conditions on
          the LINKED table -- "only the employees I book time for" -- instead of
          forcing a lookup column across every row of the source table. Changing
          the field drops the tree: conditions compiled against table A on a
          field now pointing at table B make the backend answer 400 (the pivot
          pickers drop it the same way). */}
      <LinkedDimensionFilter linkTableId={xLinkTid} value={x.filter} onChange={f=>setX({filter:f})}
        surface="chart"/>
      {isDateX && (
        <F label="Date grouping">
          <FS value={x.dateBucket||'month'} onChange={v=>setX({dateBucket:v})} options={CHART_BUCKET_OPTS}/>
        </F>
      )}
      {/* T1053 S2a: "Sort by" and "Order" moved to the Sort tab (ChartSortCfg).
          Keys unchanged (c.x.sort / c.x.order), so existing charts keep theirs. */}
      <label className="flex items-center justify-between py-1.5 cursor-pointer select-none">
        <span className="text-xs text-fg-2">Include empty records</span>
        <Toggle checked={!!x.includeEmpty} onChange={v=>setX({includeEmpty:v})}/>
      </label>
      {/* T1113: named for what it does. "Max categories (Top N)" said neither
          half -- under an alphabetical axis it reads as "the first five
          alphabetically", and the maintainer's own description of the feature was "N
          records", which is wrong in the other direction (each surviving
          category still aggregates all of its rows). The label says CATEGORIES
          and BY VALUE; the ordering rule lives in the registry entry. */}
      <F label={<>Top categories by value<HelpTip id="chart.topN" /></>}>
        <input type="number" min="0" value={x.limit ?? ''} placeholder="All"
          onChange={e=>{ const n=parseInt(e.target.value,10); setX({limit:(isNaN(n)||n<=0)?undefined:n}); }}
          className="w-full text-xs px-2 py-1.5 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent"/>
      </F>
      {!isPieLike && !((c.chartType||'bar')==='bar'&&orientation==='horizontal') && (
        <F label="Label angle">
          <FS value={c.xLabelAngle||'auto'} onChange={v=>ch({xLabelAngle:v})} options={CHART_XLABEL_OPTS}/>
        </F>
      )}

      {/* T1778: the MEASURE (aggregate + value field) answers "what number is
          this", which is the Metrics chapter -- the same address the pivot has
          used since T1031. The LABEL stays here: it is how the axis reads. */}
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Y axis</p>
      <F label="Y axis label">
        <FI value={y.label||''} onChange={v=>setY({label:v})} placeholder="e.g. Count of orders"/>
      </F>

      {/* T1777 S2: WHICH FIELD SPLITS THE SERIES is a grouping question, and a
          table answers it in the Grouping chapter -- so the chart answers it
          there too, at the same address. Split by SECTION rather than lifted
          into a second component: every value below (grpDead, groupOpts,
          grpLinkTid) is derived from `c` up in this function, and a separate
          component would have had to derive them again. PivotDisplayCfg already
          takes a `section` for exactly this reason; this is that pattern, not a
          new one.
          STACKING stays in Display on purpose: it is how an existing split is
          DRAWN, not part of choosing the split.
          T2355: bars only -- area, line and scatter are never summed (see
          chartInner's area arm), so the control would promise nothing. */}
      {hasGroup && (c.chartType||'bar')==='bar' && (
        <F label="Stacking">
          <Seg value={stacking} onChange={v=>ch({stacking:v})} options={[{value:'none',label:'Grouped'},{value:'standard',label:'Stacked'},{value:'100',label:'100%'}]}/>
        </F>
      )}

      {/* T1362: a pie has no axes, so a SECOND axis has nowhere to land -- the
          renderer now draws the pie and drops the combo (chart type decides
          before the second axis, as the PDF path always did). Hidden, not
          greyed: this is a control that depends on the chosen TYPE, the same
          case as "Label angle" above, so it disappears rather than promising
          something the type cannot do. The stored y2 is untouched and comes
          back with the section when the type goes back to bar/line/scatter. */}
      {!isPieLike && <>
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Second Y axis (combo)</p>
      {y2.agg && (
        <F label="Y2 label">
          <FI value={y2.label||''} onChange={v=>setY2({label:v})} placeholder="e.g. Revenue"/>
        </F>
      )}
      {y2.agg && (
        <F label="Y2 chart type">
          <FS value={c.y2Type||'line'} onChange={v=>ch({y2Type:v})} options={[{value:'line',label:'Line'},{value:'scatter',label:'Scatter'},{value:'bar',label:'Bar'}]}/>
        </F>
      )}
      </>}
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5 pt-1">Appearance</p>
      <F label="Legend">
        <FS value={c.legend||'bottom'} onChange={v=>ch({legend:v})} options={CHART_LEGEND_OPTS}/>
      </F>
      {/* T1036: Title/description moved to the shared CommonFields block
          (WidgetConfigPanel) -- the duplicated per-chart Title controls are
          gone; the renderer consumes the shared keys via WidgetHeader. */}
      {/* T1053 S1: "Click bar to see records" moved to the Interactions tab --
          it is a click behaviour, not presentation. The stored key is unchanged
          (clickToRecords), so existing charts keep their setting. */}
    </div>
  );
}

export default ChartDisplayCfg;
