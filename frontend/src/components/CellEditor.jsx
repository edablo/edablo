// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CellEditor.jsx
// Generic cell editor for all field types (uidt).
// Overlay types (multiSelect, longText) render as absolute-positioned dropdowns.
// Checkbox and LinkedRecord are handled directly in the grid, not here.
import { Check, Clock, Star, X, Upload, Plus } from 'lucide-react';
import { useState, useRef, useEffect } from 'react';
import RichTextEditor from './RichTextEditor';
import RichTextSourceEditor from './RichTextSourceEditor';
import { apiPost, schemaMutationHeaders } from '../api/client';
import { registerSchemaUndo } from '../state/schemaUndo';
import { showToast } from '../utils/toast';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../context/AuthContext';
import { rolesOf } from '../utils/roles';
import { reachableTargets } from '../widgets/recordWidgets/stepperModel';   // T1758: ONE reader, shared with the Stages widget
import { brHex, BR_HEX_TG, applyDateFormat, parseDateInput, isRealIsoDate, parseNumberInput, fmtNumberEdit } from './table/columnHelpers';
import MiniCalendar from './MiniCalendar';
import { dateRange, canCommitDate, isBlockedIso, todayIso, blockedHint } from '../utils/dateAllowance';   // T2266
import { ManageOptionsButton, SelectOptionsModal } from './SelectOptionsManager';

const textOnBg = h => {
  if (!h || h.length < 7) return '#374151'; // edablo-lint-allow-literal (contrast ink over data chip colours)
  const r = parseInt(h.slice(1,3),16), g = parseInt(h.slice(3,5),16), b = parseInt(h.slice(5,7),16);
  return (0.299*r + 0.587*g + 0.114*b) / 255 > 0.55 ? '#374151' : '#ffffff'; // edablo-lint-allow-literal (contrast ink over data chip colours)
};

// F8: inline "add option" affordance for select editors (gated by columnConfig.allowAddOptions).
const ADD_OPT_COLORS = Object.keys(BR_HEX_TG);
function AddOptInline({ query, fieldId, onAdded }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const label = String(query).trim();
  const add = async (color) => {
    if (busy || !label) return;
    setBusy(true);
    try {
      const res = await apiPost(`/api/fields/${fieldId}/options`, { value: label, color },
        { noOfflineReport: true, headers: schemaMutationHeaders() });
      // T136 S5 tail: created=false means the option already existed (idempotent
      // branch, no Baserow action) -> no undo step; table_id rides the response
      // so nothing threads through the editor tree.
      if (res?.created && res?.table_id) registerSchemaUndo(res.table_id, `Add option "${res.value ?? label}"`);
      onAdded({ title: res.value ?? label, color: brHex(res.color) ?? null });
      setOpen(false);
    } catch (e) {
      showToast(e?.message || 'Could not add option');
    } finally {
      setBusy(false);
    }
  };
  return (
    <div style={{ borderTop:'1px solid var(--surface-2)' }} onMouseDown={e=>e.stopPropagation()}>
      <div onClick={()=>!busy&&setOpen(o=>!o)}
        style={{ display:'flex', alignItems:'center', gap:6, padding:'7px 12px', cursor:busy?'wait':'pointer' }}
        className="text-xs text-accent-strong hover:bg-canvas">
        <Plus size={14}/> Add "{label}"
      </div>
      {open && (
        <div style={{ display:'flex', flexWrap:'wrap', gap:5, padding:'4px 12px 10px' }}>
          {ADD_OPT_COLORS.map(cn => (
            <span key={cn} onClick={()=>add(cn)} title={cn}
              style={{ width:18, height:18, borderRadius:'calc(8px * var(--radius-factor, 1))', cursor:'pointer', background:BR_HEX_TG[cn]||'#e5e7eb' /* edablo-lint-allow-literal (Baserow chip fallback) */, border:'1px solid rgba(0,0,0,0.08)' }}/>
          ))}
        </div>
      )}
    </div>
  );
}


// Focus the field of a long text and put the caret after its last character: the last text node, not
// the end of the box, where a new letter would start a line of its own under the last paragraph.
function caretToEnd(body) {
  const el = body?.querySelector('textarea, [contenteditable]');
  if (!el) return;
  el.focus({ preventScroll: true });
  if (el.tagName === 'TEXTAREA') {
    el.setSelectionRange(el.value.length, el.value.length);
    el.scrollTop = el.scrollHeight;
  } else {
    const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    let last = null;
    for (let n = walk.nextNode(); n; n = walk.nextNode()) if (n.data.trim()) last = n;
    const range = document.createRange();
    if (last) range.setStart(last, last.data.replace(/\n+$/, '').length);
    else range.selectNodeContents(el);
    range.collapse(!!last);
    const s = window.getSelection();
    s.removeAllRanges(); s.addRange(range);
  }
  body.scrollTop = body.scrollHeight;
}

