// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/FieldWidget.jsx
// Record-bound field renderer for the Record-detail layout engine (E1).
//
// The config references a field by field_XXXX (D3 field-ID keying -- NEVER by
// title); we re-resolve the live title from the schemaMap supplied by
// RecordLayoutEngine, then read the value from the record (keyed by the CURRENT
// title). Rename-safe -- no config holds a title.
//
// Edit (E1 owner-pass): there is NO global edit toggle/button. When the host is
// in edit mode (`editing` -- owner edit mode, set by the host; T57) and the field is
// editable in its setup (config.editable !== false) and not a read-only type,
// the value is CLICK-TO-EDIT: click swaps the read value for a FieldEditor;
// blur or Enter commits a single-field PATCH via onCommitField. No buttons.
//
// Props (engine-supplied): config, record, schemaMap, editing, onCommitField.

import { useState, useEffect, useRef, useMemo, useContext } from 'react';
import { RecordReadContext } from '../../context/RecordReadContext';   // T2405
import { linkOpAllowed } from '../../utils/linkOps';   // T1242: one reading of allowLink/allowUnlink
import { ROW_HEIGHT, MARGIN } from '../../constants';
import { LayoutList, LayoutGrid, Maximize2, Paperclip, Link2Off } from 'lucide-react';
import FieldInfoTip from './FieldInfoTip';   // T2043: label + description (i) popovers
import HoverCopyButton from '../../components/HoverCopyButton';   // T1962
import portal from '../../utils/portal';
import AttachmentModal from '../../components/AttachmentModal';
import LongTextModal from '../../components/LongTextModal';
import { FieldValue, FieldEditor, SingleSelectControl, MultiSelectControl, Badge } from '../../components/FieldDisplay';
import { ChecklistBox } from '../../components/Checklist';   // T701
import { isChecklistField } from '../../utils/checklist';
import { copyFieldToClipboard } from '../../utils/fieldClipboard';   // T1987
import { useAuth } from '../../context/AuthContext';
import { canAddByRoles, canEditByRoles, resolveAddLinked, canSeeByPerms, isOwnerRole, rolesOf } from '../../utils/roles';
import { reachableTargets } from './stepperModel';   // T1758: ONE reader, shared with the table cell and the Stages widget

// T1758: the stage workflow for a select field, as a Map(option -> {reachable,
// from}) the control can grey by -- or null when the field has no workflow, which
// is every field in every tenant until somebody writes a first rule. Lives OUT
// here rather than in the component for the reason the ratchet on that function
// exists: a new property earns a seam, not seventeen more lines inside an
// 800-line body.
function stageProps(field, record, user, t) {
  const rules = Array.isArray(field?.transitions) && field.transitions.length ? field.transitions : null;
  if (!rules) return {};                       // no workflow -> the control renders exactly as before
  const ann = reachableTargets({
    steps: (field.options || []).map((o) => ({ value: o.title })),
    value: record ? record[field.title] : null,
    roles: rolesOf(user), rules,
  });
  return {
    stageGrey: new Map(ann.map((a) => [a.value, a])),
    stageHint: (st) => (st?.from ? t('errors.transition_unavailable_from', { from: st.from })
                                 : t('errors.transition_unavailable')),
  };
}
// Drop an in-progress edit when the bound ROW or field changes -- and only then.
// T2049: this used to be keyed on the record OBJECT, which arrives anew after
// every refresh, including the SSE echo of the commit the user made a moment ago
// in ANOTHER field. So typing in field A, clicking field B and typing on wiped
// B's editor and its text the instant A's echo landed ("what I typed disappears,
// the second click works"). Measured in both orders, with and without a
// description (i): backend/scripts/scenarios/field_desc_focus.cjs "sequence".
// A refreshed record still retires the optimistic bridge (pendingRef) -- the
// server's value is on screen now -- but it leaves an edit in progress alone.
function useRowScopedEdit(fieldTitle, rowKey, record, pendingRef, reset) {
  const resetRef = useRef(reset);
  useEffect(() => { resetRef.current = reset; });
  useEffect(() => { resetRef.current(); }, [fieldTitle, rowKey]);
  useEffect(() => { pendingRef.current = null; }, [record, pendingRef]);
}

// T253: the FULL picker (List/Cards browse, miniature cards, virtualised T99
// index, "+New record", AI suggest) -- the same one the table cell and the
// Linked-view widget already use. Replaces the minimal FilterControl picker,
// which had no card mode at all, so a link field in a record layout could never
// be switched to Cards.
import LinkedRecordPicker from '../../components/LinkedRecordPicker';
import MiniatureCard from '../../components/MiniatureCard';
import useFieldLink from './useFieldLink';   // T1592: the link half's hooks, out of the 900-line cap's way
import { useTranslation } from 'react-i18next';   // T1447, landed by T1592 once the split made room
import IconDisplay from '../../components/IconDisplay';
import InlineMd from '../../components/InlineMd';
import FlashAuthor from '../../components/FlashAuthor';
import { flashHost } from '../../hooks/useFlashCells';
import AiFillOverlay from '../../components/AiFillOverlay';   // T1175 mark + T1963 running / failed / Recompute
import AttachmentCell from '../../components/AttachmentCell';
import AttachmentEditorInline from '../../components/AttachmentEditorInline';
import { isAttachmentField } from '../../utils/fieldMeta';
import { placementProgress } from '../../utils/progressColor';   // T2264
// T1364: shared reading -- the Set this replaces knew only the bare 'Formula'.
import { hasNoInlineEditor } from '../../utils/readOnlyFields';
import { useKioskDirtyValue } from '../../hooks/useKioskDirty';   // T1693
import { FIELD_SIZE, FIELD_LABEL_SIZE, GLYPH_SIZE, HEIGHT_SIZED_UIDTS, CHIP_WRAP_UIDTS, CHIP_SIZE_STEP_DOWN, FIELD_CONTROL_MIN_H, resolveFieldHeightMode } from '../../utils/textSizes';


// T2494: an EMPTY schemaMap is a card whose fields are still loading, not a missing
// field -- a designer opening a record used to read "Field not found" in every slot
// of the header for as long as the load took.
const fieldsOnTheirWay = (config, schemaMap) => !!config.fieldId && !Object.keys(schemaMap ?? {}).length;

// T2494: a rating in the card is set by one click on a sign, like the table cell -- no step into an editor first.
function RatingBox({ field, value, glyphPx, minH, align, onCommit }) {
  const side = align === 'center' ? 'justify-center' : align === 'right' ? 'justify-end' : 'justify-start';
  return (
    <div onMouseDown={e => e.stopPropagation()} onClick={e => e.stopPropagation()} style={{ minHeight: minH }}
      className={`flex items-center rounded-lg px-1 py-1 border border-line bg-surface ${side}`}>
      <FieldEditor field={field} value={value} glyphPx={glyphPx} onCommit={onCommit} />
    </div>
  );
}

