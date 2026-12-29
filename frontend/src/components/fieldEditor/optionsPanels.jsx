// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/optionsPanels.jsx — T81-S0: per-type NATIVE option
// editors of the field editor (number / rating / boolean / long text / duration
// / date / select options / link_row / sort-alpha / max-files / collaborators).
// Each panel self-gates on the current `type` (returns null when it does not
// apply) so the orchestrator mounts them unconditionally; the markup is
// verbatim from the FieldEditorModal.jsx monolith — zero behavior change.
import { useState, useRef, useEffect } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';
import { apiPost } from '../../api/client';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN
import SearchableSelect from '../SearchableSelect';
import SmartPortal from '../SmartPortal';
import Spinner from '../Spinner';
import CheckboxStylePicker from '../table/CheckboxStylePicker';
import { RATING_ICONS, RATING_DEFAULT_STYLE, CB_DEFAULT_STYLE } from '../table/checkboxStyles';
import { BR_HEX_TG } from '../table/columnHelpers';
import { DATE_ALLOWANCE_OPTIONS } from '../../utils/dateAllowance';   // T2266
import { ACCENT } from '../../constants';
import { Plus, Trash2, GripVertical, AlertTriangle, CheckCircle2, ArrowDownAZ, ArrowDownZA } from 'lucide-react';
import { collatorCompare } from '../../utils/sortingFns';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { HelpTip } from '../../help/HelpText';   // T1112: shared help registry
import { SortableContext, useSortable, verticalListSortingStrategy, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { Check } from './bits';
import { HELP } from '../../help/registry';   // T1500: warnings live in one place
import {
  lblCls, inputCls, selectCls, OPTION_COLORS, NUMBER_SEPARATORS,
  DURATION_FORMATS, DATE_FORMATS, IANA_TZ_OPTIONS, DATE_TYPES,
  SORT_ALPHA_TYPES, _optKey,
} from './catalog';

// Color swatch with a SmartPortal palette (the modal panel is transformed, so
// a fixed-position popover must escape it via a body portal). Escape + outside
// click both close (SmartPortal handles outside click, useEscapeKey the key).
function ColorDot({ color, onChange }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  return (
    <>
      <button ref={btnRef} type="button" title="Option colour" onClick={() => setOpen(o => !o)}
        style={{ width: 18, height: 18, borderRadius: '50%', background: BR_HEX_TG[color] || '#dae4fd',
                 border: '1px solid var(--line)', cursor: 'pointer', padding: 0, flexShrink: 0 }} />
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)} zIndex={9500}>
          <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                        boxShadow: 'var(--shadow-menu)', padding: 8,
                        display: 'grid', gridTemplateColumns: 'repeat(10, 18px)', gap: 5 }}>
            {OPTION_COLORS.map(c => (
              <button key={c} type="button" title={c} onClick={() => { onChange(c); setOpen(false); }}
                style={{ width: 18, height: 18, borderRadius: '50%', background: BR_HEX_TG[c] || '#eee', // edablo-lint-allow-literal (Baserow chip colour fallback)
                         cursor: 'pointer', padding: 0,
                         border: c === color ? '2px solid ' + ACCENT : '1px solid var(--line)' }} />
            ))}
          </div>
        </SmartPortal>
      )}
    </>
  );
}

// T1253: `placeholder` is optional and defaults to the select editor's wording.
// The formula variant says "Formula output, e.g. TAK" -- that sentence is the
// only thing telling the user the text must MATCH the formula's result, so it
// had to survive the row being shared rather than copied.
function OptionRow({ opt, onChange, onRemove, placeholder = 'Option name' }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: opt._key });
  return (
    <div ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.6 : 1,
               display: 'flex', alignItems: 'center', gap: 6 }}>
      <span {...attributes} {...listeners} style={{ cursor: 'grab', color: 'var(--fg-faint)', lineHeight: 0, flexShrink: 0, touchAction: 'none' }}>
        <GripVertical size={14} />
      </span>
      <ColorDot color={opt.color} onChange={c => onChange({ ...opt, color: c })} />
      <input value={opt.value} onChange={e => onChange({ ...opt, value: e.target.value })} placeholder={placeholder}
        className="flex-1 text-xs border border-line rounded-lg px-2 py-1.5 bg-surface text-fg outline-none focus:border-accent" />
      <button type="button" onClick={onRemove} title="Remove option"
        className="hover:text-red-500"
        style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)', padding: 2, lineHeight: 0, flexShrink: 0 }}>
        <Trash2 size={14} />
      </button>
    </div>
  );
}

