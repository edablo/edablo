// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scheduler/Config.jsx -- T1307: the scheduler's Data tab.
import { useBrMeta } from '../../hooks/useBrMeta';
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup, ToggleRow as Toggle, RolePicker } from '../../components/widgetConfig/PanelPrimitives';
import { HelpNote } from '../../help/HelpText';   // T1349: registry help on the load-bearing settings
import { F, FI, EMPTY_OPTION as EMPTY } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven
import LinkedDimensionFilter, { linkTargetOf } from '../../components/widgetConfig/LinkedDimensionFilter';   // T2593: which linked rows are rows of the board
import { labelFieldOptions } from '../../components/widgetConfig/labelFieldOptions';

function S({ v, o, opts = [], dis = false }) { return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} disabled={dis} />; }
const PHONE_DAY = [{ value: 'board', label: 'Board (scrolls sideways)' }, { value: 'list', label: 'List by hour' }];   // T2593
const SCALES = [{ value: 'day', label: 'Day (hours)' }, { value: 'week', label: 'Week (days)' }, { value: 'month', label: 'Month (days)' }];
const HOURS = Array.from({ length: 25 }, (_, h) => ({ value: h, label: String(h).padStart(2, '0') + ':00' }));
const UNITS = [{ value: 'minutes', label: 'Minutes' }, { value: 'hours', label: 'Hours' }];   // T1539: mirrors Timer/Config.jsx