function LongTextEditor({ value, onChange, onCommit, onCancel, mode = 'auto' }) {
  const [hasChanged, setHasChanged] = useState(false);
  // T159: explicit markdown/html fields edit as RAW source (monospace textarea);
  // WYSIWYG stays for auto so it never rewrites hand-authored markup.
  const _src = mode === 'markdown' || mode === 'html';
  // T2595: the box opens with the caret at the end of the text, as the one-line editors do.
  const bodyRef = useRef(null);
  useEffect(() => { caretToEnd(bodyRef.current); }, []);
  // Bug: with no cap, a long paste grew this box past the viewport bottom.
  // SmartPortal is position:fixed, so the overflow was never reachable by
  // page scroll -- the Cancel/Save buttons (rendered after the editor)
  // landed off-screen with no way back. Fix: cap the whole box to the
  // viewport and let the editor content scroll INSIDE that cap; buttons
  // sit outside the scroll area (flexShrink:0) so they stay reachable.
  return (
    <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                  boxShadow: 'var(--shadow-menu)', padding: 8, minWidth: 420,
                  maxHeight: 'min(72vh, 560px)', maxWidth: 'min(var(--overlay-max-w), 760px)', display: 'flex', flexDirection: 'column' }}>
      <div ref={bodyRef} style={{ overflowY: 'auto', overflowX: 'auto', minHeight: 0, flex: 1 }}>
        {_src
          ? <RichTextSourceEditor value={value ?? ''} mode={mode} onChange={(v) => { setHasChanged(true); onChange(v); }} minHeight={140} />
          : <RichTextEditor value={value ?? '' } onChange={(v) => { setHasChanged(true); onChange(v); }} minHeight={140} onEscape={onCancel} />}
      </div>
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 6, marginTop: 6, flexShrink: 0 }}>
        {/* data-cell-tab (T2589): what Tab presses. Unchanged text is closed, not saved: a save would write the row for nothing. */}
        <button onClick={onCancel} title="Cancel" data-cell-tab={hasChanged ? undefined : ''}
          style={{ display:'inline-flex', alignItems:'center', justifyContent:'center', width:26, height:26, background:'none', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))', cursor:'pointer', color:'var(--fg-faint)' }}>
          <X size={14} />
        </button>
        <button onClick={() => onCommit()} title="Save" data-cell-tab={hasChanged ? '' : undefined}
          style={{ display:'inline-flex', alignItems:'center', justifyContent:'center', width:26, height:26, background: hasChanged ? 'var(--accent)' : 'var(--line)', border:'none', borderRadius:'calc(8px * var(--radius-factor, 1))', cursor:'pointer', color: hasChanged ? 'var(--accent-fg)' : 'var(--fg-faint)', transition:'background 0.15s' }}>
          <Upload size={14} />
        </button>
      </div>
    </div>
  );
}

// Convert a datetime entered in `tz` timezone to UTC ISO string
// Works without external libraries using Intl offset trick
function tzToUtcIso(dateStr, timeStr, tz) {
  const dt = `${dateStr}T${timeStr || '00:00'}:00`;
  if (!tz) return new Date(dt).toISOString(); // browser local
  // Treat as UTC first, then correct by the tz offset at that approximate time
  const refUtc  = new Date(dt + 'Z');
  const tzStr   = refUtc.toLocaleString('sv-SE', { timeZone: tz, hour12: false }).replace(' ', 'T');
  const offsetMs = new Date(tzStr + 'Z').getTime() - refUtc.getTime();
  return new Date(refUtc.getTime() - offsetMs).toISOString();
}