export function NumberOptions({ typeLocked, type, numDecimals, setNumDecimals, numNegative, setNumNegative,
  numSeparator, setNumSeparator, numPrefix, setNumPrefix, numSuffix, setNumSuffix }) {
  if (typeLocked || type !== 'number') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', gap: 12, alignItems: 'flex-end' }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, flex: 1 }}>
          <span className={lblCls}>Decimal places</span>
          <select value={numDecimals} onChange={e => setNumDecimals(parseInt(e.target.value, 10))} className={selectCls}>
            {[0,1,2,3,4,5,6,7,8,9,10].map(n => <option key={n} value={n}>{n}</option>)}
          </select>
        </div>
        <div style={{ paddingBottom: 9 }}>
          <Check checked={numNegative} onChange={setNumNegative} label="Allow negative" />
        </div>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Number format</span>
        <select value={numSeparator} onChange={e => setNumSeparator(e.target.value)} className={selectCls}>
          {NUMBER_SEPARATORS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>
      <div style={{ display: 'flex', gap: 10 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, flex: 1 }}>
          <span className={lblCls}>Prefix</span>
          <input value={numPrefix} onChange={e => setNumPrefix(e.target.value)} placeholder="e.g. $" className={inputCls} />
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, flex: 1 }}>
          <span className={lblCls}>Suffix</span>
          <input value={numSuffix} onChange={e => setNumSuffix(e.target.value)} placeholder="e.g. %" className={inputCls} />
        </div>
      </div>
    </div>
  );
}

// Numeric-result formula-engine fields (formula / lookup / rollup / count whose
// computed result type is `number`) carry the SAME Baserow number formatting as a
// Number field, MINUS "allow negative" (a computed value has no input to constrain,
// and Baserow's own field editor omits it here). The result type is computed
// server-side, so the panel is driven by `formulaNumeric` (derived from the SAVED
// field's formula_type / array_formula_type). A freshly typed formula reveals the
// controls only after the first save, exactly like Baserow. Not typeLocked-gated:
// numeric lookup/rollup/count are locked-type yet still want display formatting.
export function FormulaNumberOptions({ type, formulaNumeric, numDecimals, setNumDecimals,
  numSeparator, setNumSeparator, numPrefix, setNumPrefix, numSuffix, setNumSuffix }) {
  if (!formulaNumeric || !['formula', 'lookup', 'rollup', 'count'].includes(type)) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Decimal places</span>
        <select value={numDecimals} onChange={e => setNumDecimals(parseInt(e.target.value, 10))} className={selectCls}>
          {[0,1,2,3,4,5,6,7,8,9,10].map(n => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Number format</span>
        <select value={numSeparator} onChange={e => setNumSeparator(e.target.value)} className={selectCls}>
          {NUMBER_SEPARATORS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>
      <div style={{ display: 'flex', gap: 10 }}>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, flex: 1 }}>
          <span className={lblCls}>Prefix</span>
          <input value={numPrefix} onChange={e => setNumPrefix(e.target.value)} placeholder="e.g. $" className={inputCls} />
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5, flex: 1 }}>
          <span className={lblCls}>Suffix</span>
          <input value={numSuffix} onChange={e => setNumSuffix(e.target.value)} placeholder="e.g. EUR" className={inputCls} />
        </div>
      </div>
    </div>
  );
}

