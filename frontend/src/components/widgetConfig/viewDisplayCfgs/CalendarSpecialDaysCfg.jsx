// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/CalendarSpecialDaysCfg.jsx
// T2050: the "Special days" block of the calendar's display settings --
// marker days (holidays) read from ANOTHER table, painted as the day's
// background with a label, optionally refusing drops. Rules and the why:
// widgets/Calendar/specialDays.js.
//
// The whole block is ONE typeConfig key, `specialDays`, written as a unit.
// It is deliberately NOT in TABLE_SCOPED_KEYS (envelopeMachinery.js): it names
// its own table, so switching the calendar's data source must not wipe it.
// Its own schema fetch, for the same reason the date pickers above fetch theirs:
// the pickers list the SPECIAL-DAYS table's fields, not the calendar's.
import { useEffect, useState } from "react";
import { F, FS, SetupGroup, Seg, useTables } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import ColorSwatchGrid from "../../ColorSwatchGrid";
import StaleFieldNote from "../StaleFieldNote";
import { getBrFields } from "../../../api/baserow";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { SERIES_COLORS } from "../../../utils/categoricalColors";

const DATE_UIDTS = ['Date','DateTime','CreatedTime','LastModifiedTime','FormulaDate'];
const MODES = [{value:'show',label:'Show only'},{value:'block',label:'Block drops'}];

export default function CalendarSpecialDaysCfg({ c, ch }) {
  const sd = c.specialDays || null;
  const tables = useTables();
  const [fields, setFields] = useState([]);
  const tid = sd?.tableId ?? null;
  useEffect(() => {
    let alive = true;
    if (!tid) { setFields([]); return undefined; }
    getBrFields(tid).then((r) => { if (alive) setFields(r?.fields ?? []); }).catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tid]);

  // One writer: every control patches the block as a whole. Clearing the table
  // removes the key outright -- absent means "no special days", the same
  // absent-is-off convention the other calendar keys keep.
  const set = (patch) => ch({ specialDays: { ...(sd || {}), ...patch } });
  const titleOf = (id) => fields.find((f) => String(f.id) === String(id))?.title ?? undefined;
  const opt = (f) => ({ value: f.id, label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> });
  const dateOpts = fields.filter((f) => DATE_UIDTS.includes(f.uidt)).map(opt);
  const endOpts = [{ value: '', label: '(none)' }, ...dateOpts.filter((o) => String(o.value) !== String(sd?.dateFieldId))];
  const labelOpts = [{ value: '', label: '(none)' }, ...fields.map(opt)];
  const has = (opts, v) => opts.some((o) => o.value !== '' && String(o.value) === String(v));
  const loaded = fields.length > 0;
  const dateDead = loaded && sd?.dateFieldId != null && !has(dateOpts, sd.dateFieldId);
  const endDead = loaded && sd?.endFieldId != null && !has(endOpts, sd.endFieldId);
  const labelDead = loaded && sd?.labelFieldId != null && !has(labelOpts, sd.labelFieldId);

  return (
    <SetupGroup label="Special days" help="calendar.specialDays">
      <F label="Table">
        <FS value={String(tid ?? '')} options={tables}
          onChange={(v) => (v ? ch({ specialDays: { tableId: Number(v), mode: sd?.mode || 'show', color: sd?.color } })
                              : ch({ specialDays: undefined }))} />
        {!tid && <p className="text-xs text-fg-faint mt-1">Optional. Days from another table (holidays, closures) are shaded on this calendar. They are edited in their own table, never here.</p>}
      </F>
      {tid && (<>
        <F label="Date field">
          <SearchableSelect value={dateDead ? '' : (sd.dateFieldId ?? '')} options={dateOpts}
            onChange={(v) => set({ dateFieldId: v || undefined, dateFieldLabel: v ? titleOf(v) : undefined })} />
          {dateDead && <StaleFieldNote label={sd.dateFieldLabel} reason="is no longer a date field" onClear={() => set({ dateFieldId: undefined, dateFieldLabel: undefined })} />}
          {!sd.dateFieldId && !dateDead && <p className="text-xs text-accent mt-1">Required — the day that gets marked.</p>}
        </F>
        <F label="End date field">
          <SearchableSelect value={endDead ? '' : (sd.endFieldId ?? '')} options={endOpts}
            onChange={(v) => set({ endFieldId: v || undefined, endFieldLabel: v ? titleOf(v) : undefined })} />
          {endDead && <StaleFieldNote label={sd.endFieldLabel} reason="is no longer a date field" onClear={() => set({ endFieldId: undefined, endFieldLabel: undefined })} />}
        </F>
        <F label="Label field">
          <SearchableSelect value={labelDead ? '' : (sd.labelFieldId ?? '')} options={labelOpts}
            onChange={(v) => set({ labelFieldId: v || undefined, labelFieldLabel: v ? titleOf(v) : undefined })} />
          {labelDead && <StaleFieldNote label={sd.labelFieldLabel} onClear={() => set({ labelFieldId: undefined, labelFieldLabel: undefined })} />}
        </F>
        <F label="Colour">
          <ColorSwatchGrid value={sd.color || SERIES_COLORS[4]} onChange={(hex) => set({ color: hex })} />
        </F>
        <F label="On these days" hint={sd.mode === 'block'
          ? 'Dropping an event on a special day is refused and the day offers no add. Only this calendar refuses — rows written by automations or the API are not checked.'
          : 'Marked only — events can still be dropped and added on these days.'}>
          <Seg value={sd.mode === 'block' ? 'block' : 'show'} options={MODES} onChange={(v) => set({ mode: v })} />
        </F>
      </>)}
    </SetupGroup>
  );
}