function DateTimeEditor({ value, onCommit, onCancel, fieldTitle, forceTz, dateAllowance }) {
  const range = dateRange(dateAllowance, forceTz || null);   // T2266: field's "Date allowance" rule
  // Parse using the column's configured timezone (if any), so picker shows the same time as the cell
  const parseVal = v => {
    if (!v) return { date: '', time: '' };
    const d = new Date(String(v).replace(' ', 'T'));
    if (isNaN(d.getTime())) { const s = String(v); return { date: s.slice(0, 10), time: s.length >= 16 ? s.slice(11, 16) : '' }; }
    const tz = forceTz || undefined;
    return {
      date: d.toLocaleDateString('sv-SE', { timeZone: tz }),
      time: d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: tz }),
    };
  };
  const p = parseVal(value);
  // Uncontrolled inputs — browser handles intermediate typing states natively
  const dateRef = useRef(null);
  const timeRef = useRef(null);
  const markErr = ref => { if (ref.current) ref.current.style.borderColor = '#ef4444'; };
  const clearErr = ref => { if (ref.current) ref.current.style.borderColor = 'var(--line)'; };
  const handleConfirm = () => {
    const date = dateRef.current?.value ?? '';
    const time = timeRef.current?.value ?? '';
    if (!date) { onCommit(null); return; }
    const dOk = isRealIsoDate(date);   // T1848: 2026-09-31 is not a day, though new Date() accepts it
    const tOk = !time || /^\d{2}:\d{2}$/.test(time);
    if (!dOk) { markErr(dateRef); return; }
    if (!canCommitDate(date, range, p.date)) { markErr(dateRef); return; }   // T2266: typed out-of-range date rejected
    if (!tOk) { markErr(timeRef); return; }
    // Convert entered time (in column's tz) to UTC ISO
    onCommit(tzToUtcIso(date, time, forceTz || null));
  };
  // Browser timezone abbreviation shown on Now button so user understands their local context
  const browserTzLabel = new Date().toLocaleTimeString('en-GB', { timeZoneName: 'short' }).split(' ').pop();
  const nowBlocked = isBlockedIso(todayIso(forceTz || null), range);   // T2266: 'future' / 'past' block Now too
  const handleNow = () => {
    if (nowBlocked) return;
    // Commit current UTC time directly — tzToUtcIso not needed, now.toISOString() is already UTC
    onCommit(new Date().toISOString());
  };
  const iStyle = { borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '5px 8px', outline: 'none', color: 'var(--fg-2)', border: '1px solid var(--line)' };
  return (
    <div
      style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
               boxShadow: 'var(--shadow-menu)', padding: 12, minWidth: 290 }}
      onKeyDown={e => { if (e.key === 'Enter') handleConfirm(); if (e.key === 'Escape') { e.stopPropagation(); onCancel(); } }}>
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginBottom: 8 }}>
        <span className="text-2xs" style={{ fontWeight: 600, color: 'var(--fg-faint)',
                       textTransform: 'uppercase', letterSpacing: '0.05em' }}>
          {fieldTitle || 'Date & Time'}
        </span>
        <span className="text-2xs" style={{ color: 'var(--line-2)', fontWeight: 400 }}>
          {new Date().toLocaleTimeString('en-GB', { timeZoneName: 'short', timeZone: forceTz || undefined }).split(' ').pop()}
        </span>
      </div>
      <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <input type="date" autoFocus ref={dateRef} defaultValue={p.date} min={range.min || undefined} max={range.max || undefined}
          onChange={() => clearErr(dateRef)}
          className="text-xs" style={{ ...iStyle, flex: 1 }} />
        <input type="time" ref={timeRef} defaultValue={p.time}
          onChange={() => clearErr(timeRef)}
          className="text-xs" style={{ ...iStyle, width: 96 }} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 10 }}>
        <button onClick={handleNow} disabled={nowBlocked} title={nowBlocked ? 'Past dates are blocked for this field' : 'Set current time'} className="text-2xs"
          style={{ display:'inline-flex', alignItems:'center', gap: 4, padding: '3px 8px',
                   fontWeight: 500, border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                   cursor: nowBlocked ? 'not-allowed' : 'pointer', opacity: nowBlocked ? 0.45 : 1, background: 'none', color: 'var(--fg-muted)' }}>
          <Clock size={12} /> Now <span style={{ color: 'var(--fg-faint)', fontWeight: 400, marginLeft: 2 }}>{browserTzLabel}</span>
        </button>
        <div style={{ display: 'flex', gap: 6 }}>
          <button onClick={() => onCommit(null)} title="Clear"
            style={{ display:'inline-flex', alignItems:'center', justifyContent:'center',
                     width: 26, height: 26, background: 'none', border: '1px solid var(--line)',
                     borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer', color: 'var(--fg-faint)' }}>
            <X size={14} />
          </button>
          <button onClick={handleConfirm} title="Confirm"
            style={{ display:'inline-flex', alignItems:'center', justifyContent:'center',
                     width: 26, height: 26, background: 'var(--accent)', border: 'none',
                     borderRadius: 'calc(8px * var(--radius-factor, 1))', cursor: 'pointer', color: 'var(--accent-fg)' }}>
            <Check size={14} />
          </button>
        </div>
      </div>
    </div>
  );
}

export const OVERLAY_TYPES = new Set(['multiSelect', 'longText', 'singleSelect', 'collaborators', 'dateTime']);

// T1270 (the maintainer, 2026-08-30): an in-cell editor must not change the cell. There
// used to be two recipes -- an underlined one for text and a bordered box for
// number / duration / time -- and both forced `text-sm` while the grid renders at
// `text-xs`, so entering a cell underlined the text or grew the number and pushed
// it sideways. Nothing about that told the reader anything the caret does not.
// One class now, carrying no chrome of its own: DateFmtEditor in this same file
// has worked exactly this way all along and was the model.
// The "you are editing" signal stays where it belongs -- on the CELL, as an inset
// ring (TableBody), which cannot shift a single pixel of content.
const cellInputCls = 'w-full bg-transparent outline-none';