// T981: TEXT-result formula fields get an Airtable-style "display as select"
// overlay — a value -> colour map plus a default option for output matching none
// of them. Unlike FormulaNumberOptions / FormulaDateOptions above this is NOT a
// Baserow field attribute (Baserow exposes formatting only for number/date
// results, and a text result carries none): it persists panel-side in field_meta
// as `selectStyle` and is applied by every renderer via
// utils/selectStyle.resolveSelectChip. Gated by `formulaText` (derived from the
// SAVED field's formula_type, so a freshly typed formula reveals the section
// after the first save — same rule as the two panels above) and restricted to
// type 'formula'; lookup / rollup / plain text are deliberately out of scope.
export function FormulaSelectOptions({ type, formulaText, selOptions, setSelOptions, selFallback, setSelFallback }) {
  // Hooks BEFORE the gate (React #310 -- never conditional hooks), same shape as
  // SelectOptionsEditor below, which carries the same warning.
  const sensors = useDndSensors();
  const onOptDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    setSelOptions(prev => {
      const from = prev.findIndex(o => o._key === active.id);
      const to   = prev.findIndex(o => o._key === over.id);
      if (from === -1 || to === -1) return prev;
      return arrayMove(prev, from, to);
    });
  };
  if (!formulaText || type !== 'formula') return null;
  const _names = selOptions.map(o => o.value.trim()).filter(Boolean);
  // The fallback names an OPTION, so a rename/removal can leave it dangling —
  // the server drops it then. Surface that here instead of silently saving a
  // fallback that will not survive the round-trip.
  const _fbStale = !!selFallback && !_names.includes(selFallback);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <span className={lblCls}>Display as select</span>
      <span className="text-2xs text-fg-faint">
        Renders the formula&apos;s text result as a coloured chip — grid, record detail, cards, PDF.
        The field stays text for filters, sorting and grouping.
      </span>
      {/* T1253: the rows are the SHARED OptionRow now -- grip, colour dot, name,
          trash -- inside the same DndContext/SortableContext the normal select
          editor uses. They used to be a near-copy of that row written inline,
          minus the grip, which is the only reason this list could not be
          arranged while the one 350 lines below could. Order round-trips:
          buildSelectStyleObj appends in iteration order and the server
          normalizer (_norm_field_meta_entry) iterates without sorting.
          What order does NOT do: pick the chip (that is a text match on the
          formula's output) or affect sort/filter/group -- the field stays TEXT,
          which is the premise of T981. */}
      {selOptions.length > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onOptDragEnd}>
          <SortableContext items={selOptions.map(o => o._key)} strategy={verticalListSortingStrategy}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              {selOptions.map(o => (
                <OptionRow key={o._key} opt={o} placeholder="Formula output, e.g. TAK"
                  onChange={next => setSelOptions(prev => prev.map(p => p._key === o._key ? next : p))}
                  onRemove={() => setSelOptions(prev => prev.filter(p => p._key !== o._key))} />
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}
      <button type="button" onClick={() => setSelOptions(prev => [...prev, { _key: _optKey(), value: '', color: OPTION_COLORS[(prev.length * 2) % OPTION_COLORS.length] }])}
        className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 5, background: 'none', border: 'none', cursor: 'pointer', color: ACCENT, fontWeight: 600, padding: '2px 0', width: 'fit-content' }}>
        <Plus size={14} /> Add option
      </button>
      {selOptions.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>If the output matches no option</span>
          <Select density="form" className="w-full text-fg disabled:opacity-60"
            value={_fbStale ? '' : selFallback} onChange={setSelFallback}
            options={[{ value: '', label: '— show the raw text —' },
              ..._names.map(v => ({ value: v, label: v }))]} />
          <span className="text-2xs text-fg-faint">
            An empty formula result counts as no match, so this is what an empty cell shows.
          </span>
        </div>
      )}
    </div>
  );
}

export function RatingOptions({ typeLocked, type, ratingMax, setRatingMax, ratStyle, onStylePreview }) {
  if (typeLocked || type !== 'rating') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Maximum rating</span>
        <select value={ratingMax} onChange={e => setRatingMax(parseInt(e.target.value, 10))} className={selectCls}>
          {[1,2,3,4,5,6,7,8,9,10].map(n => <option key={n} value={n}>{n}</option>)}
        </select>
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
        <span className={lblCls}>Icon style</span>
        <span className="text-2xs text-fg-faint">Applies everywhere this field is shown — grid, record detail, cards, Raw Data.</span>
        <CheckboxStylePicker value={ratStyle} onChange={v => onStylePreview('rating', v)} icons={RATING_ICONS} defaultStyle={RATING_DEFAULT_STYLE} title="Rating icon" />
      </div>
    </div>
  );
}

export function BooleanOptions({ typeLocked, type, cbStyle, onStylePreview }) {
  if (typeLocked || type !== 'boolean') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span className={lblCls}>Checkbox style</span>
      <span className="text-2xs text-fg-faint">Applies everywhere this field is shown — grid, record detail, cards, Raw Data.</span>
      <CheckboxStylePicker value={cbStyle} onChange={v => onStylePreview('checkbox', v)} defaultStyle={CB_DEFAULT_STYLE} title="Checkbox icon" />
    </div>
  );
}

export function LongTextOptions({ typeLocked, type, richText, setRichText, renderMode, setRenderMode }) {
  if (typeLocked || type !== 'long_text') return null;
  return (
    <div className="space-y-2">
      <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
        <Check checked={richText} onChange={setRichText} label="Enable rich text formatting" />
        <HelpTip id="field.richText" />
      </div>
      <label className="block">
        <span className="block mb-1 text-xs text-fg-faint">Display formatting as<HelpTip id="field.renderMode" /></span>
        <select value={renderMode || 'auto'} onChange={e => setRenderMode(e.target.value)} className={selectCls}>
          <option value="markdown">Markdown</option>
          <option value="html">HTML</option>
          <option value="auto">Auto-detect</option>
        </select>
      </label>
    </div>
  );
}

export function DurationOptions({ typeLocked, type, durationFormat, setDurationFormat }) {
  if (typeLocked || type !== 'duration') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
      <span className={lblCls}>Duration format</span>
      <select value={durationFormat} onChange={e => setDurationFormat(e.target.value)} className={selectCls}>
        {DURATION_FORMATS.map(f => <option key={f} value={f}>{f}</option>)}
      </select>
    </div>
  );
}

