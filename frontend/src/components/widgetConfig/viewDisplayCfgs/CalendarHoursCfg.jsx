// SPDX-License-Identifier: AGPL-3.0-or-later
// CalendarHoursCfg.jsx -- T2608: the setup of the calendar's hour grid.
//
// ONE SWITCH AND ITS DETAILS. "Day boxes" is what every calendar had before and stays the
// default: `dayLayout` is simply absent, so no saved page changes by itself. "Hours" turns
// day, 3 days, week and custom days into days-as-columns with hours at the side; the other
// settings below only show then. Every value has a default in timeGrid.js::gridSettings,
// the one place the grid reads them, so a half-filled setup still draws.
import { F } from "../PanelPrimitives";
import SearchableSelect from "../../SearchableSelect";
import { FieldTypeIcon } from "../../../utils/fieldTypeIcon";
import { STEP_CHOICES, DEFAULT_STEP, DEFAULT_LENGTH_MIN } from "../../../widgets/Calendar/timeGrid";

const LAYOUTS = [{ v: 'boxes', l: 'Day boxes' }, { v: 'hours', l: 'Hours' }];
const HOUR_SIZES = [{ v: 'S', l: 'S' }, { v: 'M', l: 'M' }, { v: 'L', l: 'L' }];
const UNITS = [{ value: 'minutes', label: 'Minutes' }, { value: 'hours', label: 'Hours' }];
const isLength = (f) => f.uidt === 'Number' || f.uidt === 'Decimal' || f.uidt === 'Duration';
const pill = (on) => 'flex-1 py-1.5 text-xs font-medium rounded-lg border transition-colors '
  + (on ? 'bg-accent-tint/10 text-accent border-accent' : 'bg-surface text-fg-faint border-line hover:border-accent/60');
const numCls = "w-16 px-1.5 py-1 text-xs border border-line rounded-lg bg-surface text-fg-2";
const hour = (v, lo, hi, fallback) => { const n = parseInt(v, 10); return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : fallback; };

export default function CalendarHoursCfg({ c, ch, fields }) {
  const on = c.dayLayout === 'hours';
  const first = hour(c.dayStart, 0, 23, 8), last = hour(c.dayEnd, 1, 24, 18);
  const lengthFields = (fields || []).filter(isLength);
  const lengthOpts = [{ value: '', label: '(none)' }, ...lengthFields.map((f) => ({ value: f.id, label: f.title, icon: <FieldTypeIcon uidt={f.uidt} baseUidt={f.base_uidt} size={12} /> }))];
  const lengthF = lengthFields.find((f) => String(f.id) === String(c.lengthFieldId)) || null;
  const hasEnd = c.endFieldId != null && c.endFieldId !== '';
  return (
    <F label="Day, 3 days and week">
      <div className="flex gap-1.5" data-cal-day-layout>
        {LAYOUTS.map((s) => (
          <button key={s.v} type="button" onClick={() => ch({ dayLayout: s.v === 'hours' ? 'hours' : undefined })} className={pill((on ? 'hours' : 'boxes') === s.v)}>{s.l}</button>
        ))}
      </div>
      <p className="text-xs text-fg-faint mt-1">
        {on ? 'Days as columns with the hours at the side. Entries can be dragged to another day or hour, made longer at the lower edge, and added by dragging over an empty place. 2 weeks and month keep their day boxes.'
          : 'One box per day, as before. Choose Hours for a day plan with times.'}
      </p>
      {on && (
        <div className="space-y-2 mt-2">
          <div className="flex items-center gap-2">
            <span className="text-xs text-fg-2 w-24">Hours shown</span>
            <input type="number" min={0} max={23} value={first} aria-label="First hour" className={numCls}
              onChange={(e) => { const n = hour(e.target.value, 0, 23, 8); ch({ dayStart: n, ...(last <= n ? { dayEnd: n + 1 } : {}) }); }} />
            <span className="text-xs text-fg-faint">to</span>
            <input type="number" min={1} max={24} value={last} aria-label="Last hour" className={numCls}
              onChange={(e) => ch({ dayEnd: hour(e.target.value, first + 1, 24, 18) })} />
          </div>
          <p className="text-xs text-fg-faint">An entry outside these hours widens the day by itself; the viewer can open all 24 hours.</p>
          <div className="flex items-center gap-2">
            <span className="text-xs text-fg-2 w-24">Drag step</span>
            <div className="flex gap-1.5 flex-1">
              {STEP_CHOICES.map((n) => (
                <button key={n} type="button" onClick={() => ch({ snapMinutes: n === DEFAULT_STEP ? undefined : n })} className={pill((c.snapMinutes ?? DEFAULT_STEP) === n)}>{n}</button>
              ))}
            </div>
            <span className="text-xs text-fg-faint">min</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs text-fg-2 w-24">Hour height</span>
            <div className="flex gap-1.5 flex-1">
              {HOUR_SIZES.map((s) => (
                <button key={s.v} type="button" onClick={() => ch({ hourSize: s.v === 'M' ? undefined : s.v })} className={pill((c.hourSize ?? 'M') === s.v)}>{s.l}</button>
              ))}
            </div>
          </div>
          {/* T1123: a control the setup cannot use right now stays visible and says why */}
          <div className={hasEnd ? 'opacity-50' : ''}>
            <span className="text-xs text-fg-2">Length field</span>
            <div className="mt-1 flex items-center gap-2">
              <div className="flex-1 min-w-0">
                <SearchableSelect disabled={hasEnd} value={hasEnd ? '' : (lengthF ? c.lengthFieldId : '')} options={lengthOpts}
                  onChange={(v) => ch({ lengthFieldId: v || undefined })} />
              </div>
              {lengthF && lengthF.uidt !== 'Duration' && !hasEnd && (
                <div className="w-28"><SearchableSelect value={c.lengthUnit ?? 'minutes'} options={UNITS} onChange={(v) => ch({ lengthUnit: v === 'minutes' ? undefined : v })} /></div>
              )}
            </div>
            <p className="text-xs text-fg-faint mt-1">
              {hasEnd ? 'Not used: the end date field above says when an entry ends.'
                : 'For a table that keeps a start and a length instead of an end. Resizing an entry writes this field.'}
            </p>
          </div>
          {!hasEnd && !lengthF && (
            <div className="flex items-center gap-2">
              <span className="text-xs text-fg-2 w-24">Shown length</span>
              <input type="number" min={5} max={1440} step={5} value={c.defaultMinutes ?? DEFAULT_LENGTH_MIN} aria-label="Shown length in minutes" className={numCls}
                onChange={(e) => { const n = parseInt(e.target.value, 10); ch({ defaultMinutes: Number.isFinite(n) && n !== DEFAULT_LENGTH_MIN ? Math.min(1440, Math.max(5, n)) : undefined }); }} />
              <span className="text-xs text-fg-faint">min — with no end and no length, entries are drawn this long and cannot be resized</span>
            </div>
          )}
        </div>
      )}
    </F>
  );
}
