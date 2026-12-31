// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timer/Config.jsx -- T1304: the timer's Data tab.
import { useBrMeta } from '../../hooks/useBrMeta';
import { useCurrentPerson } from '../../hooks/useCurrentPerson';   // T2628: which table holds the people
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup, TEXT_UIDTS as TEXT } from '../../components/widgetConfig/PanelPrimitives';
import LinkedDimensionFilter, { linkTargetOf } from '../../components/widgetConfig/LinkedDimensionFilter';   // T1376
import { F, emptyOption } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven

function S({ v, o, opts = [] }) {
  return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />;
}
const UNITS = [{ value: 'minutes', label: 'minutes' }, { value: 'hours', label: 'hours (2 decimals)' }];

// T1777: the unit a duration is WRITTEN IN is formatting, not source -- the
// Data chapter defines which field the timer writes to, this decides how the
// number reads. Exported for viewDisplayCfgs/TimerDisplayCfg.
// It is only offered when the target is NOT a native Duration field, which
// carries its own unit; that condition moves here with the control, so the
// chapter stays honest about when the setting exists at all.
export function TimerUnitCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  const durF = fields.find(f => String(f.id) === String(c.durationFieldId));
  if (!c.durationFieldId) return <p className="text-xs text-fg-faint">Pick a Duration field in the Data chapter first.</p>;
  if (durF && durF.uidt === 'Duration') {
    return <p className="text-xs text-fg-faint">This field is a Duration, so it carries its own unit -- there is nothing to choose.</p>;
  }
  return <F label="Number unit" children={<S v={c.durationUnit ?? 'minutes'} o={v => ch({ durationUnit: v })} opts={UNITS} />} />;
}

// T2742: what the clock changes on the record one works on (startLinked.js).
function LinkStart({ tableId, value, onChange }) {
  const { fields } = useBrMeta(tableId);
  const selects = fields.filter(f => f.uidt === 'SingleSelect');
  const field = selects.find(f => String(f.id) === String(value?.fieldId));
  const options = (field?.options || []).map(o => ({ value: o.title, label: o.title }));
  return (<>
    <F label="When the clock starts, change" help="timer.linkStart" children={<Select density="form" className="w-full" value={field ? value.fieldId : ''} disabled={!selects.length}
      onChange={v => onChange(v ? { fieldId: v, from: '', to: '' } : null)} options={[emptyOption('— nothing —'), ...selects.map(f => ({ value: f.id, label: f.title }))]} />}
      hint={tableId && !selects.length ? 'Needs a single select field, such as a status, in the linked table.' : 'A field of the record in Working on.'} />
    {field && (<>
      <F label="From" children={<S v={value.from} o={v => onChange({ ...value, from: v })} opts={[emptyOption('— empty —'), ...options]} />} />
      <F label="To" children={<S v={value.to} o={v => onChange({ ...value, to: v })} opts={[emptyOption('— choose —'), ...options]} />} />
    </>)}
  </>);
}

export default function TimerConfig({ c, ch }) {
  const { tableOpts, fields } = useBrMeta(c.tableId);
  const opt = f => ({ value: f.id, label: f.title });
  const dateOpts = [emptyOption('— none —'), ...fields.filter(f => f.uidt === 'DateTime' || (f.uidt === 'Date' && f.date_include_time)).map(opt)];
  const durOpts = [emptyOption('— none —'), ...fields.filter(f => f.uidt === 'Duration' || f.uidt === 'Number' || f.uidt === 'Decimal').map(f => ({ value: f.id, label: f.title + (f.uidt === 'Duration' ? '' : ' (number)') }))];
  const noteOpts = [emptyOption('— none —'), ...fields.filter(f => TEXT.has(f.uidt)).map(opt)];
  const linkOpts = [emptyOption('— none —'), ...fields.filter(f => f.uidt === 'LinkToAnotherRecord').map(opt)];
  // T2628: what can hold the signed-in person -- a user field, or a link to the People table
  // the workspace declared (Workspace > Roles). The server writes it (backend/timer_person.py).
  const people = useCurrentPerson(!!c.tableId);
  const personOpts = fields.filter(f => f.uidt === 'MultipleCollaborators'
    || (f.uidt === 'LinkToAnotherRecord' && people?.tableId != null && Number(f.link_row_table_id) === Number(people.tableId))).map(opt);
  const personLost = !!c.personFieldId && !!people && fields.length > 0 && !personOpts.some(o => String(o.value) === String(c.personFieldId));
  const linkF = fields.find(f => String(f.id) === String(c.linkFieldId));
  return (
    <div className="space-y-3">
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, startFieldId: '', endFieldId: '', durationFieldId: '', noteFieldId: '', linkFieldId: '', personFieldId: '' })} opts={tableOpts} />}
        hint="One row per stretch of work; the row is created on Start." />
      {c.tableId && (<>
        <F label="Start time" children={<S v={c.startFieldId} o={v => ch({ startFieldId: v })} opts={dateOpts} />} hint="A date field that includes the time." />
        <F label="End time" children={<S v={c.endFieldId} o={v => ch({ endFieldId: v })} opts={dateOpts} />} />
        <F label="Duration" children={<S v={c.durationFieldId} o={v => ch({ durationFieldId: v })} opts={durOpts} />} help="timer.duration" />
        <SetupGroup label="Entry details">
          <F label="Person" help="timer.person" children={<Select density="form" className="w-full" value={personLost ? '' : (c.personFieldId ?? '')} onChange={v => ch({ personFieldId: v })}
            options={[emptyOption('— none —'), ...personOpts]} disabled={!personOpts.length && !c.personFieldId} />}
            hint={personLost ? 'The chosen field no longer links to the People table, so entries are saved without a person.'
              : personOpts.length ? 'Filled with the signed-in person when an entry is added.'
                : 'Needs a user field, or a link to the People table chosen in Workspace > Roles.'} />
          <F label="Note" children={<S v={c.noteFieldId} o={v => ch({ noteFieldId: v })} opts={noteOpts} />} hint="Typed before Start, saved on the row." />
          <F label="Working on" children={<S v={c.linkFieldId} o={v => ch({ linkFieldId: v, linkFilter: null, linkStart: null })} opts={linkOpts} />} hint="A link field: the user picks the task / project / client the stretch belongs to." />
          {/* T1376: the picker is a link picker, so it gets the link picker's
              filter -- the same control the chart and the pivot use (T1109),
              conditions compiled against the TARGET table. Without it the list
              is the whole table, which on a project or client table is a list
              nobody wants to search. Its own help entry, not the
              pivot's: nothing here is aggregated, so the warning about totals
              moving would be false. Changing the link field drops the tree --
              conditions compiled against table A cannot survive a field now
              pointing at table B (same rule as the chart's dimension pickers). */}
          <LinkedDimensionFilter linkTableId={linkTargetOf(linkF)} value={c.linkFilter}
            onChange={f => ch({ linkFilter: f })} label="Filter the choices" helpId="timer.linkFilter" />
          <LinkStart tableId={linkTargetOf(linkF)} value={c.linkStart} onChange={v => ch({ linkStart: v })} />
          <label className="flex items-start gap-2 text-xs text-fg-2 cursor-pointer">
            <input type="checkbox" checked={c.showToday !== false} onChange={e => ch({ showToday: e.target.checked })} className="mt-0.5" />
            <span><span className="font-medium text-fg">List today's entries under the clock</span><span className="block text-2xs text-fg-faint">Rows whose start time is today, narrowed by the Filters tab; the total sums them.</span></span>
          </label>
        </SetupGroup>
      </>)}
    </div>
  );
}