export function DateOptions({ typeLocked, type, dateFormat, setDateFormat, dateIncludeTime, setDateIncludeTime,
  dateTimeFormat, setDateTimeFormat, dateForceTimezone, setDateForceTimezone, dateShowTzinfo, setDateShowTzinfo,
  dateAllowance, setDateAllowance }) {
  if (typeLocked || !DATE_TYPES.has(type)) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Date format</span>
        <select value={dateFormat} onChange={e => setDateFormat(e.target.value)} className={selectCls}>
          {DATE_FORMATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
        <Check checked={dateIncludeTime} onChange={setDateIncludeTime} label="Include time" />
        {dateIncludeTime && (
          <select value={dateTimeFormat} onChange={e => setDateTimeFormat(e.target.value)} className={selectCls} style={{ width: 110 }}>
            <option value="24">24 hour</option>
            <option value="12">12 hour</option>
          </select>
        )}
      </div>
      {dateIncludeTime && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <span className={lblCls}>Timezone <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional — overrides server default)</span></span>
            <SearchableSelect
              value={dateForceTimezone}
              onChange={setDateForceTimezone}
              options={IANA_TZ_OPTIONS}
              placeholder="— server default —"
            />
            {dateForceTimezone && (
              <button type="button" onClick={() => setDateForceTimezone('')}
                className="text-2xs" style={{ color: ACCENT, background: 'none', border: 'none', padding: 0, cursor: 'pointer', alignSelf: 'flex-start' }}>
                Clear (use server default)
              </button>
            )}
          </div>
          <Check checked={dateShowTzinfo} onChange={setDateShowTzinfo} label="Show timezone label in cell" />
        </div>
      )}
      {/* T2266: panel date picker rule (field_meta.dateAllowance). Only an editable
          `date` field has a picker; created_on / last_modified have none. */}
      {type === 'date' && setDateAllowance && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Date allowance <span style={{ fontWeight: 400, textTransform: 'none' }}>(date picker in the panel; API writes are not checked)</span></span>
          <select value={dateAllowance || ''} onChange={e => setDateAllowance(e.target.value)} className={selectCls} data-testid="date-allowance-select">
            {DATE_ALLOWANCE_OPTIONS.map(([v, l]) => <option key={v || 'any'} value={v}>{l}</option>)}
          </select>
        </div>
      )}
    </div>
  );
}

// T147: Date-result formula-engine fields (formula / lookup / rollup whose
// computed result type is `date`) carry the SAME Baserow date formatting as
// a Date field (format / include time / 12h-24h / timezone / show tzinfo).
// Mirrors FormulaNumberOptions above: gated by `formulaDate` (derived from
// the SAVED field's formula_type / array_formula_type), NOT typeLocked -- a
// date-result lookup/rollup is locked-type yet still wants formatting.
// `count` is excluded -- its result is always a number, never a date.
export function FormulaDateOptions({ type, formulaDate, dateFormat, setDateFormat, dateIncludeTime, setDateIncludeTime,
  dateTimeFormat, setDateTimeFormat, dateForceTimezone, setDateForceTimezone, dateShowTzinfo, setDateShowTzinfo }) {
  if (!formulaDate || !['formula', 'lookup', 'rollup'].includes(type)) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Date format</span>
        <select value={dateFormat} onChange={e => setDateFormat(e.target.value)} className={selectCls}>
          {DATE_FORMATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
        </select>
      </div>
      <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
        <Check checked={dateIncludeTime} onChange={setDateIncludeTime} label="Include time" />
        {dateIncludeTime && (
          <select value={dateTimeFormat} onChange={e => setDateTimeFormat(e.target.value)} className={selectCls} style={{ width: 110 }}>
            <option value="24">24 hour</option>
            <option value="12">12 hour</option>
          </select>
        )}
      </div>
      {dateIncludeTime && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
            <span className={lblCls}>Timezone <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional — overrides server default)</span></span>
            <SearchableSelect
              value={dateForceTimezone}
              onChange={setDateForceTimezone}
              options={IANA_TZ_OPTIONS}
              placeholder="— server default —"
            />
            {dateForceTimezone && (
              <button type="button" onClick={() => setDateForceTimezone('')}
                className="text-2xs" style={{ color: ACCENT, background: 'none', border: 'none', padding: 0, cursor: 'pointer', alignSelf: 'flex-start' }}>
                Clear (use server default)
              </button>
            )}
          </div>
          <Check checked={dateShowTzinfo} onChange={setDateShowTzinfo} label="Show timezone label in cell" />
        </div>
      )}
    </div>
  );
}

