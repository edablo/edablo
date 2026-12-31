// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FieldDisplay.jsx
import { splitBySize, sizeNote } from '../utils/fileSizeLimits.js';   // T2705
import { useState, useRef, useEffect } from 'react';
import NativeButton from './NativeButton';   // T2733
import { hasNoInlineEditor } from '../utils/readOnlyFields';   // T1364
import { fieldLabel } from '../utils/fieldMeta';   // T1347
import { ACCENT } from '../constants';
// FieldValue: read-only renderer for all field types (uidt).
// FieldEditor: editable renderer (returns read-only for complex types).
import RichTextEditor from './RichTextEditor';
import RichTextSourceEditor from './RichTextSourceEditor';
import { ChevronDown, Upload, Loader2 } from 'lucide-react';
import { contactKindOfUidt, contactHref } from '../utils/contactHref';   // T2032
import { ContactLink, ContactInput } from './ContactField';           // T2032
import SmartPortal from './SmartPortal';
import useEscapeKey from '../hooks/useEscapeKey';
import AttachmentCell from './AttachmentCell';
import AttachmentModal from './AttachmentModal';
import FitText from './FitText';
import { mdToHtml } from './RichTextCell';
import { apiFetch, apiPost } from '../api/client';
import { loginHref } from '../state/loginReturn';   // T1957
import { showToast } from '../utils/toast';
import { ManageOptionsButton, SelectOptionsModal } from './SelectOptionsManager';
import { MultiSelectControl } from './MultiSelectControl';   // T2031

import { fmtNumber, applyDateFormat, brDateFmt, fmtDateTimeCell, parseDateInput, renderNumberAffix, fmtDuration, parseNumberInput, fmtNumberEdit } from './table/columnHelpers';
import { parseDuration } from './table/tableHelpers';
import { chipStyle, hexToRgba } from '../utils/chipColors';
import MiniCalendar from './MiniCalendar';
import { dateRange, canCommitDate, blockedHint } from '../utils/dateAllowance';   // T2266
import ProgressBar from './ProgressBar';
import { LocationChip, LocationControl } from './LocationEditor';   // T829
import { locationText } from '../utils/locationValue';              // T829
import { ChecklistEditor, ChecklistSummary, ChecklistView } from './Checklist';   // T701
import { checklistText, isChecklistField, parseChecklist } from '../utils/checklist';
import { resolveProgressMode } from '../utils/progressColor';
import { renderCheckboxIcon, resolveRatingStyle, CB_FILLED_IDS } from './table/checkboxStyles';
import { resolveSelectChip } from '../utils/selectStyle';   // T981: formula text result -> select chip
import { CHIP_SIZE_STEP_DOWN } from '../utils/textSizes';
import { uploadFileUrl, uploadError } from '../utils/uploadTarget.js';   // T1556
import { safeHref, safeHttpUrl } from '../utils/safeUrl';

// Resolve a select-option colour (null | hex | Baserow name) → { bg, fg }.
// Shared by Badge (chip) and SingleSelectControl (filled / list).
// Colour is resolved and dimmed via utils/chipColors — single source of truth.
const badgeColors = chipStyle;

export function Badge({ label, color, textCls = 'text-xs' }) {
  // color: null | hex (#rrggbb) | Baserow name ("blue", "dark-red"...)
  const { bg, fg } = badgeColors(color);
  return (
    // T1254: was `inline-block px-2 py-px ... leading-tight` -- 1px of
    // vertical padding where every sibling chip has 2px, and this is the
    // record-detail renderer of the formula overlay, so it sat next to a
    // native select chip and lost by exactly that pixel.
    <span className={`edablo-chip max-w-full overflow-hidden text-ellipsis align-top ${textCls} font-semibold`}
      style={{ background: bg, color: fg }}>
      {label}
    </span>
  );
}