// T1373 S2: everything below the table picker is shared with the VIEW case
// (viewDisplayCfgs/SchedulerDisplayCfg), where the data widget owns the table.
export function SchedulerFieldsCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  const opt = f => ({ value: f.id, label: f.title });
  const resOpts = [EMPTY, ...fields.filter(f => f.uidt === 'SingleSelect' || f.uidt === 'LinkToAnotherRecord').map(opt)];
  const dateOpts = [EMPTY, ...fields.filter(f => f.uidt === 'DateTime' || f.uidt === 'Date').map(opt)];
  const labelOpts = labelFieldOptions(fields);
  // Same set as the Timer's duration picker, and deliberately so: two widgets
  // reading the same column must offer the same columns (Timer/Config.jsx:17).
  const hoursOpts = [EMPTY, ...fields.filter(f => f.uidt === 'Duration' || f.uidt === 'Number' || f.uidt === 'Decimal')
    .map(f => ({ value: f.id, label: f.title + (f.uidt === 'Duration' ? '' : ' (number)') }))];
  const hoursF = fields.find(f => String(f.id) === String(c.hoursFieldId)) || null;
  // T1539: capacity can live on the RESOURCE, which means on a row of ANOTHER
  // table -- so its columns come from that table's schema, not from this one.
  // Only a link resource has such a row; a select or text resource builds its
  // lanes from a field's options, which carry no record (Scheduler/lanes.js).
  const resF = fields.find(f => String(f.id) === String(c.resourceFieldId)) || null;
  const resIsLink = resF?.uidt === 'LinkToAnotherRecord';
  const { fields: resFields } = useBrMeta(resIsLink ? resF?.link_row_table_id : null);
  // Duration is deliberately NOT offered. This number is "hours per window", and
  // a Duration column is seconds -- reading one as the other is a 3600x error
  // that renders as a plausible-looking bar rather than as a fault (the same trap
  // step 7 of this ticket's Verify field exists to catch on the hours side).
  // Leaving a type out of a PICKER is not the hole T1123 forbids; that rule is
  // about setup chapters, and the boundary is stated in FieldWidgetDisplayCfg.jsx.
  const capOpts = [EMPTY, ...resFields.filter(f => f.uidt === 'Number' || f.uidt === 'Decimal').map(opt)];
  return (
    <>
        <F label="Resource (rows)" children={<S v={c.resourceFieldId} o={v => ch({ resourceFieldId: v, resourceFilter: null })} opts={resOpts} />} help="scheduler.resource" />
        <LinkedDimensionFilter linkTableId={linkTargetOf(resF)} value={c.resourceFilter} onChange={f => ch({ resourceFilter: f })} label="Filter the rows" />
        <F label="Start time" children={<S v={c.startFieldId} o={v => ch({ startFieldId: v })} opts={dateOpts} />} hint="A date without a time takes the whole day." />
        <F label="End time" children={<S v={c.endFieldId} o={v => ch({ endFieldId: v })} opts={dateOpts} />} hint="Without an end a block is one hour long (shown one hour wide on the week scale) and cannot be resized." />
        <F label="Block label" children={<S v={c.labelFieldId} o={v => ch({ labelFieldId: v })} opts={labelOpts} />} />
        <SetupGroup label="Board">
          <F label="Default scale" children={<S v={c.scale ?? 'week'} o={v => ch({ scale: v })} opts={SCALES} />} hint="Viewers switch between day, week and month; this is what the page opens with." />
          <div className="grid grid-cols-2 gap-2">
            <F label="Day starts" children={<S v={c.dayStart ?? 6} o={v => ch({ dayStart: Number(v) })} opts={HOURS.slice(0, 24)} />} />
            <F label="Day ends" children={<S v={c.dayEnd ?? 22} o={v => ch({ dayEnd: Number(v) })} opts={HOURS.slice(1)} />} />
          </div>
          <F label="Day scale on a phone" children={<S v={c.phoneDay ?? 'board'} o={v => ch({ phoneDay: v })} opts={PHONE_DAY} />} hint="The list shows the day hour by hour, with one row for each block and a picker for one resource. Week and month always use the board." />
          {/* T1751: dragging or resizing a block REWRITES the start / end (and the
              resource, when it lands on another row), so it takes the same
              per-role badge every other write operation carries. Enforced by
              applyOpRoleGates -- ViewRouter for the scheduler VIEW,
              InterfaceCanvas for the standalone WIDGET. */}
          <Toggle label="Blocks can be dragged" on={c.allowDragEdit !== false} set={v => ch({ allowDragEdit: v })}
            aux={c.allowDragEdit !== false && <RolePicker title="Roles that can drag blocks" value={c.allowDragEditPerms}
              onChange={np => ch({ allowDragEditPerms: np })} />} />
          {c.allowDragEdit !== false && <HelpNote id="scheduler.dragEdit" />}
          <Toggle label="Show an Unassigned row" on={c.showUnassigned !== false} set={v => ch({ showUnassigned: v })} hint="Records with no resource yet; drag them onto a row to assign." />
        </SetupGroup>
        {/* T1539: the planner's question is "who is overbooked next week", which the
            board could not answer -- it showed WHEN, never HOW MUCH. Capacity is
            per WINDOW, not per day, because that is the unit the answer is read in
            ("40 h a week"). Where a block's hours COME FROM is the maintainer's decision of
            2026-09-11: a FIELD ON THE ROW, never the block's length on the calendar.
            Length looks like the honest measure -- it is what the viewer can see --
            and on the bench one multi-day block reads as 168 h against a 40 h week,
            which is the clock counted as work rather than an overload. A block whose
            hours field is empty is not counted, and the bar marks how many were left
            out instead of quietly running short. Leave capacity at 0 and the row keeps
            exactly the look it had before this chapter existed. */}
        <SetupGroup label="Workload">
          <F label="Hours per block"
             children={<S v={c.hoursFieldId} o={v => ch({ hoursFieldId: v })} opts={hoursOpts} />}
             hint="Duration or number column holding how much work the block is. Empty = no workload bar; a record with this field empty is not counted." />
          {hoursF && hoursF.uidt !== 'Duration'
            && <F label="Number unit"
                  children={<S v={c.hoursUnit ?? 'minutes'} o={v => ch({ hoursUnit: v })} opts={UNITS} />}
                  hint="How to read a plain number column. A Duration column is always seconds and needs no unit." />}
          <F label="Capacity per window (hours)"
             children={<FI type="number" value={c.capacityHours ?? ''} onChange={v => ch({ capacityHours: v === '' ? 0 : Number(v) })} placeholder="e.g. 40" />}
             hint="Hours one resource can take in the window on screen. Empty or 0 = no workload bar." />
          {/* Present and greyed, never absent (DESIGN_style, T1123): a designer
              looking for per-resource capacity must find out that it EXISTS and
              why this board cannot use it. Absent, the feature is indistinguishable
              from one nobody built. The stale id is left in the config on purpose
              when the resource stops being a link -- index.jsx ignores it, and
              switching back restores the setting instead of silently losing it. */}
          <F label="Capacity from the resource"
             children={<S v={c.capacityFieldId} o={v => ch({ capacityFieldId: v })} opts={capOpts} dis={!resIsLink} />}
             hint={resIsLink
               ? 'Number column on the resource record, in hours. Filled = that resource has its own capacity; empty = it uses the figure above.'
               : 'Available when the resource is a Link field. A select or text resource has no record for the number to live on.'} />
          <F label="Overload above (%)"
             children={<FI type="number" value={c.overloadPct ?? ''} onChange={v => ch({ overloadPct: v === '' ? 100 : Number(v) })} placeholder="100" />}
             hint="At or above this the bar turns red. 100 = red only when the resource is genuinely over capacity." />
        </SetupGroup>
    </>
  );
}

// T1776: the Data chapter is the TABLE and nothing else. SchedulerFieldsCfg used to render
// here as well as in the Display chapter of the same widget viewed as a view --
// one component, two chapters, depending only on how it was mounted. It now
// renders in Display for both (viewDisplayCfgs/index.js), so "where do I set the
// axes" has one answer.
export default function SchedulerConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  return (
    <div className="space-y-3">
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, resourceFieldId: '', resourceFilter: null, startFieldId: '', endFieldId: '', labelFieldId: '' })} opts={tableOpts} />} />
    </div>
  );
}