// T89 S3: relational (link_row / lookup) -> select/text conversion notice. This
// is NOT the generic amber "may remove values" hint: cell VALUES survive (the
// server migrates them), but the RELATION itself is destroyed and cannot be
// rebuilt from a select — a red, explicit warning. Appends the server-side
// gates once the relational-values preview lands: non-convertible reason,
// multi-value cells vs single_select, >cap distinct values for selects (all
// also block Save in the orchestrator). S7: text/long_text targets ride the
// same path — names land verbatim, multi-value cells joined with ", ", and the
// distinct cap does not apply.
export function RelationalConvertNotice({ active, kind, relConv, targetType }) {
  if (!active) return null;
  const toSelect = targetType === 'single_select' || targetType === 'multiple_select';
  const line = (txt) => (
    <span className="text-xs" style={{ fontWeight: 600, color: '#dc2626' }}>{txt}</span>
  );
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, background: 'var(--canvas)',
                  border: '1px solid #fecaca', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
        <AlertTriangle size={14} style={{ color: '#dc2626', flexShrink: 0, marginTop: 1 }} />
        <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
          {kind === 'link_row'
            ? (toSelect
              ? 'This permanently removes the link between the records. The names you see stay as select options, but the relation itself cannot be rebuilt from a select.'
              : 'This permanently removes the link between the records. The names you see stay as plain text (multiple links join with a comma), but the relation itself is gone.')
            : (toSelect
              ? 'This field will stop following the linked records — it becomes a fixed select holding today\'s values.'
              : 'This field will stop following the linked records — it becomes plain text holding today\'s values (multiple values join with a comma).')}
          {' '}A safety snapshot is created automatically before converting, and Undo (Ctrl+Z) right after saving restores the field.
        </span>
      </div>
      {relConv && relConv.kind === null && line(relConv.reason || 'This field cannot be converted.')}
      {relConv && relConv.kind !== null && relConv.truncated && toSelect
        && line(`This field has more than ${relConv.cap} distinct values — too many for a select. Conversion is blocked.`)}
      {relConv && relConv.kind !== null && targetType === 'single_select' && relConv.multiCells > 0
        && line(`${relConv.multiCells} record${relConv.multiCells === 1 ? ' holds' : 's hold'} more than one value — a single select cannot keep them. Choose Multiple select instead.`)}
      {relConv && relConv.kind !== null && (relConv.blockers || []).length > 0
        && line(`Conversion is blocked: ${relConv.blockers.length} field${relConv.blockers.length === 1 ? '' : 's'} in other tables read${relConv.blockers.length === 1 ? 's' : ''} this relation — ${relConv.blockers.slice(0, 4).map(b => `"${b.name}" in "${b.table}"`).join(', ')}${relConv.blockers.length > 4 ? ', …' : ''}. Baserow cannot rebuild them during the conversion; delete or repoint them first.`)}
    </div>
  );
}

// T89 S6: select -> link_row (re-link by name) notice. Constructive twin of the
// notice above: matching values BECOME links, unmatched are dropped (never
// invented as new target rows) -- amber frame, red lines only for hard blocks.
// The match preview arrives from select-to-link-preview once a target table is
// picked; the Save gate in the orchestrator mirrors the red lines.
export function SelectToLinkNotice({ active, preview, targetName, hasTarget }) {
  if (!active) return null;
  const red = (txt) => (
    <span className="text-xs" style={{ fontWeight: 600, color: '#dc2626' }}>{txt}</span>
  );
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, background: 'var(--canvas)',
                  border: '1px solid #fde68a', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
      <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
        <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />
        <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
          Rows will be re-linked by name: every value that exactly matches a record{targetName ? ` in "${targetName}"` : ' in the linked table'} becomes a link; values without a match are dropped (no new records are created). A safety snapshot is created automatically first, and Undo (Ctrl+Z) right after saving restores the previous field with its values.
        </span>
      </div>
      {hasTarget && preview && (
        <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
          {preview.matchedRows} of {preview.rows} record{preview.rows === 1 ? '' : 's'} match by name{preview.unmatchedCount > 0 ? ` · ${preview.unmatchedCount} value${preview.unmatchedCount === 1 ? '' : 's'} without a match${preview.unmatchedValues?.length ? ` (${preview.unmatchedValues.slice(0, 5).join(', ')}${preview.unmatchedCount > 5 ? ', …' : ''})` : ''}` : ''}{preview.ambiguous > 0 ? ` · ${preview.ambiguous} duplicate name${preview.ambiguous === 1 ? '' : 's'} in the target (first match wins)` : ''}.
        </span>
      )}
      {hasTarget && preview && preview.rows > 0 && preview.matchedRows === 0
        && red('No values match any record in the target table — converting now would leave every cell empty.')}
      {hasTarget && preview && (preview.blockers || []).length > 0
        && red(`Conversion is blocked: ${preview.blockers.length} field${preview.blockers.length === 1 ? '' : 's'} in other tables read${preview.blockers.length === 1 ? 's' : ''} this field — ${preview.blockers.slice(0, 4).map(b => `"${b.name}" in "${b.table}"`).join(', ')}${preview.blockers.length > 4 ? ', …' : ''}. Delete or repoint them first.`)}
    </div>
  );
}

