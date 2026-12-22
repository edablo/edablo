// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/TimelineDisplayCfg.jsx
// Timeline (Gantt) view display config (T37 S2). Mirrors CalendarDisplayCfg /
// ChartDisplayCfg: fetches the source-table schema with the same getBrFields the
// renderer uses, to populate field pickers. Keys land in view.typeConfig via
// applyEnvelopePatch -- exactly where widgets/Timeline/index.jsx reads them.
// Field refs are stored as STRING ids (D3; never Number()). Colors live in the
// standalone Colors tab (TableColorRulesEditor + clipboard); the open-record
// gate lives in the Interactions tab. Swimlanes (S3): groupFieldId limited to
// the types that yield stable, readable lane keys (select/link/text/collaborators).
import { useEffect, useState } from "react";
import { F } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { HelpTip } from "../../../help/HelpText";   // T1319: shared help registry

// Date-returning field types a bar can anchor on (same set CalendarDisplayCfg accepts).
const TL_DATE_UIDTS = ['Date', 'DateTime', 'CreatedTime', 'LastModifiedTime', 'FormulaDate'];
// Field types usable as a swimlane grouping key (S3).
const TL_GROUP_UIDTS = ['SingleSelect', 'SingleLineText', 'LongText', 'LinkToAnotherRecord', 'MultipleCollaborators'];
const TL_ZOOMS = [{ v: 'day', l: 'Day' }, { v: 'week', l: 'Week' }, { v: 'month', l: 'Month' }, { v: 'quarter', l: 'Quarter' }];
const TL_SIZES = [{ v: 'S', l: 'S' }, { v: 'M', l: 'M' }, { v: 'L', l: 'L' }];
// T1319: what a drag does to the records that depend on the dragged one.
// T1322: fields whose value can fill a bar 0-100 (numeric family, as StatTile's aggregations).
const TL_NUM_UIDTS = ['Number', 'Decimal', 'Percent', 'Currency', 'Rating', 'FormulaNumber', 'Formula', 'Rollup'];
const TL_CASCADE = [{ v: 'off', l: 'Off' }, { v: 'push', l: 'When pushed later' }, { v: 'rigid', l: 'Always' }];
// T1541: task hierarchy. The third of the maintainer's setup tracks is a VISUAL choice
// (does a parent keep its own dates, or span its subtasks), so it is offered
// rather than decided here.
const TL_FOLD = [{ v: 'open', l: 'Expanded' }, { v: 'folded', l: 'Folded' }];
const TL_PARENT_BAR = [{ v: 'row', l: 'Own dates' }, { v: 'bracket', l: 'Spans subtasks' }];