// SingleSelectControl -- record-detail-only single-select renderer (E1 field widget).
// Two independent axes, both driven by the field-widget setup:
//   selectStyle: 'chip' (pill badge) | 'filled' (whole control tinted with the option color)
//   selectMode : 'dropdown' (collapsed trigger + portaled popover) | 'list' (radio rows, always visible)
// editable=false -> pure display (no chevron / no interaction). Picking commits immediately via onChange.
// NOT used by tables / drawer / linked widgets -- those keep FieldValue/FieldEditor untouched.
// minH: shared single-line control height (FIELD_CONTROL_MIN_H, px) handed down by
// FieldWidget so the select trigger paints the SAME box height as the text / date /
// checkbox / chip controls next to it. The trigger used to carry py-1.5 and came out
// 34px tall at size S -- 4px taller than the chip box and 8px taller than a text box,
// which is what made a row of same-sized fields look ragged. 0 = caller does not care
// (the field-setup preview), which keeps the old intrinsic height. Dropdown mode only:
// list mode is a multi-row control that sizes itself.
// T1758: `stageGrey` is a Map(optionTitle -> {reachable, from}) or null. When it
// is present, an option this role may not move TO from where the record stands
// is rendered greyed WITH THE REASON rather than removed -- the maintainer's decision, and
// the same rule the setup panels follow (T1123): a vanished option cannot be told
// apart from a field that does not have it. The Map is built by the caller with
// stepperModel.reachableTargets, the one reader the table cell and the Stages
// widget also use, so three surfaces cannot answer this differently.
export function SingleSelectControl({ field, value, onChange, selectStyle = 'chip', selectMode = 'dropdown', editable = false, allowAddOptions = false, textCls = 'text-sm', minH = 0, stageGrey = null, stageHint = null }) {
  const [mgrOpen, setMgrOpen] = useState(false);
  const [optOverride, setOptOverride] = useState(null);
  useEffect(() => { setOptOverride(null); }, [field?.options]);
  const options = optOverride ?? (field?.options ?? []);
  const optMap = Object.fromEntries(options.map(o => [o.title, o.color]));
  const asStr = v => (v && typeof v === 'object' ? (v.value ?? v.title ?? v.name ?? '') : String(v ?? ''));
  const cur = asStr(value);
  const curColor = (value && typeof value === 'object' && value.color) ? value.color : (cur ? optMap[cur] : null);
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);

  // Chip text size derived from the field's value size (Default/Large/X-Large).
  // Default keeps the original text-xs; larger sizes scale up the chip.
  const chipSize = ({ 'text-sm': 'text-xs', 'text-lg': 'text-sm', 'text-xl': 'text-base', 'text-2xs': 'text-2xs' })[textCls.split(' ')[0]] ?? 'text-xs';
  const OptionRow = ({ o, asRadio }) => {
    const sel = o.title === cur;
    const { bg, fg } = badgeColors(o.color);
    // T1758: unreachable for this role FROM THIS STAGE -- greyed, titled, inert.
    // The current value is never blocked: writing the value a row already holds
    // is not a move, and the server agrees.
    const _st = stageGrey ? stageGrey.get(o.title) : null;
    const blocked = !!_st && _st.reachable === false && !sel;
    const disabled = (!editable && asRadio) || blocked;
    return (
      <button type="button" disabled={disabled} title={blocked && stageHint ? stageHint(_st) : undefined}
        onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); if (!editable || blocked) return; onChange(sel && asRadio ? null : o.title); if (!asRadio) setOpen(false); }}
        style={blocked ? { opacity: 0.45 } : undefined}
        className={'w-full flex items-center gap-2 text-left rounded-lg px-1.5 py-1 transition-colors '
          + (blocked ? 'cursor-not-allowed' : (editable ? 'cursor-pointer hover:bg-accent-bg/30' : 'cursor-default'))}>
        {asRadio && (
          <span className={'inline-flex w-3.5 h-3.5 rounded-full border-2 items-center justify-center flex-shrink-0 ' + (sel ? 'border-accent' : 'border-line-2')}>
            {sel && <span className="w-1.5 h-1.5 rounded-full bg-accent" />}
          </span>
        )}
        <span className={`edablo-chip ${chipSize} font-semibold`} style={{ background: bg, color: fg }}>{o.title}</span>
      </button>
    );
  };

  // ---- LIST MODE ----
  if (selectMode === 'list') {
    return (
      <>
        <div className="flex flex-col gap-0.5">
          {editable && allowAddOptions && field?.id != null && (
            <div className="flex items-center justify-end pb-0.5">
              <ManageOptionsButton onClick={() => setMgrOpen(true)} />
            </div>
          )}
          {options.map(o => <OptionRow key={o.title} o={o} asRadio />)}
          {editable && cur && (
            <button type="button" onMouseDown={e => e.stopPropagation()}
              onClick={e => { e.stopPropagation(); onChange(null); }}
              className="text-left text-2xs text-fg-faint hover:text-accent px-1.5 pt-0.5">
              Clear selection
            </button>
          )}
        </div>
        {editable && allowAddOptions && field?.id != null && (
          <SelectOptionsModal open={mgrOpen} onClose={() => setMgrOpen(false)} fieldId={field.id}
            fieldLabel={fieldLabel(field) || 'options'} onSaved={setOptOverride} />
        )}
      </>
    );
  }

  // ---- DROPDOWN MODE ----
  const filled = selectStyle === 'filled';
  const fc = badgeColors(curColor);
  const triggerInner = cur
    ? (filled
        ? <span className="font-semibold truncate" style={{ color: fc.fg }}>{cur}</span>
        : <span className={`edablo-chip ${chipSize} font-semibold`} style={{ background: fc.bg, color: fc.fg }}>{cur}</span>)
    : <span className="text-fg-faint">&nbsp;</span>;

  // Read-only display
  if (!editable) {
    if (filled) return (
      <div className={textCls + ' w-full rounded-lg px-3 py-1 border flex items-center'} style={{ minHeight: minH || undefined, background: cur ? fc.bg : 'var(--surface-2)', borderColor: cur ? hexToRgba(fc.fg, 0.10) : 'var(--line)' }}>
        {triggerInner}
      </div>
    );
    // Bare chip, no frame. The flex wrapper only exists to give it the shared control
    // height; SingleSelect always renders valueAlign 'left' (FieldWidget), so
    // justify-start matches the previous text-align behaviour exactly.
    return (
      <div className="flex items-center" style={{ minHeight: minH || undefined }}>
        {cur ? <Badge label={cur} color={curColor} /> : <span className={'text-fg-faint ' + textCls}>&nbsp;</span>}
      </div>
    );
  }

  // Editable dropdown
  return (
    <>
      <button ref={btnRef} type="button"
        onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); setOpen(o => !o); }}
        className={'w-full flex items-center justify-between gap-2 rounded-lg px-3 py-1 border transition-colors ' + (filled && cur ? '' : 'bg-surface ') + (open ? 'border-accent' : (filled && cur ? '' : 'border-line hover:border-accent/60'))}
        style={filled && cur
          ? { minHeight: minH || undefined, background: fc.bg, borderColor: open ? undefined : hexToRgba(fc.fg, 0.10) }
          : { minHeight: minH || undefined }}>
        <span className="min-w-0 flex items-center">{triggerInner}</span>
        <ChevronDown size={16} className="flex-shrink-0" style={{ color: filled && cur ? fc.fg : 'var(--fg-faint)' }} />
      </button>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)}>
          <div className="bg-surface border border-line rounded-lg shadow-menu" style={{ width: btnRef.current?.offsetWidth, minWidth: 180 }}>
            {allowAddOptions && field?.id != null && (
              <div className="flex items-center justify-end px-1.5 pt-1">
                <ManageOptionsButton onClick={() => setMgrOpen(true)} />
              </div>
            )}
            <div className="py-1 max-h-72 overflow-auto">
              {options.map(o => <OptionRow key={o.title} o={o} asRadio={false} />)}
              {cur && (
                <button type="button" onMouseDown={e => e.stopPropagation()}
                  onClick={e => { e.stopPropagation(); onChange(null); setOpen(false); }}
                  className="w-full text-left text-2xs text-fg-faint hover:text-accent px-3 py-1 mt-0.5 border-t border-line">
                  Clear selection
                </button>
              )}
            </div>
          </div>
        </SmartPortal>
      )}
      {allowAddOptions && field?.id != null && (
        <SelectOptionsModal open={mgrOpen} onClose={() => setMgrOpen(false)} fieldId={field.id}
          fieldLabel={field?.displayLabel || field?.name || field?.title || 'options'} onSaved={setOptOverride} />
      )}
    </>
  );
}