// T89 S8: universal pre-conversion checker. Replaces the static "may remove
// values" box for passthrough type changes: asks convert-check for the REAL
// numbers (how many values parse, samples of what would be cleared, boolean
// transform counts, rating clamps) so pressing Save is an informed approval.
// Custom paths (relational / by-name re-link / preserving select) keep their
// own exact notices -- the orchestrator only mounts this for the passthrough
// case, and the endpoint still answers with a pointer note if it is asked
// about a custom pair. Every conversion stays undoable: Baserow backs the
// column up on update_field, so Ctrl+Z right after saving restores the data.
export function ConversionCheckNotice({ active, tableId, fieldId, targetType }) {
  const [check, setCheck] = useState(null);
  useEffect(() => {
    if (!active || fieldId == null || !targetType) { setCheck(null); return; }
    let alive = true;
    setCheck(null);
    apiPost(`/api/raw/tables/${tableId}/fields/${fieldId}/convert-check`, { target_type: targetType })
      .then(d => { if (alive) setCheck(d || null); })
      .catch(() => { if (alive) setCheck(null); });
    return () => { alive = false; };
  }, [active, tableId, fieldId, targetType]);
  if (!active) return null;

  const undoLine = ' Undo (Ctrl+Z) right after saving restores the field with its data.';
  const box = (border, icon, children) => (
    <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', background: 'var(--canvas)',
                  border: `1px solid ${border}`, borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
      {icon}
      <span className="text-xs" style={{ color: 'var(--fg-2)' }}>{children}</span>
    </div>
  );
  const amberIcon = <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />;
  const greenIcon = <CheckCircle2 size={14} style={{ color: '#16a34a', flexShrink: 0, marginTop: 1 }} />;
  const est = check?.estimated ? ' (estimate)' : '';

  if (check && check.preserves === 'all' && check.path !== 'unsupported') {
    return box('#bbf7d0', greenIcon, <>
      {check.rows > 0
        ? `All ${check.rows} value${check.rows === 1 ? '' : 's'} convert cleanly${est}. ${check.note || ''}`
        : (check.note || 'The field has no values — nothing to lose.')}
      {undoLine}
    </>);
  }
  if (check && check.preserves === 'transform') {
    return box('#fde68a', amberIcon, <>
      {`${check.checked} of ${check.rows} value${check.rows === 1 ? '' : 's'} become checked, the rest unchecked${est} — nothing is deleted.`}
      {undoLine}
    </>);
  }
  if (check && check.preserves === 'partial') {
    return box('#fde68a', amberIcon, <>
      <span style={{ fontWeight: 600, color: '#dc2626' }}>
        {check.keep} of {check.rows} value{check.rows === 1 ? '' : 's'} convert; {check.drop} will be cleared{est}
        {check.dropSamples?.length ? ` (e.g. ${check.dropSamples.slice(0, 5).join(', ')}${check.drop > 5 ? ', …' : ''})` : ''}.
      </span>
      {check.clamped > 0 ? ` ${check.clamped} above the maximum will be clamped.` : ''}
      {undoLine}
    </>);
  }
  if (check && check.path === 'unsupported') {
    return box('#fecaca', <AlertTriangle size={14} style={{ color: '#dc2626', flexShrink: 0, marginTop: 1 }} />,
      <>{check.note}</>);
  }
  // Loading / failed / unknown pair -> the generic warning (fail-open).
  return box('#fde68a', amberIcon, <>
    {/* T1500: the fallback wording comes from the registry, which had carried it
        since T1112 S2 with nothing on screen reading it. Two wordings for one
        irreversible operation is how they drift; the registry entry is the one
        the KB article is written against. */}
    {check?.note || HELP['field.typeChange'].short}
    {undoLine}
  </>);
}

const optSortBtnStyle = {
  background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)',
  padding: 2, lineHeight: 0, flexShrink: 0,
};