function TimelineDisplayCfg({ c, ch }) {
  const tableId = c.tableId;
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId).then(res => { if (alive) setFields(res?.fields ?? []); }).catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);

  if (!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint pt-3 border-t border-line">Select a data source in the Data tab first</div>;

  const dateOpts = fields.filter(f => TL_DATE_UIDTS.includes(f.uidt)).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }));
  const endOpts = [{ value: '', label: '(none \u2014 1-day bars)' }, ...dateOpts];
  const labelOpts = [{ value: '', label: '(primary field)' }, ...fields.map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  const groupOpts = [{ value: '', label: '(none \u2014 flat list)' }, ...fields.filter(f => TL_GROUP_UIDTS.includes(f.uidt)).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  // T1319: only a SELF-link can be a schedule dependency (the field payload carries link_row_table_id).
  const dependsOpts = [{ value: '', label: '(none)' }, ...fields.filter(f => f.uidt === 'LinkToAnotherRecord' && String(f.link_row_table_id) === String(tableId)).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  // T1541: the parent link is the same SELF-link shape the dependencies field uses.
  const parentOpts = [{ value: '', label: '(none \u2014 flat list)' }, ...dependsOpts.slice(1)];
  const cascade = c.cascadeMode ?? 'off';
  const progressOpts = [{ value: '', label: '(none)' }, ...fields.filter(f => TL_NUM_UIDTS.includes(f.uidt)).map(f => ({ value: String(f.id), label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  const zoom = c.zoom ?? 'week';
  const rowHeight = c.rowHeight ?? 'M';

  return (
    <div className="space-y-3 pt-3 border-t border-line">
      <F label="Start date field">
        <SearchableSelect value={c.startFieldId ?? ''} onChange={v => ch({ startFieldId: v || undefined })} options={dateOpts} />
        {!c.startFieldId && <p className="text-xs text-accent mt-1">Required &mdash; each bar starts on this date.</p>}
      </F>
      <F label="End date field">
        <SearchableSelect value={c.endFieldId ?? ''} onChange={v => ch({ endFieldId: v || undefined })} options={endOpts} />
        <p className="text-xs text-fg-faint mt-1">No end date &rarr; a single-day bar.</p>
      </F>
      <F label="Bar label">
        <SearchableSelect value={c.labelFieldId ?? ''} onChange={v => ch({ labelFieldId: v || undefined })} options={labelOpts} />
      </F>
      <F label="Group by (swimlanes)">
        <SearchableSelect value={c.groupFieldId ?? ''} onChange={v => ch({ groupFieldId: v || undefined })} options={groupOpts} />
        <p className="text-xs text-fg-faint mt-1">Bars stack into collapsible lanes per value; records without a value land in &quot;No group&quot;.</p>
      </F>
      <F label="Parent task field">
        <SearchableSelect value={c.parentFieldId ?? ''} onChange={v => ch({ parentFieldId: v || undefined, ...(v ? {} : { hierarchyCollapsed: undefined, parentBarMode: undefined }) })} options={parentOpts} />
        <p className="text-xs text-fg-faint mt-1">A link to this same table pointing at the parent task. Subtasks sit under their parent, indented, and fold away with it. A record whose parent is filtered out stays visible on its own rather than disappearing with it.</p>
      </F>
      {!!c.parentFieldId && (
        <>
          <F label="Subtasks start">
            <div className="flex gap-1.5">
              {TL_FOLD.map(m => (
                <button key={m.v} onClick={() => ch({ hierarchyCollapsed: m.v === 'folded' ? true : undefined })}
                  className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + ((c.hierarchyCollapsed ? 'folded' : 'open') === m.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{m.l}</button>
              ))}
            </div>
            <p className="text-xs text-fg-faint mt-1">Whether a parent opens showing its subtasks or folded. Each reader&apos;s own folding is remembered per view either way.</p>
          </F>
          <F label="Parent bar">
            <div className="flex gap-1.5">
              {TL_PARENT_BAR.map(m => (
                <button key={m.v} onClick={() => ch({ parentBarMode: m.v === 'row' ? undefined : m.v })}
                  className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + ((c.parentBarMode ?? 'row') === m.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{m.l}</button>
              ))}
            </div>
            <p className="text-xs text-fg-faint mt-1">&quot;Spans subtasks&quot; draws the parent from its earliest subtask to its latest, ignoring its own dates. A parent with no start date is never drawn &mdash; it stays in the unscheduled list.</p>
          </F>
        </>
      )}
      <F label={<>Dependencies field<HelpTip id="timeline.dependsField" /></>}>
        <SearchableSelect value={c.dependsFieldId ?? ''} onChange={v => ch({ dependsFieldId: v || undefined, ...(v ? {} : { cascadeMode: undefined }) })} options={dependsOpts} />
        <p className="text-xs text-fg-faint mt-1">A link to this same table: each record lists what it waits on. Arrows run from a predecessor&apos;s end to the record&apos;s start.</p>
      </F>
      {!!c.dependsFieldId && (
        <F label={<>Move dependents<HelpTip id="timeline.cascade" /></>}>
          <div className="flex gap-1.5">
            {TL_CASCADE.map(m => (
              <button key={m.v} onClick={() => ch({ cascadeMode: m.v === 'off' ? undefined : m.v })}
                className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + (cascade === m.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{m.l}</button>
            ))}
          </div>
        </F>
      )}
      <F label={<>Progress field<HelpTip id="timeline.progressField" /></>}>
        <SearchableSelect value={c.progressFieldId ?? ''} onChange={v => ch({ progressFieldId: v || undefined })} options={progressOpts} />
        <p className="text-xs text-fg-faint mt-1">A number 0&ndash;100: the bar fills from the left by that share.</p>
      </F>
      <F label="Default zoom">
        <div className="flex gap-1.5">
          {TL_ZOOMS.map(z => (
            <button key={z.v} onClick={() => ch({ zoom: z.v })}
              className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + (zoom === z.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{z.l}</button>
          ))}
        </div>
      </F>
      <F label="Bar height">
        <div className="flex gap-1.5">
          {TL_SIZES.map(s => (
            <button key={s.v} onClick={() => ch({ rowHeight: s.v })}
              className={'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors ' + (rowHeight === s.v ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60')}>{s.l}</button>
          ))}
        </div>
      </F>
    </div>
  );
}

export default TimelineDisplayCfg;