export default function FieldWidget({ config = {}, record, schemaMap, editing = false, onCommitField, onActivate, fieldError, flashed = false, lmb = null, onAutoHeight, tableId = null, rowId = null, allowLinkEdit = false, isDesigner = false, noScroll = false, pageId = null, layoutId = null, recordWidgetId = null, formId = null, nsDraft = 0 }) {
  const readCtx = useContext(RecordReadContext);   // T2405: host page/widget for silent buttons
  const field = schemaMap?.[config.fieldId] ?? null;
  const { user } = useAuth();   // T101-S2: role-gate inline select "+New value"
  const { t } = useTranslation('common');   // T1447
  // T1175: read BEFORE the `!field` early return below -- a hook after a
  // conditional return is the rules-of-hooks bug edablo-lint fails on, and this
  // component has two such returns above the main render.
  const selectAddOk = field?.allowAddOptions === true && canAddByRoles(field?.addRoles, user);
  // RBAC View-As: a previewed role that can't see this field gets a _restricted
  // stub in schemaMap (the value is already stripped from the record). We render
  // an EMPTY, layout-reserving slot for it (no badge, no label, no value) so the
  // preview matches a REAL restricted role byte-for-byte (WYSIWYG, decision
  // 2026-07) -- see the hidden-field guard below, which unifies this stub with
  // the server-stripped `field == null` case. A genuinely-missing field (no
  // schemaMap entry) still shows "Field not found", but only to a viewer who can
  // act on it (real owner / layout designer).
  const restricted = field?._restricted === true;
  // T267 refresh-fix: the two containerRef-gated measuring effects below key on
  // this -- the pre-schema render early-returns WITHOUT the measured container
  // div (see the restricted / "Field not found" returns), so the effects must
  // re-run once the field actually arrives.
  const fieldMissing = field == null;

  // Number FORMAT (prefix/suffix/separator/decimals) comes ONLY from the field's
  // global Baserow schema -- per-placement overrides were removed (E18-S1 parity).
  // Edit it in the field editor ("Edit field..."); it then applies in every widget
  // and record detail at once. FieldValue reads all formatting props from a single
  // `displayField` prop; the only per-placement number bit is progress-bar display.
  const _NUM_UIDTS = ['Currency','Decimal','Number','Percent','FormulaNumber'];
  const displayField = useMemo(() => {
    if (!field || !_NUM_UIDTS.includes(field.uidt)) return field;
    return {
      ...field,
      number_prefix:    field.number_prefix    ?? '',
      number_suffix:    field.number_suffix    ?? '',
      number_separator: field.number_separator ?? '',
      dtxs:             field.dtxs ?? '2',
      // Progress: display MODE is per-widget (new tri-state; legacy
      // numberDisplay/showValue kept as a resolveProgressMode fallback). COLOURS
      // + MAX: the field's (field_meta, already spread from ...field) are the
      // DEFAULT; this widget's own barColor / progressMax override them here.
      progressMode:     config.progressMode ?? field.progressMode,   // T310: inherited lookup bar mode unless the widget sets its own
      numberDisplay:    config.numberDisplay,
      showValue:        config.showValue,
      // T2264 (the maintainer 2026-11-22): widget barColor / progressMax WIN over the field
      ...placementProgress({ barColor: config.barColor, progressMax: config.progressMax }),
    };
  }, [field, config.progressMode, config.numberDisplay, config.progressMax, config.showValue, config.barColor]);

  const [active,     setActive]     = useState(false);
  const [draft,      setDraft]      = useState(null);
  const draftRef = useRef(null); // sync mirror of draft - avoids race in onBlur->commit
  const [userMode,   setUserMode]   = useState(null);
  const [showModal,  setShowModal]  = useState(false);
  const [containerH, setContainerH] = useState(0);
  const containerRef = useRef(null);
  const editorRef    = useRef(null);
  const activeWrapRef = useRef(null); // wraps the inline FieldEditor while active
  const pendingRef   = useRef(null); // optimistic display bridge
  const [longOverflow, setLongOverflow] = useState(false);
  const longBoxRef = useRef(null);

  // Attachment field OR a lookup/formula whose array element type is a file
  // (backend flag attachment_lookup): both render as thumbnails. The lookup stays
  // read-only via hasNoInlineEditor -> canEdit=false, so only the AttachmentCell (read)
  // branch and the read-only AttachmentModal fire -- never the editor / upload.
  const isAttachment = isAttachmentField(field);
  // Tall fields whose white value box should bottom-align with neighbour fields.
  const isTall = isAttachment || field?.uidt === 'LongText';
  // T267: ONE per-field height contract for EVERY field type, resolved by
  // resolveFieldHeightMode (utils/textSizes -- single source shared with the
  // DisplayTabs Height control AND the InterfaceCanvas drag->Fixed path): the
  // unified `config.heightMode` ('auto' | 'fixed'), with the legacy per-type
  // keys (`longTextDisplay` T95 / `attachHeight` T102 / `chipHeight`
  // T80-parity) honoured as a read fallback so saved layouts keep their
  // explicit Fixed. Default = Auto for EVERY type: the cell grows/shrinks to
  // fit label+content (reported via onAutoHeight -> ctx.setHeightOverride, the
  // page scrolls); Fixed keeps the designer-set grid h and scrolls/clips
  // inside the box. Per-type render nuances stay in the branches below
  // (text: bottom fade + Expand modal; attachment: thumbnail grid + bottomGap;
  // chips: wrapped Badge rows).
  const hFixed = resolveFieldHeightMode(config) === 'fixed';
  // Wrapping-TEXT types (LongText / SingleLineText / text Formula / Email / URL / Phone / UUID).
  // T1287: `!isAttachment` first -- a Formula is in that set, and a Formula of FILES is an
  // attachment field, so both were true and ONE Expand click mounted both modals:
  // LongTextModal (z-[200]) hid AttachmentModal (z-[80]) behind the raw joined file names.
  const isHeightText = !isAttachment && HEIGHT_SIZED_UIDTS.has(field?.uidt);
  const longFixed = isHeightText && hFixed;
  const longAuto  = isHeightText && !longFixed;
  // Attachment (T102): Fixed fills the designer-set grid height, scrolls the
  // thumbnail grid inside it and re-enables bottomGap for neighbour alignment.
  const attAuto = isAttachment && !hFixed;
  // Chip-wrapping fields (CHIP_WRAP_UIDTS: Links / MultiSelect / Collaborators):
  // Fixed keeps the designer-set grid height, the chip box scrolls inside it.
  const isChips   = CHIP_WRAP_UIDTS.has(field?.uidt);
  const chipFixed = isChips && hFixed;
  const chipAuto  = isChips && !chipFixed;
  // T267: every REMAINING type (checkbox / dates / numbers / select / rating /
  // duration / user / autonumber / ...) -- previously a hard h-full +
  // overflow-auto clamp with NO Auto option, i.e. the "every new field needs a
  // manual height drag" pain (default add h = 48px < label + control at size S).
  // Auto (default) drops the clamp so the cell hugs label + control (every value
  // box already carries a FIELD_CONTROL_MIN_H floor); Fixed keeps today's
  // clamp-and-scroll behaviour.
  const isRest   = !isHeightText && !isAttachment && !isChips;
  const restAuto = isRest && !hFixed;

  // Live + optimistic display value. Declared HERE (above the long-text overflow
  // effect whose deps are `[longFixed, displayVal]`) so the dependency array does
  // not read displayVal before its initialization — that was a render-time
  // Temporal Dead Zone crashing every FieldWidget ("Cannot access 'displayVal'
  // before initialization"). field?.title guards the `field == null` path, since
  // these now evaluate before the `if (!field)` early return below.
  const liveVal    = record?.[field?.title];
  useKioskDirtyValue('field:' + (field?.title ?? '?'), draft, liveVal);   // T1693 (c)
  const displayVal = pendingRef.current !== null ? pendingRef.current : liveVal;

  useRowScopedEdit(field?.title, rowId ?? record?.id ?? null, record, pendingRef,
    () => { setActive(false); setDraft(null); draftRef.current = null; pendingRef.current = null; });

  // Measure container height for attachment thumbnail sizing.
  // (fieldMissing/restricted in deps: on an F5 the first run can hit a null
  // containerRef -- the pre-schema render has no container div -- and with
  // [isAttachment] alone it never re-ran; same hole as the auto-height effect
  // below, T267 refresh-fix.)
  useEffect(() => {
    if (!isAttachment || !containerRef.current) return;
    const ro = new ResizeObserver(entries => {
      setContainerH(entries[0]?.contentRect.height ?? 0);
    });
    ro.observe(containerRef.current);
    return () => ro.disconnect();
  }, [isAttachment, fieldMissing, restricted]);

  // SingleSelect "list" mode note (T267): the old dedicated isSelectList
  // reporter is gone -- a select is an isRest type, so restAuto covers it and
  // an explicit Fixed clamps the option list to the designer-set h with inner
  // scroll. The list-vs-dropdown RENDERING itself is SingleSelectControl's
  // selectMode prop (read straight from config below), never a height concern.
  // reportContentH: TRUE for every field in Auto (T267 -- all types default
  // Auto). The container swaps h-full -> h-auto, drops the flex-1/overflow
  // clamp, and the effect below reports content rows to the canvas
  // (onAutoHeight -> ctx.setHeightOverride); react-grid-layout reflows widgets
  // below; canvas dedups -> no loop. Fixed fields report nothing (and clear any
  // stale override) so the designer-set grid h stays authoritative.
  const reportContentH = longAuto || attAuto || chipAuto || restAuto;
  const autoHRef = useRef(onAutoHeight);
  useEffect(() => { autoHRef.current = onAutoHeight; });
  useEffect(() => {
    // When this field is NOT auto-growing (a long-text field in Fixed mode, or right
    // after the user toggles Auto -> Fixed), drop any height override it set earlier.
    // A stale override keeps owning the rendered cell height in InterfaceCanvas
    // (`heightOverrides[id] ?? w.h`): the box stays pinned tall AND a resize-to-shrink
    // looks like a no-op (the grid h the user drags is shadowed by the leftover
    // override, and mergeAndSave's keepH guard then discards the drag). Clearing it
    // (null falls through `?? w.h` and keepH's `!= null`) makes Fixed mean exactly the
    // grid h again. T267: every field type can report now, so every Fixed field clears.
    if (!reportContentH) { autoHRef.current?.(null); return; }
    if (!containerRef.current) return;
    const el = containerRef.current;
    const report = () => {
      const rows = Math.max(2, Math.ceil((el.scrollHeight + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1])));
      autoHRef.current?.(rows);
    };
    const ro = new ResizeObserver(report);
    ro.observe(el);
    report();
    return () => ro.disconnect();
    // T267 refresh-fix (clipped-after-F5, every field type): with the record
    // drawer restored on refresh, schemaMap resolves AFTER mount, so the first
    // render takes the `restricted` / `!field` early return WITHOUT the
    // container div. This effect's initial run then found
    // `containerRef.current === null` and bailed BEFORE attaching the
    // ResizeObserver -- and with [reportContentH] alone it never re-ran: no
    // report, no heightOverride, the tile stayed clipped at the saved grid h
    // until any Fixed<->Auto toggle re-ran the effect. fieldMissing/restricted
    // in the deps re-attach the observer to the REAL container the moment the
    // field arrives (or a View-As restriction flips back); the RO then covers
    // all later content growth exactly as before.
  }, [reportContentH, fieldMissing, restricted]);

  // T95: a Fixed-height long-text box reports whether it clips its content, so the
  // bottom fade + Expand affordance shows only when there is hidden text below.
  useEffect(() => {
    if (!longFixed || !longBoxRef.current) { setLongOverflow(false); return; }
    const el = longBoxRef.current;
    const measure = () => setLongOverflow(el.scrollHeight - el.clientHeight > 4);
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    measure();
    return () => ro.disconnect();
  }, [longFixed, displayVal]);

  // Single-click to edit: when the read value flips into edit mode (`active`),
  // focus the inline editor's input so the user can type immediately. Without
  // this, the first click only swaps the read box for the editor and a SECOND
  // click was needed to place the caret. SingleSelect / Link / Attachment edit
  // through their own controls (separate render branches) and are unaffected.
  useEffect(() => {
    if (!active) return;
    const wrap = activeWrapRef.current;
    if (!wrap) return;
    const el = wrap.querySelector('input, textarea, [contenteditable="true"]');
    if (!el) return;
    el.focus();
    // Put the caret at the end for text-like inputs (skip number/date spinners
    // where setSelectionRange throws; the try/catch is a final guard).
    try {
      if ((el.tagName === 'INPUT' || el.tagName === 'TEXTAREA')
          && typeof el.setSelectionRange === 'function'
          && !['number', 'date', 'datetime-local', 'time'].includes(el.type)) {
        const len = (el.value ?? '').length;
        el.setSelectionRange(len, len);
      }
    } catch { /* unsupported input type — focus alone is enough */ }
  }, [active]);

  // T2043: the label / description (i) popovers own their state in FieldInfoTip.
  // T1592: the link half's HOOKS live in useFieldLink -- they must run before the
  // early returns below (React #310), and the reasoning for that now sits with
  // them instead of in three comment blocks apologising for their position here.
  const { linkEditOk, linkCtxValues, cardsMode, linkFieldRaw: _linkFieldRaw, linkMini } =
    useFieldLink({ field, config, record, rowId, schemaMap, user, allowLinkEdit, onCommitField, tableId });

  // ── Hidden field => empty, layout-reserving slot (zero trace) ────────────────
  // Two paths converge on "this viewer must NOT see this field", and both render
  // NOTHING -- no "Restricted" badge, no label, no value (decision 2026-07):
  //   • real restricted role -> server strips it from /fields + /field-meta, so
  //     there is NO schemaMap entry and `field` is null;
  //   • owner previewing that role via View-As -> RecordLayoutEngine keeps a
  //     minimal `_restricted` stub (value already dropped) so the preview mirrors
  //     the real role byte-for-byte (WYSIWYG).
  // The widget placement still holds its grid cell, so the layout never reflows.
  // isOwnerRole() honours View-As (an owner previewing a role reads as non-owner
  // here), so an owner-in-preview also gets the blank slot -- exactly the WYSIWYG
  // we want. A GENUINELY-missing field keeps the "Field not found" diagnostic,
  // but only for a viewer who can fix it (real owner or the layout designer); a
  // restricted viewer just sees blank space, never a hint that a field was here.
  const canDiagnose = isOwnerRole(user) || isDesigner;
  if (restricted || (!field && (!canDiagnose || fieldsOnTheirWay(config, schemaMap)))) {
    return <div className="h-full" aria-hidden="true" />;
  }
  if (!field) {
    return (
      <div className="h-full flex items-center px-2 text-xs text-fg-muted italic">
        {config.fieldId ? t('recordField.notFound') : t('recordField.noneSelected')}
      </div>
    );
  }

  const isRO      = hasNoInlineEditor(field.uidt);
  // T112: GLOBAL per-field write allowlist (field_meta.editRoles) -- the field
  // stays visible but renders read-only for excluded roles. Two-layer model:
  // config.editable (local toggle) AND roleEditOk (global gate); the widget
  // toggle can only narrow, never widen. Server rejects blocked writes anyway.
  const roleEditOk = canEditByRoles(field?.editRoles, user);
  const canEdit   = !isRO && config.editable === true && roleEditOk && (isDesigner || canSeeByPerms(config.editablePerms, user)) && typeof onCommitField === 'function';   // T1367 local role axis (AND-ed, narrows only; contract in FieldWidgetDisplayCfg)
  const isLink    = field.uidt === 'Links' || field.uidt === 'LinkToAnotherRecord';
  // T51 S1b-3b: in the form runtime (allowLinkEdit set by RecordFormModal) the
  // picker emits [{id,label}] which the form maps to [id] server-side on submit;
  // record-detail does the same through RecordLayoutEngine. Same predicate as
  // `linkEditOk` (hoisted above the early returns for the linkCtxValues hook).
  // T909/T1242: linking and unlinking are separate affordances, read through the
  // shared reader so this widget and the `linked` one can no longer disagree
  // about an absent key (they did, in opposite directions). Absent = ALLOWED
  // here, because "editable" has always meant both on a field link widget; the
  // same two names on the `linked` view's typeConfig default to FALSE -- same
  // words, different container, deliberately opposite default.
  // T1366: ...and the per-operation ROLE gate the `linked` widget has had since
  // T1241 -- the toggle said "may anyone link here", never "may THIS role".
  // `isDesigner` passes; absent `<op>Perms` = no restriction. Presentation only:
  // _require_widget_op refuses the write, reading these keys off the flat config.
  const linkCanAdd    = linkEditOk && linkOpAllowed(config, 'allowLink')   && (isDesigner || canSeeByPerms(config.allowLinkPerms, user));
  const linkCanRemove = linkEditOk && linkOpAllowed(config, 'allowUnlink') && (isDesigner || canSeeByPerms(config.allowUnlinkPerms, user));
  // Either affordance keeps the editable chips box; neither falls through to the
  // read-only branch below.
  const canEditLink = linkCanAdd || linkCanRemove;
  const sizeCls   = FIELD_SIZE[config.size] ?? FIELD_SIZE.default;
  // T246: chip step-down table now shared with FieldDisplay's read-only chip
  // branches via CHIP_SIZE_STEP_DOWN (utils/textSizes) -- was a local literal
  // copy here that had drifted out of sync with (missing keys from) theirs.
  const chipSizeCls = CHIP_SIZE_STEP_DOWN[sizeCls.split(' ')[0]] ?? 'text-xs';
  const labelSizeCls = FIELD_LABEL_SIZE[config.headingSize] ?? FIELD_LABEL_SIZE.sm;
  const glyphPx   = GLYPH_SIZE[config.size] ?? GLYPH_SIZE.default;
  // Shared outer height of every SINGLE-LINE value control (select trigger,
  // editable/read-only text box, checkbox square, chip row). One number per value
  // size means a row of same-sized fields lines up top and bottom; without it the
  // four render branches below each carried their own padding and produced
  // 34/30/28/26px boxes side by side. Multi-line / auto-growing branches
  // (long text, attachments, wrapped chip sets) use it as a MINIMUM only.
  const ctrlMinH  = FIELD_CONTROL_MIN_H[config.size] ?? FIELD_CONTROL_MIN_H.default;
  // T253: link editing state shared by the chips box and the picker below.
  const linkMulti   = field.link_row_multiple_relationships !== false;
  const linkCurrent = isLink
    ? (Array.isArray(displayVal) ? displayVal : [])
        .map(r => ({ id: r.id, label: r.value ?? r.label ?? r.title ?? String(r.id) }))
    : [];
  // The full picker reports an OP ({action:'add'|'remove'|'replace'|...}); the
  // Linked-view widget turns those into a batched link write (batchBrLinks, via
  // hooks/useLinkBatch.js), but this widget must NOT -- it also runs in the
  // create-form runtime, where the host record has no id yet and there is no
  // row to link against. So we fold the op into the local [{id,label}] array
  // and hand it to onCommitField, exactly like the previous picker's onChange
  // did. The host (RecordLayoutEngine PATCHes, RecordFormModal submits) owns
  // persistence in both cases.
  const applyLinkOp = (op) => {
    let next;
    // T909: gate the OPERATION, not just the button that usually triggers it --
    // the picker can emit addMany/clearAll from its own UI. `replace` swaps the
    // single link for another, so it detaches one too unless the field is empty.
    if (['add', 'addMany', 'replace'].includes(op.action) && !linkCanAdd) return;
    if (['remove', 'clearAll'].includes(op.action) && !linkCanRemove) return;
    if (op.action === 'replace' && linkCurrent.length > 0 && !linkCanRemove) return;
    if      (op.action === 'add')      next = [...linkCurrent, { id: op.id, label: op.label ?? '' }];
    else if (op.action === 'remove')   next = linkCurrent.filter(l => l.id !== op.id);
    else if (op.action === 'replace')  next = [{ id: op.new, label: op.label ?? '' }];
    else if (op.action === 'addMany')  next = [...linkCurrent, ...(op.items ?? []).map(it => ({ id: it.id, label: it.label ?? '' }))];
    else if (op.action === 'clearAll') next = [];
    else return;
    pendingRef.current = next;
    onActivate?.();
    onCommitField?.(field.title, next);
  };
  // T923: ONE renderer for a single linked entry, used by BOTH the editable chips
  // box and the read-only branch, so the two cannot drift into different looks.
  // T1273: `onUnlink` (CARDS only) hands the detach affordance to MiniatureCard's
  // own overlay -- the same one Kanban/Gallery/Miniatures/ListView already pass --
  // instead of a sibling button standing next to the card. Read-only passes
  // nothing, so the card there renders exactly as before.
  const renderLinkEntry = (l, onUnlink) => (cardsMode
    ? <MiniatureCard def={linkMini.def} row={linkMini.rowsById[l.id] ?? null}
        schemaMap={linkMini.schemaMap} fallbackLabel={l.label} dense onUnlink={onUnlink} />
    : <Badge label={l.label} textCls={chipSizeCls} />);
  // T948: the per-instance picker filter is read SERVER-side from the config of
  // THIS placement, so the picker has to say which placement it is. The ids arrive
  // as props from the host that knows them (RecordLayoutEngine for record detail,
  // RecordFormModal for a create form) -- this widget only forwards them. Until
  // T948 it forwarded nothing, which is why the local layer was dead here on BOTH
  // surfaces while the backend had been reading it since T101-S6.
  // T1273: hoisted out of the JSX so the two placements of this affordance (inline
  // in the chip wrap / in the cards gutter) mount the SAME element, never a copy.
  const linkPickerEl = (linkCanAdd && (linkMulti || linkCurrent.length === 0)) ? (
    <LinkedRecordPicker
      currentLinks={linkCurrent}
      field={config.fieldId}
      brTableId={tableId}
      brFieldId={config.fieldId}
      linkTableId={field.link_row_table_id ?? null}
      miniatureConfig={config.linkMiniatureConfig ?? null}
      linkDisplayDefault={config.linkDisplay || 'list'}
      aiSuggest={config.aiSuggest === true}
      allowAddLinked={resolveAddLinked(field, config.addLinked, user)}   /* T2332: field default, narrowed by this placement */
      addLinkedFormId={field.addLinkedFormId ?? null}
      pageId={pageId}
      layoutId={layoutId}
      recordWidgetId={recordWidgetId}
      formId={formId}
      draft={nsDraft}
      parentRowId={rowId}
      ctxValues={linkCtxValues}
      multi={linkMulti}
      onSave={applyLinkOp}
      rowPx={22}
      triggerMode="button"
      addLabel={linkMulti ? t('recordField.linkRecords') : t('recordField.linkRecord')}
    />
  ) : null;
  const titleMode  = config.titleMode  ?? (config.labelHidden  === true ? 'off' : 'visible');
  const descMode   = config.descriptionMode ?? (config.helperHidden === true ? 'off' : 'visible');
  const showLabel  = titleMode === 'visible';
  const isLblTip   = titleMode === 'tooltip';
  // E18-S2: label priority: explicit config.title > config.label > global displayLabel from field_meta > field.title
  const labelTxt   = config.title?.trim() || config.label?.trim() || field.displayLabel?.trim() || field.title;
  const reqStar    = config.required ? <span className="text-red-500 ml-0.5" title={t('recordField.required')}>*</span> : null;
  const labelIcon  = config.titleIcon ?? null;
  const labelAlign = config.align ?? 'left'; // label stays left; valueAlign affects only value
  const valueAlign  = field.uidt === 'SingleSelect' ? 'left' : (config.valueAlign ?? 'left');
  const desc       = (config.description ?? config.helper ?? '').trim();
  const showDesc   = descMode === 'visible' && !!desc;
  const descTip    = descMode === 'tooltip' && !!desc;   // T2043: the mode the designer offered and the runtime dropped
  const descIcon   = config.descriptionIcon ?? null;
  const labelLayout = config.labelLayout ?? 'stacked';
  const isInline   = labelLayout === 'inline' && showLabel && !isAttachment;
  const hasLblRow  = showLabel || isLblTip || descTip;   // the row also carries a lone description (i)
  const rowJustify = { center: 'justify-center', right: 'justify-end' }[labelAlign] ?? 'justify-start';
  // T2043: the description sits DIRECTLY UNDER the title, above the value --
  // WidgetHeader's order (title, description, content). It used to render after
  // the value box, so it read as a footnote of the value instead of the field.
  const descEl = showDesc ? (
    <p className={"text-2xs text-fg-muted leading-snug whitespace-pre-wrap" + (isInline ? " pt-0.5" : " px-1" + (hasLblRow ? " mt-0.5" : ""))}>
      {descIcon && <IconDisplay iconName={descIcon} size={12} className="inline mr-1 opacity-70" />}
      {/* T269: inline markdown (bold/italic/link) — same renderer as WidgetHeader. */}
      <InlineMd value={desc} />
    </p>
  ) : null;
  const descTipEl = descTip ? (
    <FieldInfoTip label={t('recordField.fieldDescription')}>
      {descIcon && <IconDisplay iconName={descIcon} size={12} className="inline mr-1 opacity-70" />}
      <InlineMd value={desc} />
    </FieldInfoTip>
  ) : null;
  // Manual bottom gap (px) for tall fields -- lifts the white box bottom so it
  // can be lined up with neighbouring fields (configured per widget in setup).
  const bottomGap = (isTall && !attAuto) ? (Number(config.bottomGap) || 0) : 0;

  // Attachment-specific derived values
  const THUMB_SIZE_MAP = { xsmall: 40, default: 64, large: 128, xlarge: 256, xxlarge: 320 };
  const attDisplayMode = userMode ?? config.attachDisplayMode ?? 'thumbnails';
  const thumbH     = isAttachment ? (THUMB_SIZE_MAP[config.size] ?? 64) : 0;
  // Auto height always renders the wrapped thumbnail grid, so the measured
  // scrollHeight reflects every file and the cell grows to fit. Fixed keeps the
  // size-driven single-row vs. grid switch based on the designer-set cell height.
  const attMultiRow = isAttachment && (attAuto || containerH > thumbH * 1.5);
  const showSwitch = editing || !!config.attachUserSwitch;

  const commit = () => {
    const committedVal = draftRef.current;
    setActive(false);
    setDraft(null);
    draftRef.current = null;
    if (committedVal !== null && committedVal !== liveVal) {
      pendingRef.current = committedVal;
      onCommitField(field.title, committedVal);
    }
  };

  // T1962: the button (and its 1.5 s "copied" state) lives in HoverCopyButton.
  const handleCopy = () => {
    if (!field) return Promise.reject(new Error('no field'));
    return copyFieldToClipboard(field, displayVal);   // T1987: URL -> clickable link
  };

  return (
    <div ref={containerRef} {...flashHost(flashed, config.fieldId, lmb)} className={`relative group/copy ${reportContentH ? 'h-auto' : 'h-full'} ${isInline ? 'flex flex-row flex-wrap items-start gap-x-2' : 'flex flex-col'} px-2 py-1 overflow-hidden`} style={flashed ? { animation: 'edabloFlash 1.45s ease-out', borderRadius: 'calc(8px * var(--radius-factor, 1))' } : undefined}>
      {/* change-flash author: corner overlay (absolute) so it never competes with
          the title for inline width — parity with the table-cell flash badge. */}
      {flashed && lmb?.name && (
        <div className="absolute top-0.5 right-0.5 z-20 pointer-events-none"><FlashAuthor lmb={lmb} size={14} /></div>
      )}
      {/* T1175/T1963: same element as the grid cell -- AI mark, running pill, failure, Recompute. */}
      <AiFillOverlay tableId={tableId} rowId={rowId} colId={config.fieldId} aiFill={field?.aiFill === true} canEdit={canEdit}
        variant="field" revealOnGroupHover markTitle={t('recordField.aiComputed')} showMark={!(flashed && lmb?.name) && !editing} />
      {/* Copy-to-clipboard lives on the outer container (not the label row) so it
          always appears top-right on hover regardless of titleMode — including
          'off', where the label row below doesn't render at all. */}
      {!isAttachment && displayVal != null && displayVal !== '' && !(flashed && lmb?.name) && (   /* T2596: the initials stand here */
        <HoverCopyButton onCopy={handleCopy} />   /* T1962: shared with the Text widget */
      )}
      {/* Label row. visible mode: normal label. tooltip mode: in DESIGNER a faint
          italic hint (drag-handle z-20 stays on top so widget is still draggable);
          in LIVE a small ⓘ button that reveals the label in a click-popover —
          same pattern as WidgetHeader. Both modes render the row so the value
          position stays consistent regardless of titleMode. */}
      {/* T1274: the label LEADS and the value steps back -- label semibold on
          --fg, value on --fg-2 (10.9:1, still effortless). It read the other way
          round until now, so a paragraph value swallowed its own heading. */}
      {(hasLblRow || showDesc) && !isAttachment && (
        <div className={isInline ? "w-36 flex-shrink-0" : "mb-1.5"}>
          {hasLblRow && (
            <div className={"flex items-center" + (descTip ? " gap-1 " + rowJustify : "")}>
              {isLblTip ? (
                <FieldInfoTip label={labelTxt || t('recordField.fieldLabel')} popClassName="font-semibold">
                  {labelIcon && <IconDisplay iconName={labelIcon} size={12} className="inline mr-1 opacity-70" />}
                  {labelTxt}
                </FieldInfoTip>
              ) : showLabel ? (
                // With a description (i) beside it the label hugs its text, so the
                // (i) sits next to the words -- alignment moves to the row (rowJustify).
                <p className={(descTip ? "min-w-0 " : "w-full min-w-0 ") + labelSizeCls + " font-semibold truncate text-" + labelAlign + (isInline ? " pt-0.5" : " px-1")
                    + " text-fg"}>
                  {labelIcon && <IconDisplay iconName={labelIcon} size={12} className="inline mr-1 opacity-70" />}
                  {labelTxt || '\u00A0'}{reqStar}
                </p>
              ) : null}
              {descTipEl}
            </div>
          )}
          {descEl}
        </div>
      )}
      {isAttachment && (
        <div className={"flex items-center gap-1 flex-shrink-0" + (showDesc ? " mb-0.5" : " mb-1.5")} title={isLblTip ? labelTxt : undefined}>
          {/* T2043: with a description (i) the label hugs its text so the (i) sits
              beside the words; the spacer after it keeps the actions right. */}
          {showLabel ? (
            <p className={(descTip ? "min-w-0 " : "flex-1 min-w-0 ") + labelSizeCls + " font-semibold text-fg truncate text-" + labelAlign + " px-1"}>
              {labelIcon && <IconDisplay iconName={labelIcon} size={12} className="inline mr-1 opacity-70" />}
              {labelTxt}{reqStar}
            </p>
          ) : isLblTip ? (
            <p className={(descTip ? "min-w-0 " : "flex-1 min-w-0 ") + labelSizeCls + " font-medium truncate text-" + labelAlign
                + (isDesigner ? " text-fg-faint italic" : " invisible")}
               aria-hidden={!isDesigner ? 'true' : undefined}>
              {labelIcon && <IconDisplay iconName={labelIcon} size={12} className="inline mr-1 opacity-70" />}
              {labelTxt || '\u00A0'}
            </p>
          ) : null}
          {descTipEl}
          {(descTip || !(showLabel || isLblTip)) && <span className="flex-1" />}
          {/* z-21: raise action icons above the WidgetWrapper drag-handle overlay
               (position:absolute top-0, z-20) so they are clickable in designer
               edit mode. The label / spacer keeps default z-index so clicking
               the empty header area still initiates widget drag. */}
          <span className="flex items-center gap-1" style={{ position: 'relative', zIndex: 21 }}>
            {showSwitch && (
              <button
                onPointerDown={e => e.stopPropagation()}
                onMouseDown={e => e.stopPropagation()}
                onClick={e => { e.stopPropagation(); setUserMode(m => (m ?? config.attachDisplayMode ?? 'thumbnails') === 'list' ? 'thumbnails' : 'list'); }}
                title={attDisplayMode === 'list' ? t('recordField.switchToThumbnails') : t('recordField.switchToList')}
                className="flex-shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-accent hover:bg-accent-bg/30 transition-colors"
              >
                {attDisplayMode === 'list' ? <LayoutGrid size={12} /> : <LayoutList size={12} />}
              </button>
            )}
            {canEdit && (
              <button
                onPointerDown={e => e.stopPropagation()}
                onMouseDown={e => e.stopPropagation()}
                onClick={e => { e.stopPropagation(); editorRef.current?.triggerUpload(); }}
                title="Upload files"
                className="flex-shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-accent hover:bg-accent-bg/30 transition-colors"
              >
                <Paperclip size={12} />
              </button>
            )}
            {config.attachAllowExpand !== false && (
              <button
                onPointerDown={e => e.stopPropagation()}
                onMouseDown={e => e.stopPropagation()}
                onClick={e => { e.stopPropagation(); setShowModal(true); }}
                title="Expand"
                className="flex-shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-accent hover:bg-accent-bg/30 transition-colors"
              >
                <Maximize2 size={12} />
              </button>
            )}
          </span>
        </div>
      )}
      {isAttachment && descEl && <div className="mb-1.5 flex-shrink-0">{descEl}</div>}
      <div
        style={bottomGap ? { marginBottom: bottomGap } : undefined}
        className={`${isAttachment ? "" : sizeCls + " "}text-fg-2 min-h-0 ${reportContentH ? "" : "flex-1"} ${isAttachment ? (attAuto ? "" : "overflow-hidden") : isHeightText ? (longFixed ? "overflow-hidden relative" : "") : isChips ? (chipFixed ? "overflow-auto" : "") : restAuto ? "" : (noScroll ? "overflow-hidden" : "overflow-auto")} text-${valueAlign}${isInline ? ' min-w-0' : ''}${isAttachment && canEdit ? ' rounded-lg border border-line bg-surface' : ''}`}
      >
        {isAttachment ? (
          canEdit ? (
            <AttachmentEditorInline
              ref={editorRef}
              grow={attAuto}
              emptyMinH={ctrlMinH}
              files={Array.isArray(displayVal) ? displayVal : []}
              onFilesChange={v => { pendingRef.current = v; onActivate?.(); onCommitField?.(field.title, v); }}
              displayMode={attDisplayMode}
              thumbPx={thumbH}
              showFileName={!!config.attachShowFileName}
              valueAlign={valueAlign} uploadCtx={{ /* T1556 */ tableId, field: field.title, pageId, widgetId: recordWidgetId }} limits={displayField ?? field}
            />
          ) : (
            <AttachmentCell
              files={Array.isArray(displayVal) ? displayVal : []}
              rowPx={thumbH + 8}
              displayMode={attDisplayMode}
              multiRow={attMultiRow}
              grow={attAuto}
              emptyMinH={ctrlMinH}
              thumbPx={thumbH}
              showFileName={!!config.attachShowFileName}
              valueAlign={valueAlign}
              readOnly
            />
          )
        ) : field.uidt === 'SingleSelect' ? (
          <SingleSelectControl
            field={field}
            value={displayVal}
            editable={canEdit}
            allowAddOptions={selectAddOk}
            selectStyle={config.selectStyle ?? 'chip'}
            selectMode={config.selectMode ?? 'dropdown'}
            textCls={sizeCls}
            minH={ctrlMinH} {...stageProps(field, record, user, t)}
            onChange={v => { pendingRef.current = v; onActivate?.(); onCommitField?.(field.title, v); }}
          />
        ) : field.uidt === 'MultiSelect' && (canEdit || config.selectMode === 'list' || config.selectMode === 'chips' || config.valueLayout === 'stacked') ? (
          // T2031: list / toggle chips / stacked dropdown; each click commits like the
          // SingleSelect branch above -- no click-to-activate editor. T2037: an EDITABLE plain
          // dropdown too -- via the activate editor below, pressing an option in the portaled
          // list blurred the frame -> commit -> setActive(false) -> list gone before the click.
          // Read-only inline dropdown keeps FieldValue below.
          <MultiSelectControl
            field={field}
            value={displayVal}
            editable={canEdit}
            allowAddOptions={selectAddOk}
            selectMode={config.selectMode ?? 'dropdown'}
            valueLayout={config.valueLayout ?? 'inline'}
            textCls={sizeCls}
            onChange={v => { pendingRef.current = v; onActivate?.(); onCommitField?.(field.title, v); }}
          />
        ) : canEditLink ? (
          // T253: the chips box stays OURS. The full picker's default trigger is a
          // TABLE CELL (fixed rowPx, single-line chip stack) and would not match
          // the record-detail field box, so we render chips + unlink here and
          // mount the picker in triggerMode="button" as the link affordance --
          // the same shape LinkedViewWidget uses in its header. Box metrics are
          // FIELD_CONTROL_MIN_H / px-1.5 py-1, identical to the read-only branch
          // below, so flipping editability changes only the fill and affordances.
          //
          // T1273: in CARDS mode the box is two columns -- the card stack, plus a
          // fixed 20px affordance gutter carrying the link button at its BOTTOM
          // edge. The button used to sit on a row of its OWN under the cards, so a
          // field stood ~23px taller merely because linking was ALLOWED (a
          // single-link field that already holds its link renders no button at
          // all) -- two neighbouring Links fields differed in height for a reason
          // invisible to the user. Bottom, not top: "add another" reads as
          // appending below, and at the top this button would stand 20px from the
          // first card's unlink overlay, neither icon obviously the one you want.
          // Chips are untouched -- there both affordances flow in the same wrap.
          <div className="flex items-stretch gap-1 px-1.5 py-1 border border-line rounded-lg bg-surface"
            style={{ minHeight: ctrlMinH }}>
            {/* T923: cards stack vertically -- a 64px MiniatureCard does not wrap into
                a chip row, and stretching it full width is what makes the photo and
                the text slots line up down the column. Chips keep wrapping inline. */}
            <div className={cardsMode ? "flex-1 min-w-0 flex flex-col gap-1" : "flex-1 min-w-0 flex flex-wrap gap-1 items-center"}>
              {linkCurrent.map(l => (cardsMode
                ? <div key={l.id} className="w-full">
                    {renderLinkEntry(l, linkCanRemove ? () => applyLinkOp({ action: 'remove', id: l.id }) : undefined)}
                  </div>
                : <span key={l.id} className="inline-flex items-center gap-1">
                    {renderLinkEntry(l)}
                    {linkCanRemove && (
                      <button onClick={() => applyLinkOp({ action: 'remove', id: l.id })}
                        className="shrink-0 text-fg-faint hover:text-danger" title="Unlink record">
                        <Link2Off size={12} strokeWidth={2} />
                      </button>
                    )}
                  </span>))}
            </div>
            {/* T2333: same right gutter in chips and cards; chips mount it only when a button exists. */}
            {(cardsMode || linkPickerEl) && <div className="w-5 shrink-0 flex flex-col justify-end items-center">{linkPickerEl}</div>}
          </div>
        ) : isLink ? (
          // Read-only link (the editable case is canEditLink above). Render the
          // SAME chip (FieldValue -> Badge) AND the SAME box metrics as the picker
          // (FIELD_CONTROL_MIN_H / px-1.5 py-1, transparent border) so flipping
          // editability changes only the fill/affordances, never the chip look or
          // field height.
          // Transparent box = no white fill / frame; chip matches the select chips.
          <div className={(cardsMode ? "flex items-stretch gap-1" : "flex flex-wrap items-center gap-1") + " px-1.5 py-1 border border-transparent"} style={{ minHeight: ctrlMinH }}>
            {/* T923: read-only links render through the SAME renderLinkEntry as the
                editable box, so switching editability changes affordances only --
                the long-standing rule for this field, now upheld for cards too. */}
            {cardsMode
              ? <>
                  <div className="flex-1 min-w-0 flex flex-col gap-1">
                    {linkCurrent.map(l => <span key={l.id} className="block">{renderLinkEntry(l)}</span>)}
                  </div>
                  {/* T1273: the gutter is RESERVED here too, empty. Without it the
                      card would be 20px WIDER read-only than editable, and the rule
                      above ("flipping editability changes affordances only") would
                      hold for height while quietly breaking for width -- enough to
                      truncate a card line in one mode and not the other. */}
                  <div className="w-5 shrink-0" aria-hidden="true" />
                </>
              : <FieldValue field={displayField} value={displayVal} textCls={sizeCls} glyphPx={glyphPx} emptyDash={false} />}
          </div>
        ) : (field.uidt === 'FormulaButton' || field.uidt === 'Button') ? (
          // Not editable = greyed, non-clickable (parity with the table cell + FieldValue, T112).
          // A Baserow button (T2733) holds no value, so its "Editable" switch does not count.
          // NO white frame / fill box (the maintainer 2026-07-05): a button is its own
          // affordance, so the wrapper stays transparent. Bypasses the generic editable-box
          // -> FieldEditor branch below (which would swap in a nonsensical text input).
          <div className="px-1 py-0.5 border border-transparent">
            <FieldValue field={displayField} value={displayVal} textCls={sizeCls} glyphPx={glyphPx} valueAlign={valueAlign} emptyDash={false}
              buttonDisabled={field.uidt === 'Button' ? !(roleEditOk && (isDesigner || canSeeByPerms(config.editablePerms, user))) : !canEdit}
              rowRef={tableId != null ? { ...readCtx, tableId, rowId: rowId ?? record?.id } : null} />
          </div>
        ) : field.uidt === 'Checkbox' ? (
          // Checkbox -- editable AND read-only both handled here so the two render
          // at the EXACT same position and differ ONLY by the frame (the maintainer 2026-07-05).
          // The glyph is already a glyphPx square (FieldValue). Outer wrapper owns the
          // position (valueAlign justify); the inner span is a small rounded-lg SQUARE
          // hugging just the glyph -- NOT a field-wide rectangle.
          // The wrapper is deliberately NOT h-full: with h-full the checkbox was the
          // only control centred over the WHOLE cell, so in a row of S-sized fields it
          // sat several px below its neighbours' boxes. It now starts at the top of the
          // value area like every other control, and the square is FIELD_CONTROL_MIN_H
          // tall/wide so its frame matches the neighbouring boxes exactly.
          // Editable = visible border + surface fill + pointer (single click toggles in
          // place, like the table cell). Read-only = a transparent border of identical
          // size, so the glyph never shifts a pixel between the two states. A role-locked
          // checkbox (config.editable true but roleEditOk false -> canEdit false) falls here too, read-only.
          <div className={`flex items-center ${valueAlign === 'center' ? 'justify-center' : valueAlign === 'right' ? 'justify-end' : 'justify-start'}`} style={{ minHeight: ctrlMinH }}>
            <span
              onMouseDown={canEdit ? e => e.stopPropagation() : undefined}
              onClick={canEdit ? (e) => { e.stopPropagation(); pendingRef.current = !displayVal; onActivate?.(); onCommitField?.(field.title, !displayVal); } : undefined}
              style={{ minHeight: ctrlMinH, minWidth: ctrlMinH }}
              className={`inline-flex items-center justify-center rounded-lg p-1 border ${canEdit ? 'border-line bg-surface cursor-pointer' : 'border-transparent'}`}
              title={canEdit ? 'Click to toggle' : undefined}
            >
              <FieldValue field={displayField} value={displayVal} checkboxStyle={displayField?.checkboxStyle} ratingStyle={displayField?.ratingStyle} textCls={sizeCls} glyphPx={glyphPx} valueAlign={valueAlign} />
            </span>
          </div>
        ) : canEdit && isChecklistField(displayField) ? (<ChecklistBox key={rowId ?? record?.id} value={displayVal} textCls={sizeCls} minH={ctrlMinH} fixed={longFixed} onCommit={v => { pendingRef.current = v; onActivate?.(); onCommitField?.(field.title, v); }} />
        ) : canEdit && field.uidt === 'Rating' ? (<RatingBox field={displayField} value={displayVal} glyphPx={glyphPx} minH={ctrlMinH} align={valueAlign} onCommit={v => { pendingRef.current = v; onActivate?.(); onCommitField?.(field.title, v); }} />
        ) : canEdit && active ? (
          <div
            ref={activeWrapRef}
            onMouseDown={e => e.stopPropagation()}
            onClick={(e) => { e.stopPropagation(); onActivate?.(); }}
            onBlur={(e) => { if (e.currentTarget.contains(e.relatedTarget)) return; if (e.relatedTarget?.closest?.('[data-dropdown-keep]')) return;
              // T2030/T2330: focus moving INTO the Location editor's portal, or a blur bubbling OUT of it, is not leaving the field -- the editor commits/asks itself (a blank-page click unmounted it, typed address lost).
              if (displayField?.location && (e.relatedTarget?.closest?.('[data-portal]') || e.target?.closest?.('[data-portal]'))) return;
              commit(); }}
            onKeyDown={(e) => { if (e.key === 'Enter' && field.uidt !== 'LongText') { e.preventDefault(); commit(); } }}
            style={{ minHeight: ctrlMinH }}
            className={`rounded-lg px-1 py-1 border border-line bg-surface text-${valueAlign}${longFixed ? ' h-full flex flex-col' : longAuto ? ' flex flex-col' : ''}`}
          >
            <FieldEditor field={displayField} value={draft ?? liveVal} onChange={(v) => { draftRef.current = v; setDraft(v); }}
              onCommit={(v) => { const nv = (v === '' || v == null) ? null : v; pendingRef.current = nv; onActivate?.(); onCommitField?.(field.title, nv); draftRef.current = null; setActive(false); setDraft(null); }}
              checkboxStyle={field?.checkboxStyle} textCls={sizeCls} glyphPx={glyphPx} allowAddOptions={selectAddOk} naked autoOpen uploadCtx={{ /* T1556 */ tableId, field: displayField?.title ?? field.title, pageId, widgetId: recordWidgetId }} />
          </div>
        ) : config.editable === true && roleEditOk && !isRO && (isDesigner || canSeeByPerms(config.editablePerms, user)) ? (
          // T1364 `!isRO` + T2213 editablePerms (T1367): the frame follows canEdit's role
          // gates, or a computed field / a viewer outside editablePerms sees an input box
          // with a dead click. Role-blocked case one branch down: no frame.
          <div
            onMouseDown={canEdit ? e => e.stopPropagation() : undefined}
            onClick={canEdit ? (e) => { e.stopPropagation(); onActivate?.(); setDraft(displayVal); draftRef.current = displayVal; setActive(true); } : undefined}
            ref={longFixed ? longBoxRef : undefined}
            style={{ minHeight: ctrlMinH }}
            className={`rounded-lg px-1 py-1 border border-line bg-surface${canEdit ? ' cursor-text' : ''}${longFixed ? ' h-full overflow-auto flex flex-col' : longAuto ? ' flex flex-col' : ''}`}
            title={canEdit && !(flashed && lmb?.name) ? t('chrome.clickToEdit') : undefined}
          >
            <FieldValue field={displayField} value={displayVal} checkboxStyle={displayField?.checkboxStyle} ratingStyle={displayField?.ratingStyle} textCls={sizeCls} glyphPx={glyphPx} fitWidth valueAlign={valueAlign} emptyDash={false} />
          </div>
        ) : (
          <div ref={longFixed ? longBoxRef : undefined} style={{ minHeight: ctrlMinH }} className={"px-1 py-1 border border-transparent" + (longFixed ? " h-full overflow-auto" : "")}>
            <FieldValue field={displayField} value={displayVal} checkboxStyle={displayField?.checkboxStyle} ratingStyle={displayField?.ratingStyle} textCls={sizeCls} glyphPx={glyphPx} fitWidth valueAlign={valueAlign} emptyDash={false} />
          </div>
        )}
        {longFixed && longOverflow && (
          <>
            <div className="pointer-events-none absolute inset-x-0 bottom-0 h-7 bg-gradient-to-t from-surface to-transparent" aria-hidden="true" />
            <button
              onPointerDown={e => e.stopPropagation()}
              onMouseDown={e => e.stopPropagation()}
              onClick={e => { e.stopPropagation(); setShowModal(true); }}
              title="Expand"
              className="absolute bottom-1 right-1 z-10 flex items-center gap-0.5 px-1 py-0.5 rounded-lg bg-surface/90 border border-line shadow-sm text-fg-faint hover:text-accent transition-colors"
            >
              <span className="text-2xs leading-none -mt-0.5">…</span>
              <Maximize2 size={12} />
            </button>
          </>
        )}
      </div>
      {fieldError && (
        <p className={`text-2xs text-red-500 mt-1 leading-snug${isInline ? ' w-full' : ''}`}>{fieldError}</p>
      )}
      {isAttachment && showModal && portal(
        <AttachmentModal
          files={Array.isArray(displayVal) ? displayVal : []}
          title={labelTxt}
          readOnly={!canEdit} limits={displayField ?? field}
          onClose={() => setShowModal(false)}
          onFilesChange={canEdit ? v => { pendingRef.current = v; onActivate?.(); onCommitField?.(field.title, v); } : undefined}
        />,
        document.body
      )}
      {isHeightText && showModal && (
        <LongTextModal field={field} value={displayVal} title={labelTxt} onClose={() => setShowModal(false)} />
      )}
    </div>
  );
}