// Select options list (single/multiple select): dnd reorder + colour + rename +
// the value-preserving conversion prefill note. The dnd sensors/handler moved in
// with the markup — they only touch `options`, so this stays self-contained.
export function SelectOptionsEditor({ isSelect, isEdit, options, setOptions, optPrefillNote }) {
  // Hooks BEFORE the gate (React #310 — never conditional hooks).
  const sensors = useDndSensors();
  const onOptDragEnd = ({ active, over }) => {
    if (!over || active.id === over.id) return;
    setOptions(prev => {
      const from = prev.findIndex(o => o._key === active.id);
      const to   = prev.findIndex(o => o._key === over.id);
      if (from === -1 || to === -1) return prev;
      return arrayMove(prev, from, to);
    });
  };
  // T260: one-shot A->Z / Z->A reorder for long option lists (dragging 20+
  // rows by hand is unusable). Same shared collator the grid sorts with, so
  // ordering is locale-aware (Polish diacritics land in the right place) and
  // natural ("Etap 2" before "Etap 10", "2025-9" before "2025-10"). This only
  // rewrites the draft array — nothing persists until Save changes, and there
  // is no stored "keep sorted" flag, so options added later (API or by hand)
  // land at the end until the user clicks again.
  const sortOptions = (dir) => {
    setOptions(prev => {
      const sorted = [...prev].sort((a, b) => collatorCompare(a.value, b.value));
      return dir === 'desc' ? sorted.reverse() : sorted;
    });
  };
  if (!isSelect) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <span className={lblCls}>Options</span>
        {options.length > 1 && (
          <div style={{ display: 'flex', gap: 2 }}>
            <button type="button" onClick={() => sortOptions('asc')} title="Sort options A → Z"
              className="hover:text-accent" style={optSortBtnStyle}>
              <ArrowDownAZ size={14} />
            </button>
            <button type="button" onClick={() => sortOptions('desc')} title="Sort options Z → A"
              className="hover:text-accent" style={optSortBtnStyle}>
              <ArrowDownZA size={14} />
            </button>
          </div>
        )}
      </div>
      {optPrefillNote && (
        <span className="text-2xs" style={{ fontWeight: optPrefillNote.truncated ? 600 : 400, color: optPrefillNote.truncated ? '#dc2626' : 'var(--fg-faint)' }}>
          {optPrefillNote.truncated
            ? `This column has more than ${optPrefillNote.cap} distinct values — only the first ${optPrefillNote.cap} became options. Any value beyond that will be cleared on save.`
            : `${optPrefillNote.created} option${optPrefillNote.created === 1 ? '' : 's'} pre-filled from existing values. Review and merge duplicates, then save to keep your data.`}
        </span>
      )}
      {options.length > 0 && (
        <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onOptDragEnd}>
          <SortableContext items={options.map(o => o._key)} strategy={verticalListSortingStrategy}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
              {options.map(o => (
                <OptionRow key={o._key} opt={o}
                  onChange={next => setOptions(prev => prev.map(p => p._key === o._key ? next : p))}
                  onRemove={() => setOptions(prev => prev.filter(p => p._key !== o._key))} />
              ))}
            </div>
          </SortableContext>
        </DndContext>
      )}
      <button type="button"
        onClick={() => setOptions(prev => [...prev, { _key: _optKey(), value: '', color: OPTION_COLORS[(prev.length * 2) % OPTION_COLORS.length] }])}
        className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 5, background: 'none', border: 'none', cursor: 'pointer', color: ACCENT, fontWeight: 600, padding: '2px 0', width: 'fit-content' }}>
        <Plus size={14} /> Add option
      </button>
      {isEdit && options.some(o => o.id != null) && (
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
          {/* T1500: same wording as help/registry.js, because it IS that entry. */}
          {HELP['field.optionRemoval'].short}
        </span>
      )}
    </div>
  );
}