// Date editor: text shown/edited in the column display format (ISO stays ISO) +
// native browser calendar via a hidden date input (showPicker). No custom calendar.
// T2266: dateAllowance = the field's "Date allowance" rule. A blocked day is greyed in
// the calendar; a blocked day TYPED by hand is refused (red, not committed, and
// the parent's pending value is reset to the original) -- except the value the
// editor opened with, so an existing past date never traps the record.
function DateFmtEditor({ value, fmt, onChange, onCommit, onCancel, dateAllowance }) {
  const isoVal = value ? String(value).split('T')[0] : '';
  const [origIso] = useState(isoVal);
  const range = dateRange(dateAllowance, null);
  const [blockedTyped, setBlockedTyped] = useState(false);
  const [text, setText] = useState(() => isoVal ? applyDateFormat(isoVal, fmt) : '');
  const [showCal, setShowCal] = useState(false);
  const wrapRef = useRef(null);
  useEffect(() => { setShowCal(true); }, []);
  const doneRef = useRef(false);
  const ph = { iso: 'YYYY-MM-DD', dmy_dot: 'DD.MM.YYYY', dmy_slash: 'DD/MM/YYYY',
               mdy_slash: 'MM/DD/YYYY', d_mon_y: 'D Mon YYYY' }[fmt] || 'YYYY-MM-DD';
  const finishIso = (iso) => { if (doneRef.current) return; doneRef.current = true; onCommit(iso === '' || iso == null ? null : iso); };
  const cancel = () => { if (doneRef.current) return; doneRef.current = true; onCancel(); };
  const commitText = () => {
    if (doneRef.current) return;
    const iso = parseDateInput(text, fmt);
    if (iso === null) { cancel(); return; }
    if (!canCommitDate(iso, range, origIso)) { setBlockedTyped(true); return; }
    finishIso(iso);
  };
  const pick = (iso) => {
    if (iso === '') { setText(''); onChange(null); finishIso(null); return; }
    setText(applyDateFormat(iso, fmt)); onChange(iso); finishIso(iso);
  };
  return (
    <div ref={wrapRef} style={{ position: 'relative', width: '100%' }}>
      <input autoFocus type="text" value={text} placeholder={ph}
        title={blockedTyped ? blockedHint(dateAllowance) : undefined}
        aria-invalid={blockedTyped || undefined}
        style={{ font: 'inherit', color: blockedTyped ? 'var(--danger)' : 'inherit', border: 'none', background: 'transparent',
                 outline: 'none', padding: 0, width: '100%', fontVariantNumeric: 'tabular-nums', textAlign: 'inherit' }}
        onChange={e => { const raw = e.target.value; setText(raw);
          const iso = parseDateInput(raw, fmt);
          if (iso === null) return;
          if (!canCommitDate(iso, range, origIso)) { setBlockedTyped(true); onChange(origIso || null); return; }
          setBlockedTyped(false); onChange(iso === '' ? null : iso); }}
        onKeyDown={e => {
          if (e.key === 'Enter') { e.preventDefault(); commitText(); }
          else if (e.key === 'Escape') { e.preventDefault(); cancel(); }
        }} />
      {showCal && <MiniCalendar isoVal={isoVal} anchorRef={wrapRef} onPick={pick} onClose={() => setShowCal(false)} minIso={range.min} maxIso={range.max} />}
    </div>
  );
}

const CheckMark = () => <Check size={9} color="white" strokeWidth={2.5} />;  // edablo-lint-allow-icon-size (checkbox glyph, box-fitted)