// Stateful wrapper so attachment field in RecordDetailDrawer is clickable
function AttachmentFieldValue({ value }) {
  const [open, setOpen] = useState(false);
  const files = Array.isArray(value) ? value : [];
  return (
    <>
      <AttachmentCell
        files={files}
        rowPx={40}
        displayMode="list"
        onOpen={() => setOpen(true)}
        readOnly
      />
      {open && (
        <AttachmentModal
          files={files}
          readOnly
          title="Attachments"
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}

const SCALAR_LOOKUP_UIDTS = new Set([
  'Number', 'Decimal', 'Currency', 'Percent', 'FormulaNumber',
  'Date', 'DateTime', 'CreatedTime', 'LastModifiedTime', 'FormulaDate',
  'Checkbox', 'FormulaBoolean',
]);

// T1466: "would FieldValue draw nothing for this?" -- asked by callers that need
// to put something else there instead. MiniatureCard is the first: a card whose
// slot-1 field is empty rendered an 80px blank bar with no way to tell one record
// from another (measured on x_t1416only: three roots and a node as empty bars,
// while the same records outside card mode read "#14 #15 #16").
//
// It MIRRORS FieldValue's early return rather than being called by it, and that
// is deliberate. Three branches run BEFORE that return -- a Location renders its own
// chip with its own empty state, and a selectStyle field may resolve a configured
// fallback chip precisely FOR the empty value (the comment there says so). Making
// FieldValue defer to this helper would change what those two render; making the
// helper ignore them would hand callers a wrong answer. So it answers for the
// cases it can and says "not blank" for the three that own their empty state.
// test_card_fallback.cjs pins the pair: a fourth early branch added above that
// return must be reflected here, or the gate goes red.
export function fieldRendersBlank(field, value) {
  if (field?.uidt === 'Button') return false;               // T2733: a button has no value, and is drawn
  if (field?.location) return false;                        // LocationChip owns its empty state
  if (field?.selectStyle?.options?.length) return false;    // a fallback chip may exist for ''
  return value === null || value === undefined || value === '';
}

// T2491: the link patterns are bounded -- unbounded, 40 000 characters of "[" took 1.6 s.
// Strip markdown formatting so LongText copies (and, T1926, shows single-line) as plain text
export const stripMarkdown = s => String(s)
  .replace(/!\[.{0,1000}?\]\(.{0,2000}?\)/g, '')
  .replace(/\[([^\]]{1,1000})\]\(.{0,2000}?\)/g, '$1')
  .replace(/#{1,6}\s+/gm, '')
  .replace(/\*\*(.+?)\*\*/gs, '$1')
  .replace(/__(.+?)__/gs, '$1')
  .replace(/\*(.+?)\*/gs, '$1')
  .replace(/_(.+?)_/gs, '$1')
  .replace(/`{1,3}[^`]*`{1,3}/g, '')
  .replace(/~~(.+?)~~/gs, '$1')
  .replace(/^>\s*/gm, '')
  .replace(/^[-*+]\s+/gm, '')
  .replace(/^\d+\.\s+/gm, '')
  .replace(/\n{3,}/g, '\n\n')
  .trim();

// The signs of a rating: a plain row, or (with onPick) one button per sign.
// T2494: a click on a sign sets the rating, the same one again clears it -- as in the table (RatingCell).
function RatingSigns({ field, value, ratingStyle, glyphPx = 18, onPick = null }) {
  const cur = parseInt(value) || 0;
  const max = Math.min(parseInt(field?.max_value) || 5, 20);   // T2491: a bound; Baserow allows 10
  const { Component: RIco, icoId, active, inactive } = resolveRatingStyle(ratingStyle ?? field?.ratingStyle);
  const fill = CB_FILLED_IDS.has(icoId);
  const sign = (n) => (
    <RIco key={n} size={Math.round(glyphPx * 0.78)}
      fill={n <= cur && fill ? active : 'none'}
      stroke={n <= cur ? active : inactive}
      strokeWidth={2} />
  );
  return (
    <div className="flex items-center gap-0.5">
      {Array.from({ length: max }, (_, i) => i + 1).map(n => (onPick
        ? <button key={n} type="button" aria-label={`${n} / ${max}`} aria-pressed={n === cur} onClick={() => onPick(n === cur ? 0 : n)} className="leading-none">{sign(n)}</button>
        : sign(n)))}
    </div>
  );
}

export function FieldValue({ field, value, checkboxStyle, ratingStyle, textCls = 'text-xs', glyphPx = 18, fitWidth = false, valueAlign = 'left', emptyDash = false, wrap = true, buttonDisabled = false, rowRef = null }) {
  // T829: Location — virtual type flagged in field_meta (enriched via applyFieldMeta).
  if (field?.location) return <LocationChip raw={value} textCls={textCls} emptyDash={emptyDash} />;
  // T981: formula TEXT result rendered as a select chip (field_meta selectStyle,
  // enriched via applyFieldMeta). Deliberately ABOVE the empty-value early return
  // below: an empty formula result matches no option, which is precisely the case
  // the configured fallback option exists for -- gating it after the return would
  // leave the default chip dead for exactly the value it was configured for.
  // No match and no fallback -> falls through to the normal rendering.
  if (field?.selectStyle?.options?.length) {
    const _chip = resolveSelectChip(field.selectStyle, value);
    if (_chip) return <Badge label={_chip.label} color={_chip.color} textCls={textCls} />;
  }
  if (field?.uidt === 'Button') return <NativeButton field={field} rowRef={rowRef} disabled={buttonDisabled} textCls={textCls} />;   // T2733: it has no value
  if (value === null || value === undefined || value === '') return emptyDash ? <span className={`text-fg-faint ${textCls}`}>—</span> : <span className={textCls} aria-hidden="true">{'\u00A0'}</span>;
  const { uidt, options = [] } = field;
  const optMap = Object.fromEntries(options.map(o => [o.title, o.color]));
  const asStr = v => (v && typeof v === 'object' ? (v.value ?? v.title ?? v.name ?? '') : String(v ?? ''));
  const colorOf = v => (v && typeof v === 'object' && v.color) ? v.color : optMap[asStr(v)];

  // A Lookup field whose target resolves to a SCALAR uidt (FormulaNumber /
  // FormulaDate / FormulaBoolean -- see router_baserow.py list_fields, which
  // overrides Lookup -> FormulaNumber etc. when array_formula_type is
  // number/date/boolean) still arrives shaped like Baserow's native lookup
  // array, [{id, value}], on the record-detail fetch path: that single-row
  // GET hits the real Baserow REST API, which always wraps lookup values that
  // way. The Raw Data list fetch instead reads the flattened PG column
  // directly and already gets a bare scalar -- so without this unwrap the two
  // views showed the SAME field differently (plain number in the table,
  // "[object Object]" in record detail, since Number([{...}]) is NaN). Unwrap
  // to the underlying scalar BEFORE the type branches below so both paths
  // render identically. Never touches genuinely multi-valued targets
  // (MultiSelect / Links / Attachment / a plain text Lookup) -- those keep
  // uidt 'Lookup' and fall through to the generic Array branch further down,
  // which already renders them as chips.
  if (Array.isArray(value) && SCALAR_LOOKUP_UIDTS.has(uidt)) {
    const first = value[0];
    value = (first && typeof first === 'object') ? (first.value ?? first.title ?? first.name ?? null) : (first ?? null);
    if (value === null || value === undefined || value === '') {
      return emptyDash ? <span className={`text-fg-faint ${textCls}`}>—</span> : <span className={textCls} aria-hidden="true">{'\u00A0'}</span>;
    }
  }

  if (uidt === 'Checkbox' || uidt === 'FormulaBoolean') {   // T310: lookup/formula boolean -> same glyph path, source style
    // Wrap the glyph in an inline-flex box (matching the default checkbox span
    // below) so the value container's text-${valueAlign} actually centers /
    // right-aligns it: a bare lucide <svg> is display:block under Tailwind
    // preflight and ignores text-align. The table centers via a flex cell, so
    // CheckboxCell keeps calling renderCheckboxIcon bare.
    return (
      <span className="inline-flex items-center justify-center flex-shrink-0" style={{ width: glyphPx, height: glyphPx }}>
        {renderCheckboxIcon(checkboxStyle ?? field?.checkboxStyle, value === true || value === 1 || value === 'true', glyphPx)}
      </span>
    );
  }
  if (uidt === 'Rating' || field?.rating_lookup) return <RatingSigns field={field} value={value} ratingStyle={ratingStyle} glyphPx={glyphPx} />;   // T310: lookup over Rating -> source glyphs + scale
  if (uidt === 'SingleSelect') { const s = asStr(value); return <Badge label={s} color={colorOf(value)} />; }
  if (uidt === 'MultiSelect') {
    const vals = Array.isArray(value) ? value : String(value).split(',');
    return <div className="flex flex-wrap gap-1">{vals.map((v, i) => { const s = asStr(v).trim(); return s ? <Badge key={i} label={s} color={colorOf(v)} /> : null; })}</div>;
  }
  if (uidt === 'Attachment') {
    return <AttachmentFieldValue value={value} />;
  }
  if (uidt === 'FormulaButton') {
    const btn = value && typeof value === 'object' ? value : null;
    if (!btn?.url) return emptyDash ? <span className="text-fg-faint text-xs">&mdash;</span> : <span className={textCls} aria-hidden="true">{'\u00A0'}</span>;
    // buttonDisabled (T112-parity): a formula button is actionable ONLY when the
    // field is editable/unlocked (same rule as the table cell + FieldWidget).
    // Not editable -> greyed, non-clickable span instead of a live link.
    // Size (the maintainer 2026-07-05): NO hardcoded font-size -- inherit the field value
    // size via textCls so S/M/L scale the label; em-based padding keeps the box
    // proportional so the whole button grows with the text, not just the frame.
    const btnStyle = {
      display:'inline-flex', alignItems:'center', padding:'0.2em 0.7em',
      borderRadius:'calc(8px * var(--radius-factor, 1))', fontWeight:500, textDecoration:'none',
      whiteSpace:'nowrap', lineHeight:1.4,
    };
    if (buttonDisabled) {
      return (
        <span title="Editing is disabled for this field" aria-disabled="true"
          onClick={e => { e.preventDefault(); e.stopPropagation(); }}
          className={textCls}
          style={{ ...btnStyle, background:'var(--surface-2)', border:'1px solid var(--line)',
                   color:'var(--fg-faint)', cursor:'not-allowed', userSelect:'none' }}>
          {btn.label || btn.url}
        </span>
      );
    }
    // Silent mode (field_meta.webhookSilent, enriched via applyFieldMeta): fire the
    // URL in the BACKGROUND via /api/actions/fire-url (host-allowlisted) instead of
    // opening a new tab — same behaviour as the table cell. T2405: the server fires
    // the CELL ({tableId,rowId,fieldId}), never a URL we hand it, so a surface that
    // does not pass rowRef renders the plain link instead (the browser opens it).
    if (field?.webhookSilent === true && rowRef?.tableId != null && rowRef?.rowId != null && field?.id) {
      return (
        <button type="button"
          onMouseDown={e => e.stopPropagation()}
          onClick={async e => {
            e.preventDefault(); e.stopPropagation();
            const el = e.currentTarget;
            if (el.disabled) return;
            el.disabled = true;
            try {
              await apiPost('/api/actions/fire-url', { tableId: rowRef.tableId, rowId: rowRef.rowId, fieldId: field.id,
                pageId: rowRef.pageId ?? null, widgetId: rowRef.widgetId ?? null });
              showToast(btn.label ? btn.label : 'Done', 'success');
            } catch (err) {
              showToast(err?.message || 'Action failed');
            } finally { if (el) el.disabled = false; }
          }}
          className={`hover:bg-surface-2 ${textCls}`}
          style={{ ...btnStyle, background:'var(--surface-2)', border:'1px solid var(--line-2)',
                   color:'var(--fg-2)', cursor:'pointer' }}>
          {btn.label || btn.url}
        </button>
      );
    }
    if (!safeHref(btn.url)) return <span className={textCls}>{btn.label || btn.url}</span>;   // T2448: refused address = plain text
    return (
      <a href={safeHref(btn.url)} target="_blank" rel="noopener noreferrer"
         onClick={e => e.stopPropagation()}
         className={`hover:bg-surface-2 ${textCls}`}
         style={{ ...btnStyle, background:'var(--surface-2)', border:'1px solid var(--line-2)',
                  color:'var(--fg-2)', cursor:'pointer' }}>
        {btn.label || btn.url}
      </a>
    );
  }
  const _ck = contactKindOfUidt(uidt);   // T2032: Email / PhoneNumber / URL -> mailto / tel / https link
  if (_ck && contactHref(_ck, asStr(value))) return <ContactLink kind={_ck} value={asStr(value)} label={_ck === 'url' ? field.linkReplacementText : null} textCls={textCls} />;
  // T175: formula/text field flagged Display as URL -> render an http(s) value as a
  // link (label = linkReplacementText, else the URL). Non-URL values fall through to plain text.
  if (field?.displayAsUrl || uidt === 'Formula') {   // T175 follow-up: formula fields auto-linkify http(s) values
    const _u = safeHttpUrl(String(value));   // T2491: http(s) only -- safeHref would link a bare "1.25" or "firma.pl" too
    if (_u) return <a href={_u} title={_u} target="_blank" rel="noopener noreferrer" className={`${textCls} text-blue-500 hover:underline break-all`}>{field.linkReplacementText || _u}</a>;
  }
  if (uidt === 'Date') { const _n = <span className={`${textCls} text-fg-2`}>{fmtDateTimeCell(value, field, false)}</span>; return fitWidth ? <FitText align={valueAlign}>{_n}</FitText> : _n; }
  if (uidt === 'DateTime' || uidt === 'CreatedTime' || uidt === 'LastModifiedTime') { const _n = <span className={`${textCls} text-fg-2`}>{fmtDateTimeCell(value, field, true)}</span>; return fitWidth ? <FitText align={valueAlign}>{_n}</FitText> : _n; }
  if (uidt === 'FormulaDate') { const _n = <span className={`${textCls} text-fg-2`}>{fmtDateTimeCell(value, field, !!field.date_include_time)}</span>; return fitWidth ? <FitText align={valueAlign}>{_n}</FitText> : _n; } // T183: grid/record-detail parity for date-result formula fields
  if (isChecklistField(field)) return wrap ? <ChecklistView value={value} textCls={textCls} /> : <ChecklistSummary value={value} textCls={textCls} />;   // T701
  // T1926: wrap=false is MiniatureCard's single-line contract (64px tile,
  // content centred, overflow hidden). This branch used to ignore it and always
  // render block HTML, so a line break in the value became a second line that
  // pushed the card's FIRST line -- the record's number -- up out of view (the maintainer
  // 2026-10-19, "Powiazane zamowienia wychodzace"). One plain line instead, so
  // the caller's `truncate` ellipsis applies exactly as for any other text.
  if (uidt === 'LongText' && !wrap) return (
    <span className={`${textCls} text-fg-2`}>{stripMarkdown(String(value).slice(0, 10000)).replace(/<[^<>]*>/g, ' ').replace(/\s+/g, ' ').trim()}</span>
  );
  if (uidt === 'LongText') return (
    <div className={`${textCls} text-fg-2 rte-view`} style={{ lineHeight: 1.65 }}
      dangerouslySetInnerHTML={{ __html: mdToHtml(String(value), field?.render_mode) }}
    />
  );
  if (uidt === 'Duration' || field?.duration_lookup) {
    // T310: native Duration + lookup-over-Duration -- format seconds with the
    // field's duration format (both previously fell through to raw text).
    const _n = <span className={`${textCls} text-fg-2`}>{fmtDuration(value, field.duration_format || 'h:mm:ss')}</span>;
    return fitWidth ? <FitText align={valueAlign}>{_n}</FitText> : _n;
  }
  if (['Number','Decimal','Currency','Percent','FormulaNumber'].includes(uidt)) {
    const n = Number(value);
    if (isNaN(n)) return <span className={`${textCls} text-fg-2`}>{String(value)}</span>;
    const _pre = field.number_prefix ?? '';
    const _suf = field.number_suffix ?? '';
    const _sep = field.number_separator ?? '';
    const _dec = field.dtxs != null ? parseInt(field.dtxs) : 2;
    const _render = renderNumberAffix(fmtNumber(n, _dec, _sep), _pre, _suf);
    const _pmode = resolveProgressMode(field);
    if (_pmode === 'bar' || _pmode === 'barValue') {
      // T1194: same reserve rule as the table cell -- the field's `max` in the
      // field's own format, so a record detail and a table column reserve alike.
      const _reserve = renderNumberAffix(
        fmtNumber((typeof field.progressMax === 'number' && field.progressMax > 0) ? field.progressMax : 100, _dec, _sep),
        _pre, _suf);
      return <ProgressBar value={n} max={field.progressMax} start={field.progressStart} end={field.progressEnd} label={_render} mode={_pmode} reserve={_reserve} />;
    }
    const _node = <span className={`${textCls} text-fg-2`}>{_render}</span>;
    return fitWidth ? <FitText align={valueAlign}>{_node}</FitText> : _node;
  }
  if (Array.isArray(value) && uidt !== 'Links' && uidt !== 'LinkToAnotherRecord' && uidt !== 'MultipleCollaborators') {
    // T246: shared step-down table (utils/textSizes) -- this local copy was
    // missing the xlarge/xxlarge (text-[22px]/text-[26px]) keys, so a Value
    // size of L/XL silently fell back to the XS chip size for these chips.
    const chipSize = CHIP_SIZE_STEP_DOWN[textCls.split(' ')[0]] ?? 'text-xs';
    const items = value.map((r, i) => {
      let label = r?.Title ?? r?.label ?? r?.name ?? r?.value ?? (typeof r === 'object' ? null : String(r));
      let color = null;
      if (label && typeof label === 'object') { color = label.color ?? null; label = label.value ?? label.title ?? label.name ?? null; }
      return { key: r?.id ?? i, label: (label == null ? '' : String(label)), color };
    }).filter(it => it.label !== '');
    if (!items.length) return emptyDash ? <span className={`text-fg-faint ${textCls}`}>—</span> : <span className={textCls} aria-hidden="true">&nbsp;</span>;
    // Chip only when the value IS an entity: a coloured select option, or a lookup
    // whose target is the linked table's primary field (link_lookup). Every other
    // array-valued computed field (Lookup / Formula / Rollup / Count of text /
    // number / date / ...) renders as plain comma-joined text. Relations
    // (Links / collaborators) fall through to the generic chip branch below.
    if (field.link_lookup === true || field.lookup_link === true || items.some(it => it.color != null)) {
      return <div className="flex flex-wrap gap-1 min-w-0">{items.map(it => <Badge key={it.key} label={it.label} color={it.color} textCls={chipSize} />)}</div>;
    }
    return <span className={`${textCls} text-fg-2${wrap ? ' whitespace-pre-wrap break-words' : ''}`}>{items.map(it => it.label).join(', ')}</span>;
  }
  if (Array.isArray(value)) {
    // T246: same fix as the branch above -- this is the Links/LinkToAnotherRecord/
    // MultipleCollaborators chip path, the one the reported bug (L/XL stuck at M
    // for a linked-record chip) actually hit.
    const chipSize = CHIP_SIZE_STEP_DOWN[textCls.split(' ')[0]] ?? 'text-xs';
    const chips = value.map((r, i) => {
      let label = r?.Title ?? r?.label ?? r?.name ?? r?.value ?? (typeof r === 'object' ? null : String(r));
      let color = null;
      // Lookup of a single select nests the option object: {id, value:{id,color,value}}
      if (label && typeof label === 'object') { color = label.color ?? null; label = label.value ?? label.title ?? label.name ?? null; }
      return (label != null && label !== '') ? <Badge key={r?.id ?? i} label={String(label)} color={color} textCls={chipSize} /> : null;
    }).filter(Boolean);
    return chips.length ? <div className="flex flex-wrap gap-1 min-w-0">{chips}</div> : (emptyDash ? <span className={`text-fg-faint ${textCls}`}>—</span> : <span className={textCls} aria-hidden="true">{'\u00A0'}</span>);
  }
  // wrap=false (fixed-height single-line contexts, e.g. MiniatureCard's 64px
  // tile): omit the whitespace override entirely so this span INHERITS the
  // ancestor's `nowrap` from its own `truncate` wrapper instead of forcing
  // pre-wrap -- an explicit white-space on the element always wins over an
  // inherited one, which is what broke truncation here (T112 lesson: any
  // explicit override on the child defeats an ancestor's intended clamp).
  return <span className={`${textCls} text-fg-2${wrap ? ' whitespace-pre-wrap break-words' : ''}`}>{String(value)}</span>;
}


function AttachmentFieldEditor({ value, onChange, uploadCtx = null, limits = null }) {   // T1556
  const files = Array.isArray(value) ? value : [];
  const [dragOver,  setDragOver]  = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadErr, setUploadErr] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const fileRef = useRef(null);

  async function doUpload(fileList) {
    const sel = Array.from(fileList || []);
    if (!sel.length) return;
    setUploading(true); setUploadErr(null);
    const done = [];
    const sized = splitBySize(sel, limits, files);   // T2705
    if (sized.refused.length) setUploadErr(sizeNote(sized.refused));
    for (const f of sized.keep) {
      try {
        const fd = new FormData();
        fd.append('file', f);
        const res = await apiFetch(uploadFileUrl(uploadCtx), { method:'POST', body:fd, timeoutMs:0 });   // T1556
        if (res.status === 401) { window.location.href = loginHref(); return; }
        if (!res.ok) throw await uploadError(res);   // T1556
        const bf = await res.json();
        bf.visible_name = f.name;
        done.push(bf);
      } catch (err) { setUploadErr('Upload failed: ' + err.message.slice(0, 80)); }
    }
    if (done.length) onChange([...files, ...done]);
    setUploading(false);
    if (fileRef.current) fileRef.current.value = '';
  }

  return (
    <>
      <input ref={fileRef} type="file" multiple style={{ display:'none' }}
        onChange={e => doUpload(e.target.files)} />
      {/* Drop zone */}
      <div
        onDragOver={e => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget)) setDragOver(false); }}
        onDrop={e => { e.preventDefault(); setDragOver(false); doUpload(e.dataTransfer.files); }}
        onClick={() => !uploading && fileRef.current?.click()}
        style={{
          border: dragOver ? '2px dashed '+ACCENT : '2px dashed var(--line-2)',
          borderRadius: 'calc(8px * var(--radius-factor, 1))',
          background: dragOver ? 'rgb(var(--accent-tint-rgb) / 0.07)' : 'transparent',
          display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 7,
          padding: '10px 14px', cursor: uploading ? 'wait' : 'pointer',
          transition: 'border-color 0.15s, background 0.15s',
          minHeight: 50, userSelect: 'none',
        }}>
        {uploading
          ? <Loader2 size={14} style={{ color:ACCENT }} className="animate-spin" />
          : <Upload  size={14} style={{ color: dragOver ? ACCENT : 'var(--fg-faint)' }} />}
        <span className="text-xs" style={{ fontWeight:500, color: dragOver ? ACCENT : 'var(--fg-faint)' }}>
          {uploading ? 'Uploading…' : 'Drop files here or click to upload'}
        </span>
      </div>
      {uploadErr && (
        <p className="text-2xs whitespace-pre-line" style={{ color:'#b91c1c', marginTop:4 }}>{uploadErr}</p>
      )}
      {/* Files list */}
      {files.length > 0 && (
        <div style={{ marginTop: 6 }}>
          <AttachmentCell
            files={files} rowPx={40} displayMode="list"
            onOpen={() => setModalOpen(true)}
            readOnly={false} editable onDrop={doUpload}
          />
        </div>
      )}
      {modalOpen && (
        <AttachmentModal
          files={files}
          readOnly={false}
          title="Attachments"
          uploadCtx={uploadCtx}
          limits={limits}
          onClose={() => setModalOpen(false)}
          onFilesChange={next => onChange(next)}
        />
      )}
    </>
  );
}

// T1364: shared with FieldWidget -- this copy had the same 8-entry gap, so
// FieldEditor handed a real number input to a FormulaNumber column.

// T2266: dateAllowance = the field's "Date allowance" rule -- same contract as the table
// cell's DateFmtEditor (CellEditor.jsx): blocked days greyed in the calendar, a
// blocked day typed by hand is not committed, the value it opened with always is.
function StyledDateInput({ value, onChange, onCommit, dateFormat, dateAllowance }) {
  const fmt = dateFormat || 'iso';
  const isoVal = value ? String(value).split('T')[0] : '';
  const [origIso] = useState(isoVal);
  const range = dateRange(dateAllowance, null);
  const [blockedTyped, setBlockedTyped] = useState(false);
  const [text, setText] = useState(() => isoVal ? applyDateFormat(isoVal, fmt) : '');
  const [showCal, setShowCal] = useState(false);
  const wrapRef = useRef(null);
  const ph = { iso: 'YYYY-MM-DD', dmy_dot: 'DD.MM.YYYY', dmy_slash: 'DD/MM/YYYY',
               mdy_slash: 'MM/DD/YYYY', d_mon_y: 'D Mon YYYY' }[fmt] || 'YYYY-MM-DD';
  const done = onCommit || onChange;
  // Returns false when the typed day is blocked, so Enter can stay inside the field
  // (FieldWidget commits + closes on an Enter that reaches its frame).
  const commitText = () => { const iso = parseDateInput(text, fmt); if (iso === null) return true;
    if (!canCommitDate(iso, range, origIso)) { setBlockedTyped(true); return false; }
    done(iso === '' ? null : iso); return true; };
  const pick = (iso) => {
    if (iso === '') { setText(''); done(null); return; }
    setText(applyDateFormat(iso, fmt)); done(iso);
  };
  return (
    <div ref={wrapRef} style={{ position: 'relative', width: '100%' }}>
      <input autoFocus type="text" value={text} placeholder={ph}
        title={blockedTyped ? blockedHint(dateAllowance) : undefined}
        aria-invalid={blockedTyped || undefined}
        onFocus={() => setShowCal(true)}
        onChange={e => { const raw = e.target.value; setText(raw);
          const iso = parseDateInput(raw, fmt);
          if (iso === null) return;
          if (!canCommitDate(iso, range, origIso)) { setBlockedTyped(true); onChange(origIso || null); return; }
          setBlockedTyped(false); onChange(iso === '' ? null : iso); }}
        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); if (!commitText()) e.stopPropagation(); }
                          if (e.key === 'Escape') e.target.blur(); }}
        style={{ font: 'inherit', color: 'inherit', border: 'none', background: 'transparent',
                 outline: 'none', padding: 0, width: '100%', cursor: 'text', textAlign: 'inherit', ...(blockedTyped ? { color: 'var(--danger)' } : null) }} />
      {showCal && <MiniCalendar isoVal={isoVal} anchorRef={wrapRef} onPick={pick} onClose={() => setShowCal(false)} minIso={range.min} maxIso={range.max} />}
    </div>
  );
}

const base    = 'w-full px-2 py-1.5 border border-accent/60 rounded-lg focus:outline-none focus:ring-1 focus:ring-accent';

// MultiSelectControl lives in its own module since T2031 (file-size cap);
// re-exported here so existing imports from FieldDisplay keep working.
export { MultiSelectControl };

// NumberControl — editable number with prefix/suffix decorations. During edit the
// value is shown UNGROUPED (field decimal mark only, NO thousands separator), via
// fmtNumberEdit — the grouped separator otherwise lingers as a stray position
// under arrow-key navigation. On blur it commits the RAW numeric value (Baserow-
// safe) and the read-only display (FieldValue) regroups it. Mirrors the table cell
// editor (CellEditor). NO tabular-nums, so typed digits match the display glyphs.
export function NumberControl({ field, value, onChange, textCls = 'text-sm', naked = false }) {
  const _pre = field?.number_prefix ?? '';
  const _suf = field?.number_suffix ?? '';
  const _sep = field?.number_separator ?? '';
  const _dec = field?.dtxs != null ? parseInt(field.dtxs) : 2;
  const fmtEdit = v => fmtNumberEdit(v, _dec, _sep);
  const [txt, setTxt] = useState(fmtEdit(value));
  const focusedRef = useRef(false);
  useEffect(() => { if (!focusedRef.current) setTxt(fmtEdit(value)); }, [value, _sep, _dec]); // eslint-disable-line
  const commit = () => {
    focusedRef.current = false;
    if (txt == null || String(txt).trim() === '') { onChange?.(null); setTxt(''); return; }
    const raw = parseNumberInput(txt, _sep);
    const n = Number(raw);
    if (isNaN(n)) { setTxt(fmtEdit(value)); return; }   // garbage → revert, don't clear
    onChange?.(n);
    setTxt(fmtEdit(n));
  };
  const inputEl = (
    <input type="text" inputMode="decimal" value={txt}
      onFocus={() => { focusedRef.current = true; }}
      onChange={e => setTxt(e.target.value)}
      onBlur={commit}
      onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); e.currentTarget.blur(); } }}
      className={textCls}
      style={{ minWidth:0, flex:1, width:'100%', background:'transparent', border:'none', outline:'none', font:'inherit', color:'inherit', textAlign:'inherit', padding:0 }}
      autoComplete="off" />
  );
  const wrapCls = naked ? `${textCls} w-full` : `${textCls} ${base}`;
  return (
    <div className={wrapCls} style={{ display:'flex', alignItems:'baseline', gap:2 }}>
      {_pre && <span className="text-2xs text-fg-faint leading-none" style={{ flexShrink:0, userSelect:'none' }}>{_pre}</span>}
      {inputEl}
      {_suf && <span className="text-2xs text-fg-faint leading-none" style={{ flexShrink:0, userSelect:'none' }}>{_suf}</span>}
    </div>
  );
}

// DurationControl — editable duration typed as H:MM[:SS], stored as seconds.
// Masks input via parseDuration and reformats on blur; invalid/empty -> null.
export function DurationControl({ value, onChange, fmt = 'h:mm', textCls = 'text-sm', naked = false }) {
  const [txt, setTxt] = useState(value == null || value === '' ? '' : fmtDuration(value, fmt));
  const focusedRef = useRef(false);
  useEffect(() => { if (!focusedRef.current) setTxt(value == null || value === '' ? '' : fmtDuration(value, fmt)); }, [value, fmt]);
  const cls = naked ? `${textCls} w-full bg-transparent focus:outline-none` : `${textCls} ${base}`;
  const commit = () => {
    focusedRef.current = false;
    const sec = parseDuration(txt);
    onChange(sec);
    setTxt(sec == null ? '' : fmtDuration(sec, fmt));
  };
  return (
    <input type="text" value={txt} placeholder="h:mm"
      onFocus={() => { focusedRef.current = true; }}
      onChange={e => setTxt(e.target.value)}
      onBlur={commit}
      onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); e.currentTarget.blur(); } }}
      className={cls} style={{ textAlign: 'inherit' }} />
  );
}

// T1556: uploadCtx names the field an attachment upload targets; T2030: autoOpen = open a panel editor at once
export function FieldEditor({ field, value, onChange, onCommit, checkboxStyle, textCls = 'text-sm', naked = false, glyphPx = 18, allowAddOptions = false, uploadCtx = null, autoOpen = false }) {
  const { uidt, options = [] } = field;
  const inputCls = naked ? `${textCls} w-full bg-transparent focus:outline-none` : `${textCls} ${base}`;
  // T829: Location — wins over the raw uidt so text/long_text edits via the panel.
  if (field?.location) return (
    <LocationControl value={value} editable textCls={textCls} defaultOpen={autoOpen}
      onCommit={v => { onChange?.(v); onCommit?.(v); }} />
  );
  // T701: a form has no onCommit and reads the value at Submit, so there every change is handed over at once.
  if (isChecklistField(field)) return (
    <ChecklistEditor value={value} textCls={textCls} immediate={!onCommit} onCommit={v => { onChange?.(v); onCommit?.(v); }} />
  );
  if (uidt === 'Attachment') return <AttachmentFieldEditor value={value} onChange={onChange} uploadCtx={uploadCtx} limits={field} />;
  if (hasNoInlineEditor(uidt)) return <FieldValue field={field} value={value} />;

  if (uidt === 'Checkbox') {
    return (
      <button onClick={() => onChange(!value)}
        style={{ background:'none', border:'none', cursor:'pointer', padding:0, display:'flex', alignItems:'center' }}>
        {renderCheckboxIcon(checkboxStyle, !!value, glyphPx)}
      </button>
    );
  }
  if (uidt === 'SingleSelect') return (
    <select value={value ?? ''} onChange={e => onChange(e.target.value || null)}
      className={inputCls + ' bg-surface'}>
      <option value="">—</option>
      {options.map(o => <option key={o.title} value={o.title}>{o.title}</option>)}
    </select>
  );
  if (uidt === 'MultiSelect') return (
    <MultiSelectControl field={field} value={value} editable textCls={textCls} allowAddOptions={allowAddOptions}
      onChange={v => { onChange?.(v); onCommit?.(v); }} />
  );
  if (uidt === 'Duration') return (
    <DurationControl value={value} fmt={field.duration_format || 'h:mm'} textCls={textCls} naked={naked}
      onChange={v => { onChange?.(v); onCommit?.(v); }} />
  );
  if (uidt === 'Date') {
    const dv = value ? String(value).split('T')[0] : '';
    // T1498: `dateFormat` was READ here (`dateFormat || 'iso'`) and never
    // passed, so a record-layout date editor ignored the field's format
    // while the grid honoured it -- same field, two formats, depending on
    // where you edited it. `textCls` went the other way: passed, never
    // declared, so the S/M/L size it promises did nothing.
    return <StyledDateInput value={dv} onChange={onChange} onCommit={onCommit} dateFormat={brDateFmt(field)} dateAllowance={field?.dateAllowance} />;
  }
  if (uidt === 'DateTime') {
    const dv = value ? String(value).slice(0, 16) : '';
    // T2266: the field's "Date allowance" rule -- native min/max grey the picker; a
    // typed out-of-range day is dropped (the controlled input snaps back to the current value).
    const _rDt = dateRange(field?.dateAllowance, field?.date_force_timezone || null);
    return <input type="datetime-local" value={dv} min={_rDt.min ? _rDt.min + 'T00:00' : undefined} max={_rDt.max ? _rDt.max + 'T23:59' : undefined}
      onChange={e => { const nv = e.target.value || null; if (nv && !canCommitDate(nv, _rDt, dv)) return; onChange(nv); }}
      className={inputCls} style={{ textAlign: 'inherit' }} autoComplete="off" />;
  }
  if (['Number','Currency','Decimal','Percent','FormulaNumber'].includes(uidt)) return (
    <NumberControl field={field} value={value} textCls={textCls} naked={naked}
      onChange={v => { onChange?.(v); onCommit?.(v); }} />
  );
  if (uidt === 'Rating') return <RatingSigns field={field} value={value} glyphPx={glyphPx} onPick={v => { onChange?.(v); onCommit?.(v); }} />;
  if (uidt === 'LongText') {
    // T159: explicit markdown/html fields edit as RAW source (monospace);
    // WYSIWYG stays for auto/unset so it never rewrites hand-authored markup.
    const _rm = field?.render_mode;
    if (_rm === 'markdown' || _rm === 'html')
      return <RichTextSourceEditor value={value ?? ''} mode={_rm} onChange={onChange} naked={naked} fillHeight={naked} minHeight={naked ? undefined : 140} />;
    // T1228: same ink as the read side (`text-fg-2` on .rte-view above), so the
    // value does not darken the moment it is clicked -- and so long text keeps
    // matching its neighbours in the row, which are all --fg-2.
    return <RichTextEditor value={value ?? ''} onChange={onChange} textClass={textCls} naked={naked} fillHeight={naked} color="var(--fg-2)" />;
  }
  const _input = <input type="text" value={value ?? ''} onChange={e => onChange(e.target.value)} className={inputCls} style={{ textAlign: 'inherit', minWidth: 0 }} autoComplete="off" data-lpignore="true" data-1p-ignore />;
  const _ck = contactKindOfUidt(uidt);   // T2032: Email / PhoneNumber / URL keep the input + trailing action icon
  return _ck ? <ContactInput kind={_ck} value={value}>{_input}</ContactInput> : _input;
}

// ---------------------------------------------------------------------------
// fieldToClipboardText — convert a field value to a plain-text clipboard string.
// Mirrors FieldValue display logic but returns a string instead of JSX.
// Used by FieldWidget (RLE) and RecordDetailDrawer for copy-on-hover.
// ---------------------------------------------------------------------------
export function fieldToClipboardText(field, value) {
  if (field?.location) return locationText(value);   // T829: copy the address, not the JSON
  if (value === null || value === undefined || value === '') return '';
  if (isChecklistField(field)) { const l = parseChecklist(value); return l ? checklistText(l) : String(value); }   // T701
  const { uidt } = field ?? {};
  const asStr = v => (v && typeof v === 'object' ? (v.value ?? v.title ?? v.name ?? '') : String(v ?? ''));
  const stripMd = stripMarkdown;   // T1926: hoisted, FieldValue's single-line LongText uses it too
  if (uidt === 'Checkbox' || uidt === 'FormulaBoolean') return (value === true || value === 1 || value === 'true') ? 'Yes' : 'No';   // T310
  if (uidt === 'Rating' || field?.rating_lookup) return String(parseInt(value) || 0);   // T310
  if (field?.duration_lookup) return String(fmtDuration(value, field.duration_format || 'h:mm:ss'));   // T310
  if (uidt === 'SingleSelect') return asStr(value);
  if (uidt === 'MultiSelect') {
    const vals = Array.isArray(value) ? value : String(value).split(',');
    return vals.map(v => asStr(v).trim()).filter(Boolean).join(', ');
  }
  if (uidt === 'LongText') return stripMd(value);
  if (uidt === 'Attachment') {
    if (!Array.isArray(value)) return '';
    return value.map(f => f.title || f.name || '').filter(Boolean).join(', ');
  }
  if (uidt === 'LinkToAnotherRecord' || uidt === 'Links') {
    if (!Array.isArray(value)) return String(value);
    return value.map(v => v.value || v.title || v.label || asStr(v)).filter(Boolean).join(', ');
  }
  if (uidt === 'Date') return String(value).split('T')[0];
  if (uidt === 'DateTime') {
    const s = String(value); return s.length >= 16 ? s.slice(0, 16).replace('T', ' ') : s;
  }
  if (uidt === 'MultipleCollaborators') {
    if (!Array.isArray(value)) return String(value);
    return value.map(v => v.name || v.email || '').filter(Boolean).join(', ');
  }
  if (Array.isArray(value)) {
    // Generic array (Lookup etc.) — mirrors FieldValue array branch
    return value.map(r => {
      let label = r?.Title ?? r?.label ?? r?.name ?? r?.value ?? (typeof r === 'object' ? null : String(r));
      if (label && typeof label === 'object') label = label.value ?? label.title ?? label.name ?? null;
      return label != null ? String(label) : null;
    }).filter(Boolean).join(', ');
  }
  return String(value);
}