export function LinkRowOptions({ typeLocked, type, tables, linkTableId, onPickTable, linkMulti, setLinkMulti,
  isEdit, origLinkMulti, singleLinkImpact, linkViews, linkViewId, setLinkViewId, relatedFieldName }) {
  if (typeLocked || type !== 'link_row') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
        <span className={lblCls}>Linked table</span>
        {tables === null ? (
          <div className="flex justify-center py-2"><Spinner /></div>
        ) : (
          <SearchableSelect
            value={linkTableId}
            onChange={onPickTable}
            options={tables.map(t => ({ value: t.id, label: t.name }))}
            placeholder="— pick a table —"
            size="sm"
          />
        )}
      </div>
      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
        A matching field is created on the target table, so the link is visible from both sides.
      </span>
      {isEdit && relatedFieldName && (
        <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
          Reciprocal field on target table: <strong style={{ color: 'var(--fg-2)', fontWeight: 500 }}>{relatedFieldName}</strong>
        </span>
      )}
      {linkTableId && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <Check checked={linkMulti} onChange={setLinkMulti} label="Allow linking to multiple records" />
          <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
            Off = each row links to at most one record. Uniqueness on the other side is not enforced.
          </span>
          {isEdit && origLinkMulti && !linkMulti && singleLinkImpact !== 0 && (
            <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start', background: 'var(--canvas)', border: '1px solid #fde68a', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10, marginTop: 2 }}>
              <AlertTriangle size={14} style={{ color: '#d97706', flexShrink: 0, marginTop: 1 }} />
              <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
                {singleLinkImpact == null
                  ? 'Switching to single link: rows that currently have more than one linked record keep only one — the rest are unlinked. This can\'t be undone.'
                  : `Switching to single link: ${singleLinkImpact} ${singleLinkImpact === 1 ? 'row currently has' : 'rows currently have'} more than one linked record and will keep only the first — the rest are unlinked. This can't be undone.`}
              </span>
            </div>
          )}
        </div>
      )}
      {linkTableId && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
          <span className={lblCls}>Limit rows to view <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional)</span></span>
          {linkViews === null ? (
            <div className="flex justify-center py-1"><Spinner /></div>
          ) : linkViews.length === 0 ? (
            <span className="text-2xs text-fg-faint">No views found in the linked table.</span>
          ) : (
            <Select density="form" className="w-full text-fg disabled:opacity-60"
              value={linkViewId ?? ''}
              onChange={v => setLinkViewId(v ? parseInt(v, 10) : null)}
              options={[{ value: '', label: '— all rows (no limit) —' },
                ...linkViews.map(v => ({ value: v.id, label: v.name }))]} />
          )}
        </div>
      )}
    </div>
  );
}

export function SortAlphaOption({ type, sortAlpha, setSortAlpha }) {
  if (!SORT_ALPHA_TYPES.has(type)) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <Check checked={sortAlpha} onChange={setSortAlpha} label="Sort values alphabetically" />
      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>Applies everywhere this field is shown — grid, record detail, cards, Raw Data.</span>
    </div>
  );
}

// T829: Location — virtual EDABLO type on a text/long_text column. The flag
// lives in field_meta (no Baserow column change); every renderer switches on
// it: grid cell, record detail, forms. A bare string stays a legal value
// (address without coordinates), so flipping an existing address column on
// requires zero data migration.
// T701: Checklist joined it on long_text. One cell holds one kind of value, so
// Location, Checklist and rich text switch each other off.
export function VirtualTypeOptions({ type, locFlag, checklistFlag, setMetaFlags, richText, setRichText }) {
  if (type !== 'long_text' && type !== 'text') return null;
  const setLoc = v => setMetaFlags(m => ({ ...m, locFlag: v, checklistFlag: v ? false : m.checklistFlag }));
  const setList = v => {
    setMetaFlags(m => ({ ...m, checklistFlag: v, locFlag: v ? false : m.locFlag }));
    if (v && richText) setRichText(false);
  };
  return (
    <>
      <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
        <Check checked={locFlag} onChange={setLoc} label="Location field" />
        <HelpTip id="field.locationField" />
      </div>
      {type === 'long_text' && (
        <div style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
          <Check checked={checklistFlag && !richText} onChange={setList} label="Checklist field" />
          <HelpTip id="field.checklistField" />
        </div>
      )}
    </>
  );
}

export function FileOptions({ type, maxFilesCfg, setMaxFilesCfg, maxFileMbCfg, setMaxFileMbCfg, maxTotalMbCfg, setMaxTotalMbCfg, maxUploadMb }) {
  if (type !== 'file') return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
      <span className={lblCls}>Max files <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional)</span></span>
      <input
        type="number" min={1} max={99}
        value={maxFilesCfg}
        onChange={e => setMaxFilesCfg(e.target.value.replace(/[^0-9]/g, ''))}
        placeholder="Unlimited"
        className={selectCls}
        style={{ width: 120 }}
      />
      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>Blocks adding more than this many attachments. Existing files over the limit stay (read-only). Empty = unlimited.</span>
      {[['Max size per file (MB)', maxFileMbCfg, setMaxFileMbCfg], ['Max total size (MB)', maxTotalMbCfg, setMaxTotalMbCfg]].map(([label, value, set]) => (
        <label key={label} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
          <span className={lblCls}>{label} <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional)</span></span>
          <input type="number" min={1} value={value} onChange={e => set(e.target.value.replace(/[^0-9]/g, ''))}
            placeholder="No limit" className={selectCls} style={{ width: 120 }} />
        </label>
      ))}
      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
        Per file and for all files of one cell together.{maxUploadMb ? ` The server takes at most ${maxUploadMb} MB per file.` : ''} Files already there stay.
      </span>
    </div>
  );
}

export function CollaboratorsOptions({ typeLocked, type, notifyOnAdd, setNotifyOnAdd }) {
  if (typeLocked || type !== 'multiple_collaborators') return null;
  return <Check checked={notifyOnAdd} onChange={setNotifyOnAdd} label="Notify user when added to a record" />;
}