// Number cell editor — non-editable prefix/suffix decorations + plain number
// input. The DISPLAYED text lives HERE, in local state seeded with fmtNumberEdit:
// the field's decimal mark and NO thousands separator (the grouped separator
// otherwise lingers as a stray position under arrow-key navigation); the read-only
// display regroups on commit. What travels UP through onChange is always the RAW
// numeric string (parseNumberInput), never the localised text. NO tabular-nums:
// the typed digits match the read-only display glyphs.
// T1214: it used to be the other way round — the PARENT held "40480,00" and only
// this editor's own commit paths (blur, Enter) parsed it. A click OUTSIDE the cell
// is a THIRD commit path (useTableEditing commits editingCell.value directly,
// deliberately, so the value is not lost when the input unmounts) and it PATCHed
// the comma-decimal string, which validate.py's float() rejects — 422 "Must be a
// number." on a cell the user had not even typed into. Only comma-decimal columns
// (PERIOD_COMMA/SPACE_COMMA) could hit it, which is why it surfaced on a Polish
// tenant. Same shape as FieldDisplay.NumberControl (record detail), which owns its
// text and reports numbers upward — that twin never had the bug.
function NumberCellEditor({ value, onChange, onCommit, onCancel, columnConfig = {}, onValidationError }) {
  const _nf = columnConfig?.numFmt ?? {};
  const prefix    = (columnConfig.prefix != null && columnConfig.prefix !== '') ? columnConfig.prefix : (_nf.prefix ?? '');
  const suffix    = (columnConfig.suffix != null && columnConfig.suffix !== '') ? columnConfig.suffix : (_nf.suffix ?? '');
  const separator = _nf.separator ?? '';
  const decimals  = _nf.decimals != null ? _nf.decimals : 2;
  const allowNeg  = columnConfig?.allowNegative !== false;
  const [text, setText] = useState(() => (value == null || value === '' ? '' : fmtNumberEdit(value, decimals, separator)));
  const validateAndCommit = (val) => {
    if (val == null || String(val).trim() === '') { onCommit(null); return; }
    const raw = parseNumberInput(val, separator);
    const n = Number(raw);
    if (isNaN(n)) { onCancel(); return; }                      // garbage → revert, don't clear
    if (allowNeg === false && n < 0) { onValidationError?.('Negative values are not allowed for this column.'); onCancel(); return; }
    onCommit(raw);
  };
  // Keep the parent's copy commit-safe on every keystroke: an intermediate state
  // that is not yet a number ("-", "1,2,3") leaves the last good value upstairs
  // rather than pushing junk into it — blur/Enter still revert those via onCancel.
  const typed = (raw) => {
    setText(raw);
    if (String(raw).trim() === '') { onChange(null); return; }
    const parsed = parseNumberInput(raw, separator);
    if (!isNaN(Number(parsed))) onChange(parsed);
  };
  const shared = {
    type: 'text', inputMode: 'decimal', autoFocus: true, value: text, autoComplete: 'off',
    onChange: (e) => typed(e.target.value),
    onBlur: () => validateAndCommit(text),
    onKeyDown: (e) => { if (e.key === 'Enter') validateAndCommit(text); else if (e.key === 'Escape') onCancel(); },
  };
  if (!(prefix || suffix))
    return <input {...shared} className={cellInputCls} style={{ minWidth:0, width:'100%', textAlign:'inherit', font:'inherit', color:'inherit' }} />;
  return (
    // No chrome and NO font size: `font:'inherit'` on the input below resolves
    // against THIS element, so a `text-sm` here was the whole reason a number
    // grew on click while the text next to it did not.
    <div style={{ display:'flex', alignItems:'baseline', gap:2, width:'100%' }}>
      {prefix && <span className="text-2xs text-fg-faint leading-none" style={{ flexShrink:0, userSelect:'none' }}>{prefix}</span>}
      <input {...shared} style={{ minWidth:0, flex:1, background:'transparent', border:'none', outline:'none', font:'inherit', color:'inherit', textAlign:'inherit', padding:0 }} />
      {suffix && <span className="text-2xs text-fg-faint leading-none" style={{ flexShrink:0, userSelect:'none' }}>{suffix}</span>}
    </div>
  );
}

// T1758: the stage workflow, resolved ONCE for this editor. `reachableTargets`
// annotates every option rather than filtering it -- the maintainer's decision: an option
// the role may not reach is GREYED with the reason, never hidden, because a
// vanished option cannot be told apart from a field that simply does not have it
// (T1123's rule, applied to data instead of to setup). `stageValue` is where the
// ROW stands; without it the editor would grey by role alone, which is the wrong
// answer on every row but one, since the rule is about a PAIR.
function useStageGrey(columnConfig, options, user) {
  const rules = Array.isArray(columnConfig?.transitions) ? columnConfig.transitions : null;
  if (!rules || !rules.length) return null;
  const steps = (options || []).map(o => (typeof o === 'string' ? { value: o } : { value: o.title ?? String(o) }));
  const ann = reachableTargets({ steps, value: columnConfig.stageValue, roles: rolesOf(user), rules });
  return new Map(ann.map(a => [a.value, a]));
}

export default function CellEditor({ type, value, options = [], onChange, onCommit, onCancel, onPatch, columnConfig = {}, onValidationError, fieldTitle = '' }) {
  const forceTz = columnConfig.forceTz ?? null;
  const allowAddOptions = !!columnConfig.allowAddOptions;
  const addFieldId = columnConfig.fieldId ?? null;
  const [optQuery, setOptQuery] = useState('');
  const [extraOpts, setExtraOpts] = useState([]);
  const [mgrOpen, setMgrOpen] = useState(false);
  const [optsOverride, setOptsOverride] = useState(null);
  const { user } = useAuth();
  const { t } = useTranslation('common');
  const stageGrey = useStageGrey(columnConfig, optsOverride ?? options, user);   // T1758
  if (!type || type === 'readonly') return null;

  // —— Long text (rich text / markdown) ——————————————————
  if (type === 'longText') return <LongTextEditor value={value} onChange={onChange} onCommit={onCommit} onCancel={onCancel} mode={columnConfig.render_mode || 'auto'} />;

  // —— Multi-select ————————————————————————
  if (type === 'multiSelect') {
    const _base = (optsOverride ?? options).map(o => typeof o === 'string' ? { title: o, color: null } : { title: o.title ?? String(o), color: o.color ?? null });
    const opts = [..._base, ...extraOpts.filter(eo => !_base.some(b => String(b.title).toLowerCase() === String(eo.title).toLowerCase()))];
    const selected = new Set(String(value ?? '').split(',').map(v => v.trim()).filter(Boolean));
    const toggle = opt => {
      const next = new Set(selected);
      next.has(opt) ? next.delete(opt) : next.add(opt);
      const newVal = [...next].filter(Boolean).join(', ');
      onChange(newVal);
      onPatch?.(newVal);
    };
    const canAdd = allowAddOptions && addFieldId;
    const _q = optQuery.trim().toLowerCase();
    const _shown = canAdd && _q ? opts.filter(o => String(o.title).toLowerCase().includes(_q)) : opts;
    const _exact = opts.some(o => String(o.title).toLowerCase() === _q);
    const _onAdded = opt => { setExtraOpts(p => [...p, opt]); setOptQuery(''); toggle(opt.title); };
    const clearAll = () => { onChange(''); onPatch?.(''); };
    return (
      <div style={{ background:'var(--surface)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))', boxShadow:'var(--shadow-menu)', minWidth:200, overflow:'hidden', maxHeight:340, overflowY:'auto' }}>
        <SelectOptionsModal open={mgrOpen} onClose={() => setMgrOpen(false)} fieldId={addFieldId} fieldLabel={fieldTitle || 'options'} onSaved={setOptsOverride} />
        {canAdd && (
          <div style={{ display:'flex', alignItems:'center', borderBottom:'1px solid var(--surface-2)' }}>
            <input autoFocus value={optQuery} onChange={e=>setOptQuery(e.target.value)} placeholder="Search or add..."
              onMouseDown={e=>e.stopPropagation()}
              className="text-xs" style={{ flex:1, minWidth:0, boxSizing:'border-box', padding:'7px 12px', border:'none', background:'transparent', color:'var(--fg-2)', outline:'none' }}/>
            <div style={{ paddingRight:6, flexShrink:0 }} onMouseDown={e=>e.stopPropagation()}>
              <ManageOptionsButton onClick={() => setMgrOpen(true)} />
            </div>
          </div>
        )}
        {selected.size > 0 && (
          <div onClick={clearAll}
            style={{ display:'flex', alignItems:'center', padding:'7px 12px', cursor:'pointer', borderBottom:'1px solid var(--surface-2)' }}
            className="text-xs text-fg-faint hover:bg-canvas">— clear all —</div>
        )}
        {_shown.length === 0 && !(canAdd && _q && !_exact) && <div className="text-xs" style={{ padding:'8px 12px', color:'var(--fg-faint)' }}>No options</div>}
        {_shown.map(o => (
          <div key={o.title} onClick={() => toggle(o.title)}
            style={{ display:'flex', alignItems:'center', gap:8, padding:'7px 12px', cursor:'pointer',
                     borderLeft: selected.has(o.title) ? '2px solid var(--accent)' : '2px solid transparent' }}
            className="text-xs hover:bg-canvas">
            <span style={{ width:14, height:14, borderRadius:'calc(3px * var(--radius-factor, 1))', border: selected.has(o.title) ? '2px solid var(--accent)' : '2px solid var(--line-2)', background: selected.has(o.title) ? 'var(--accent)' : 'var(--surface)', display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0 }}> {/* edablo-lint-allow-radius (micro element below the control step) */}
              {selected.has(o.title) && <CheckMark />}
            </span>
            {o.color
              ? <span className="text-xs" style={{ background: o.color, color: textOnBg(o.color), padding:'1px 8px', borderRadius:'calc(8px * var(--radius-factor, 1))', fontWeight:500 }}>{o.title}</span>
              : <span className={selected.has(o.title) ? 'text-accent-strong font-medium' : 'text-fg-2'}>{o.title}</span>
            }
          </div>
        ))}
        {canAdd && _q && !_exact && <AddOptInline query={optQuery} fieldId={addFieldId} onAdded={_onAdded}/>}
      </div>
    );
  }

  // —— Single-select —— instant dropdown (overlay), no second click needed
  if (type === 'singleSelect') {
    const _base = (optsOverride ?? options).map(o => typeof o === 'string' ? { title: o, color: null } : { title: o.title ?? String(o), color: o.color ?? null });
    const opts = [..._base, ...extraOpts.filter(eo => !_base.some(b => String(b.title).toLowerCase() === String(eo.title).toLowerCase()))];
    const canAdd = allowAddOptions && addFieldId;
    const _q = optQuery.trim().toLowerCase();
    const _shown = canAdd && _q ? opts.filter(o => String(o.title).toLowerCase().includes(_q)) : opts;
    const _exact = opts.some(o => String(o.title).toLowerCase() === _q);
    const _onAdded = opt => { setExtraOpts(p => [...p, opt]); setOptQuery(''); onChange(opt.title); onCommit(opt.title); };
    return (
      <div style={{ background:'var(--surface)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))', boxShadow:'var(--shadow-menu)', minWidth:200, overflow:'hidden', maxHeight:320, overflowY:'auto' }}>
        <SelectOptionsModal open={mgrOpen} onClose={() => setMgrOpen(false)} fieldId={addFieldId} fieldLabel={fieldTitle || 'options'} onSaved={setOptsOverride} />
        {canAdd && (
          <div style={{ display:'flex', alignItems:'center', borderBottom:'1px solid var(--surface-2)' }}>
            <input autoFocus value={optQuery} onChange={e=>setOptQuery(e.target.value)} placeholder="Search or add..."
              onMouseDown={e=>e.stopPropagation()}
              className="text-xs" style={{ flex:1, minWidth:0, boxSizing:'border-box', padding:'7px 12px', border:'none', background:'transparent', color:'var(--fg-2)', outline:'none' }}/>
            <div style={{ paddingRight:6, flexShrink:0 }} onMouseDown={e=>e.stopPropagation()}>
              <ManageOptionsButton onClick={() => setMgrOpen(true)} />
            </div>
          </div>
        )}
        {value && (
          <div onClick={() => { onChange(null); onCommit(null); }}
            style={{ display:'flex', alignItems:'center', padding:'7px 12px', cursor:'pointer', borderBottom:'1px solid var(--surface-2)' }}
            className="text-xs text-fg-faint hover:bg-canvas">— clear —</div>
        )}
        {_shown.map(o => {
          const isSelected = o.title === value;
          // T1758: an option this role may not move TO from where the row stands
          // is greyed and says why -- never removed. The click is a no-op rather
          // than a request the server would answer with 422.
          const _st = stageGrey ? stageGrey.get(o.title) : null;
          const _blocked = !!_st && _st.reachable === false;
          const _why = !_blocked ? undefined
            : (_st.from ? t('errors.transition_unavailable_from', { from: _st.from })
                        : t('errors.transition_unavailable'));
          return (
            <div key={o.title} title={_why}
              onClick={_blocked ? undefined : () => { onChange(o.title); onCommit(o.title); }}
              style={{ display:'flex', alignItems:'center', gap:6, padding:'6px 12px',
                       cursor: _blocked ? 'not-allowed' : 'pointer', opacity: _blocked ? 0.45 : 1,
                       borderLeft: isSelected ? '2px solid var(--accent)' : '2px solid transparent' }}
              className={_blocked ? 'text-xs' : 'text-xs hover:bg-canvas'}>
              {o.color
                ? <span style={{ background: o.color, color: textOnBg(o.color), padding:'1px 8px', borderRadius:'calc(8px * var(--radius-factor, 1))', fontWeight:500, whiteSpace:'nowrap' }}>{o.title}</span>
                : <span className={isSelected ? 'text-accent-strong font-medium' : 'text-fg-2'}>{o.title}</span>
              }
            </div>
          );
        })}
        {_shown.length === 0 && !(canAdd && _q && !_exact) && <div className="text-xs" style={{ padding:'8px 12px', color:'var(--fg-faint)' }}>No options</div>}
        {canAdd && _q && !_exact && <AddOptInline query={optQuery} fieldId={addFieldId} onAdded={_onAdded}/>}
      </div>
    );
  }

  // —— Rating (stars) —————————————————————
  if (type === 'rating') {
    const max = options.length || 5;
    const cur = parseInt(value) || 0;
    return (
      <div style={{ display:'flex', gap:2, alignItems:'center' }}>
        {Array.from({ length: max }, (_, i) => i + 1).map(n => (
          <button key={n}
            onClick={() => { const v = n === cur ? 0 : n; onChange(v); onCommit(v); }}
            style={{ background:'none', border:'none', cursor:'pointer', padding:'0 1px', lineHeight:0 }}>
            <Star size={18} fill={n <= cur ? 'var(--accent)' : 'none'} stroke={n <= cur ? 'var(--accent)' : 'var(--line-2)'} strokeWidth={2} />
          </button>
        ))}
      </div>
    );
  }

  // —— Date: format-aware text + native calendar ——
  if (type === 'date') {
    return <DateFmtEditor value={value} fmt={columnConfig.dateFormat || 'iso'} onChange={onChange} onCommit={onCommit} onCancel={onCancel} dateAllowance={columnConfig.dateAllowance} />;
  }

  // —— DateTime: custom popover with separate date + time inputs ——
  if (type === 'dateTime') {
    return <DateTimeEditor value={value} onCommit={onCommit} onCancel={onCancel} fieldTitle={fieldTitle} forceTz={forceTz} dateAllowance={columnConfig.dateAllowance} />;
  }

  // —— Duration ——————————————————————————
  if (type === 'duration') {
    return (
      <input type="text" autoFocus value={value ?? ''}
        onChange={e => onChange(e.target.value)}
        onBlur={() => onCommit()}
        onKeyDown={e => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') onCancel(); }}
        className={cellInputCls}
        style={{ minWidth: 0, width: '100%', textAlign: 'inherit', font: 'inherit', color: 'inherit' }}
        placeholder="h:mm"
      />
    );
  }

  // —— Simple input types ———————————————————
  // -- Multiple collaborators picker
  if (type === 'collaborators') {
    // T2517: a person without an account is no longer offered, but one who stands in
    // the cell stays in its list -- the new value is built from this list, so leaving
    // them out would drop them the moment somebody else is added.
    const current = Array.isArray(value) ? value : [];
    const offered = options ?? [];
    const allUsers = [...offered, ...current.filter(c => c?.id != null && !offered.some(u => u.id === c.id))
      .map(c => ({ ...c, name: c.name || c.value || String(c.id) }))];
    const selIds = new Set(current.map(u => u.id));
    const toggle = user => {
      const next = new Set(selIds);
      next.has(user.id) ? next.delete(user.id) : next.add(user.id);
      const newVal = allUsers.filter(u => next.has(u.id));
      onChange(newVal);
      onPatch?.(newVal);
    };
    return (
      <div style={{ background:'var(--surface)', border:'1px solid var(--line)', borderRadius:'calc(8px * var(--radius-factor, 1))',
                    boxShadow:'var(--shadow-menu)', minWidth:230,
                    maxHeight:300, overflowY:'auto' }}>
        {allUsers.length === 0 && (
          <div className="text-xs" style={{ padding:'8px 12px', color:'var(--fg-faint)' }}>No users</div>
        )}
        {allUsers.map(u => {
          const isSel = selIds.has(u.id);
          const initials = u.name.split(' ').map(n => n[0] || '').join('').toUpperCase().slice(0, 2);
          return (
            <div key={u.id} onClick={() => toggle(u)}
              style={{ display:'flex', alignItems:'center', gap:8, padding:'7px 12px', cursor:'pointer',
                       borderLeft: isSel ? '2px solid var(--accent)' : '2px solid transparent' }}
              className="text-xs hover:bg-canvas">
              <span style={{ width:14, height:14, borderRadius:'calc(3px * var(--radius-factor, 1))', /* edablo-lint-allow-radius (micro element below the control step) */
                border: isSel ? '2px solid var(--accent)' : '2px solid var(--line-2)',
                background: isSel ? 'var(--accent)' : 'var(--surface)',
                display:'flex', alignItems:'center', justifyContent:'center', flexShrink:0 }}>
                {isSel && <CheckMark />}
              </span>
              <span className="text-2xs" style={{ background:'#0369a1', color:'white', borderRadius:'50%',
                width:22, height:22, display:'inline-flex', alignItems:'center',
                justifyContent:'center', fontWeight:700, flexShrink:0 }}>{initials}</span>
              <span className={isSel ? 'text-accent-strong font-medium' : 'text-fg-2'}>{u.name}</span>
            </div>
          );
        })}
      </div>
    );
  }

  // —— Number — grouped editor (non-deletable separator) + prefix/suffix decorations ——
  if (type === 'number')
    return <NumberCellEditor value={value} onChange={onChange} onCommit={onCommit} onCancel={onCancel} columnConfig={columnConfig} onValidationError={onValidationError} />;

  const INPUT_MAP = { text:'text', email:'email', url:'url', phone:'tel', time:'time' };
  const htmlType = INPUT_MAP[type] ?? 'text';
  return (
    <input type={htmlType} autoFocus value={value ?? ''}
      onChange={e => onChange(e.target.value)}
      onBlur={() => onCommit()}
      onKeyDown={e => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') onCancel(); }}
      className={cellInputCls}
      style={{ minWidth:0, width:'100%', textAlign:'inherit', font:'inherit', color:'inherit' }}
    />
  );
}
