// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FieldEditorModal.jsx — E12 S1: create / edit / delete a Baserow field
// Opened from RawDataPage "+ Add field" (create) and the column settings
// popover's "Edit field" (T1607: it used to say HeaderMenu, which stopped
// opening in efbd071b and is deleted)
// (edit; F3 absorbed into E12 S1). All writes go through /api/raw/.../fields —
// Baserow REST behind the admin JWT; Baserow is the validator, its 400 surfaces
// here as a readable inline error (HTTP 422). On success the modal dispatches
// `edablo:schema-changed {tableId}`: RawDataPage rebuilds its synthetic envelope
// and TableGrid re-runs loadBrData — no refresh prop plumbing needed.
// Delete (D3=A): owner-only, 2-step type-the-field-name confirm, NO undo —
// the data loss is stated explicitly. Server snapshots the field into
// panel.schema_audit before deleting.
//
// T81-S0: split into an orchestrator + components/fieldEditor/* modules.
// ALL state, effects and the save pipeline stay here (single source of truth);
// the per-type option panels, meta sections, type picker, default-value editor
// and the pure field_meta builders moved out. Every child self-gates on `type`
// and returns null when it does not apply, so they mount unconditionally and
// the hook order stays stable (React #310).
import { useState, useEffect, useRef } from 'react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import { useAuth } from '../context/AuthContext';
import { apiPost, apiDelete } from '../api/client';
import { registerFieldDeleteUndo } from '../state/schemaUndo';
import { undoStore } from '../state/undoStore';   // T1045 S4: toast Undo == Ctrl+Z   // T1045: delete is undoable
import { fieldEditorOpened, fieldEditorClosed } from '../state/schemaSaveStatus';   // T194: open-editor guard
import Spinner from './Spinner';
import { DEFAULT_NUMBER_SEPARATOR } from '../utils/numberFormat';
import SaveImpactWarning from './fieldEditor/SaveImpactWarning';
import { ACCENT, Z } from '../constants';
import { X } from 'lucide-react';
import {
  LOCKED_TYPES, _SELECT_CONVERTIBLE_LOCKED, _COMPUTED_RESULT_SRC,
  ROLLUP_FUNCTIONS, allowedRollupFns, _filterHasConditions,
  _PRESERVABLE_SELECT_SRC, _RELATIONAL_SELECT_SRC, lblCls, inputCls, ORIG_DEFAULTS } from './fieldEditor/catalog';
import TypePickerControl from './fieldEditor/TypePickerControl';
import {
  NumberOptions, FormulaNumberOptions, FormulaDateOptions, FormulaSelectOptions, RatingOptions, BooleanOptions, LongTextOptions, DurationOptions,
  DateOptions, SelectOptionsEditor, LinkRowOptions, SortAlphaOption, VirtualTypeOptions, FileOptions,
  CollaboratorsOptions, RelationalConvertNotice, SelectToLinkNotice, ConversionCheckNotice,
} from './fieldEditor/optionsPanels';
import ComputedPanel from './fieldEditor/ComputedPanel';
import useRollupAgg from './fieldEditor/useRollupAgg';
import FormulaPanel from './fieldEditor/FormulaPanel';
import DefaultValueSection from './fieldEditor/DefaultValueSection';
import {
  ConstraintsSection, ProgressBarSection, LinkedAddSection, SelectAddSection, WebhookButtonSection, PickerFilterSection, PanelDisplaySection,
} from './fieldEditor/MetaSections';
import AiFillSection from './fieldEditor/AiFillSection';
import DangerZone from './fieldEditor/DangerZone';
import DependenciesLink from './fieldEditor/DependenciesLink';
import useRawAccess from '../hooks/useRawAccess';
import useFieldPrefill from './fieldEditor/useFieldPrefill';
import useFieldEditorLoaders from './fieldEditor/useFieldEditorLoaders';
import useFieldSave from './fieldEditor/useFieldSave';
import useFileSizeCfg from './fieldEditor/useFileSizeCfg';
import startPointerDrag from '../utils/pointerDrag';

// ── Main modal ──────────────────────────────────────────────────
export default function FieldEditorModal({ tableId, fieldId = null, onClose, onSaved = null, initialDelete = false }) {
  const isEdit = fieldId != null;
  const { user } = useAuth();
  // T1629 (the maintainer, 2026-09-12): PARITY with the server. T1151 moved field delete
  // onto the schema-edit capability; this gate stayed at owner for three weeks
  // and the comment defending it had stopped being true. Trash is not the gate.
  const { canEdit: canDelete } = useRawAccess(user);
  const canRoleAccess = user?.role === 'owner';   // E18-S3: security property — owner only (PUT is owner-gated server-side)
  const [loading, setLoading] = useState(isEdit);
  const [field,   setField]   = useState(null);   // original Baserow REST object (edit)
  const [error,   setError]   = useState(null);
  const [saving,  setSaving]  = useState(false);
  // T68 S6 / T2475: what the save would break or empty (saveImpact.js)
  // from /api/config/integrity/impact; non-null renders the amber gate panel.
  const [impactWarn, setImpactWarn] = useState(null);

  const [name,        setName]        = useState('');
  const [description, setDescription] = useState('');
  const [type,        setType]        = useState('text');
  // T1480: ONE snapshot instead of twenty-nine states. Every one of these was
  // written in a single place (the prefill effect, as the field loads) and read
  // in a single place (change detection in useFieldSave) -- they were never
  // independent, only declared that way, and each one also cost a setter in the
  // surface this component hands to useFieldPrefill. Twenty-nine setState calls
  // in one effect become one, which is fewer renders as well as fewer names.
  const [orig, setOrig] = useState(ORIG_DEFAULTS);

  // Type-specific options (defaults; hydrate() overwrites the relevant ones)
  const [numDecimals,     setNumDecimals]     = useState(0);
  const [numNegative,     setNumNegative]     = useState(true);
  const [ratingMax,       setRatingMax]       = useState(5);
  const [richText,        setRichText]        = useState(false);
  const [dateFormat,      setDateFormat]      = useState('EU');
  const [dateIncludeTime, setDateIncludeTime] = useState(false);
  const [dateTimeFormat,  setDateTimeFormat]  = useState('24');
  const [durationFormat,  setDurationFormat]  = useState('h:mm');
  const [options,         setOptions]         = useState([]);   // [{_key, id?, value, color}]
  const [linkTableId,     setLinkTableId]     = useState(null);
  const [formula,         setFormula]         = useState('');   // type === 'formula' (E12 S2)

  // S2b — computed relation fields (count / rollup / lookup)
  const [throughFieldId, setThroughFieldId] = useState(null);  // link_row field in THIS table to walk
  const [targetFieldId, setTargetFieldId] = useState(null);  // rollup/lookup: field in the linked table
  const { rollupFn, setRollupFn, joinCfg, setJoinCfg } = useRollupAgg();   // aggregation preset; T709: separator + order
  const [recomputeTouched, setRecomputeTouched] = useState(false); // T7-S1: user changed a computed field's source in edit -> warn it recomputes

  // T9 — conditional rollup/count. NO new field type: a rollup/count with a
  // filter is implemented as a generated Baserow Formula field (sidecar entry),
  // and reverts to native when the filter is cleared. crFilter is the shared
  // FilterControl tree (groups + AI assist). isCondRollup = this edited formula
  // field is currently a conditional rollup (reconstructed into the rollup/count
  // editor on open).
  const [isCondRollup, setIsCondRollup] = useState(false);
  const [crRollupId,   setCrRollupId]   = useState(null);   // sidecar entry id (edit)
  const [crFilter,     setCrFilter]     = useState(null);   // FilterControl tree (null -> empty)
  const [crBroken,     setCrBroken]     = useState(null);   // {missingFields:[...]} | null
  const [aggFormula,   setAggFormula]   = useState('');     // rollup free-form aggregation (`values` placeholder); '' = use preset agg
  const [aggAdvanced,  setAggAdvanced]  = useState(false);  // reveal the free-form aggregation editor
  const [aggAiOpen,    setAggAiOpen]    = useState(false);  // T9: AI assist for the aggregation formula
  const [aggAiDesc,    setAggAiDesc]    = useState('');
  const [aggAiBusy,    setAggAiBusy]    = useState(false);
  const [aggAiNote,    setAggAiNote]    = useState('');

  // S1b — extra type-specific options (Baserow option parity)
  const [numSeparator,      setNumSeparator]      = useState(isEdit ? '' : DEFAULT_NUMBER_SEPARATOR);   // T2660: only a NEW field; a text column turned into numbers is often codes or years
  const [numPrefix,         setNumPrefix]          = useState('');            // number prefix (e.g. $)
  const [numSuffix,         setNumSuffix]          = useState('');            // number suffix (e.g. %)
  const [,                  setRatingColor]        = useState('dark-orange'); // rating field colour (legacy — native style ignored by panel renderer)
  const [,                  setRatingStyle]        = useState('star');        // rating icon style (legacy — native style ignored by panel renderer)
  const [dateForceTimezone, setDateForceTimezone]  = useState('');            // forced tz ('' = server default)
  const [dateShowTzinfo,    setDateShowTzinfo]     = useState(false);         // show tz label in cell
  const [linkViewId,        setLinkViewId]         = useState(null);          // limit link_row to view
  const [linkFilter,        setLinkFilter]         = useState(null);          // T101: GLOBAL picker filter (FilterControl tree; null=none)
  const [allowAddNew,       setAllowAddNew]        = useState(false);         // T101: GLOBAL "+New record from picker"
  const [addNewFormId,      setAddNewFormId]       = useState('');            // T101: which form for +New ('' = default)
  const [linkMulti,         setLinkMulti]          = useState(true);          // link_row_multiple_relationships (true=many, false=single)
  const [notifyOnAdd,       setNotifyOnAdd]        = useState(true);          // collaborators notify toggle
  const [allowAddOpts,      setAllowAddOpts]       = useState(false);         // T101-S2: GLOBAL select "+New value from picker"
  const [addRoles,          setAddRoles]           = useState([]);            // T101-S2: role slots allowed to use +New (select OR link); []=everyone

  // T11 — default values per field type
  const [textDefault,    setTextDefault]    = useState('');   // text/email/url/phone
  const [numDefault,     setNumDefault]     = useState('');   // number (string; Number() at save)
  const [boolDefault,    setBoolDefault]    = useState(false);// boolean
  // T52: date default is a 3-way radio (today = native T11 toggle / specific =
  // panel-side field_meta date / none). Replaces the old boolean "use now" check.
  const [dateDefaultMode, setDateDefaultMode] = useState('none'); // 'today' | 'specific' | 'none'
  const [dvDate,     setDvDate]     = useState('');   // date: specific ISO 'YYYY-MM-DD' ('' = none)
  const [ssDefault,      setSsDefault]      = useState(null); // single_select: option id or null
  const [msDefault,      setMsDefault]      = useState([]);   // multiple_select: [id,...]


  // Formula AI assist (E12 S2): describe-in-words -> Baserow formula. Nothing
  // is written; the result fills the textarea, Baserow validates on save.
  const [aiOpen, setAiOpen] = useState(false);
  const [aiDesc, setAiDesc] = useState('');
  const [aiBusy, setAiBusy] = useState(false);
  const [aiNote, setAiNote] = useState('');   // model's one-line explanation
  const [aiErr,  setAiErr]  = useState('');
  const [aiPrev, setAiPrev] = useState(null);   // formula before the last AI change (for Undo)
  const [explainBusy, setExplainBusy] = useState(false);
  const [explainText, setExplainText] = useState('');   // S4: plain-language explanation

  const runExplain = async () => {
    if (!formula.trim() || explainBusy) return;
    setExplainBusy(true);
    setExplainText('');
    try {
      const r = await apiPost('/api/ai/formula-explain', { tableId, formula });
      setExplainText(r?.explanation || 'No explanation returned.');
    } catch (e) {
      setExplainText('Could not explain the formula — ' + (e?.message || 'try again'));
    } finally {
      setExplainBusy(false);
    }
  };

  // Destructive delete (D3): 2-step type-the-name confirm, no undo.
  // initialDelete=true ("Delete field…" entry point) opens the modal with the
  // confirm zone already expanded — name still has to be typed.
  const [confirmOpen, setConfirmOpen] = useState(!!initialDelete);
  const [, setConfirmText] = useState('');
  const [deleting,    setDeleting]    = useState(false);

  // Auto-scroll the body to the delete confirmation when it opens — it sits at the
  // very bottom of the scroll area and was previously hidden below the fold, forcing
  // a manual scroll. A second pass (after a short delay) accounts for
  // DeleteImpactSummary loading async and growing the block.
  const bodyScrollRef = useRef(null);
  // T194: signal an open field editor so RawDataPage defers the schema-changed
  // grid remount (which would otherwise destroy THIS modal) until it closes.
  useEffect(() => { fieldEditorOpened(); return () => fieldEditorClosed(); }, []);
  useEffect(() => {
    if (!confirmOpen) return;
    const scrollDown = () => {
      const el = bodyScrollRef.current;
      if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    };
    const raf = requestAnimationFrame(scrollDown);
    const t = setTimeout(scrollDown, 220);
    return () => { cancelAnimationFrame(raf); clearTimeout(t); };
  }, [confirmOpen]);

  // E18-S2: panel-side display properties (field_meta overlay). Edit only.
  // origXxx: values loaded from server — used to detect changes before PUT.
  const [displayLabel,      setDisplayLabel]      = useState('');
  // T22: per link_row field, which TARGET-table field is the chip / picker label
  // ('' = related table's primary). field_meta.displayFieldId; edit + create.
  const [displayFieldId,     setDisplayFieldId]     = useState('');
  const [linkText,          setLinkText]          = useState('');
  const [displayAsUrl,      setDisplayAsUrl]      = useState(false);   // T175
  // E18-S3: global field role-access (field_meta.roleAccess). null = everyone.
  const [roleAccess,        setRoleAccess]        = useState(null);
  // T112: global field WRITE allowlist (field_meta.editRoles). null = everyone
  // may edit; non-empty = only listed roles (owner always). The field stays
  // visible (roleAccess governs visibility) but is read-only for excluded roles.
  const [editRoles,         setEditRoles]         = useState(null);
  // Silent webhook (formula-button only): field_meta.webhookSilent. When true, a
  // click fires the button URL in the background instead of opening a new tab.
  const [webhookSilent,     setWebhookSilent]     = useState(false);
  // T24: per-field AI fill config (field_meta.ai_fill). Owner-only UI; persisted
  // even when disabled if a prompt/source survives (keeps setup for next time).
  const [aiEnabled,       setAiEnabled]       = useState(false);
  const [aiModel,         setAiModel]         = useState('');   // '' = default (sonnet) | haiku | opus
  const [aiSourceKind,    setAiSourceKind]    = useState('attachment'); // 'attachment' | 'fields'
  const [aiSourceFieldId, setAiSourceFieldId] = useState('');           // file field 'field_XXXX' (attachment kind)
  const [aiPrompt,        setAiPrompt]        = useState('');
  const [aiRecompute,     setAiRecompute]     = useState(false);
  const aiEditorRef = useRef(null);                                       // T24: imperative caret-insert into the instruction editor
  // E18-S4: panel-side constraints (field_meta). range = numeric min/max (number
  // fields), unique / required = booleans (no native Baserow column for either).
  const [rangeMin,     setRangeMin]     = useState('');     // '' = no bound
  const [rangeMax,     setRangeMax]     = useState('');
  const [uniqueCstr,   setUniqueCstr]   = useState(false);
  const [requiredCstr, setRequiredCstr] = useState(false);
  // E18-S9: global checkbox / rating glyph style (field_meta {icon,color}, null = default).
  // The glyph is a field property rendered everywhere (grid, record detail, cards,
  // Raw Data); native Baserow rating style/color are ignored by the panel renderer.
  const [cbStyle,      setCbStyle]      = useState(null);   // boolean (checkbox) glyph
  const [ratStyle,     setRatStyle]     = useState(null);   // rating glyph (icon + color)
  // T981: formula TEXT result displayed as a select chip (field_meta.selectStyle).
  // selOptions carries an editor-only _key for stable React identity; the persisted
  // shape is {options:[{value,color}], fallback}. '' fallback == show the raw text.
  const [selOptions,      setSelOptions]      = useState([]);
  const [selFallback,     setSelFallback]     = useState('');
  // E18-S10 / T829 / T2266: field_meta flags in ONE state -- sortAlphabetically (multi-value content
  // sorted wherever the field appears), location (virtual type on text/long_text), dateAllowance ('' = any date).
  const [metaFlags, setMetaFlags] = useState({ sortAlpha: false, locFlag: false, checklistFlag: false, dateAllowance: '' });
  const { sortAlpha, locFlag, checklistFlag, dateAllowance } = metaFlags;
  const _setFlag = k => v => setMetaFlags(m => ({ ...m, [k]: v }));
  const setSortAlpha = _setFlag('sortAlpha'), setLocFlag = _setFlag('locFlag'), setChecklistFlag = _setFlag('checklistFlag'), setDateAllowance = _setFlag('dateAllowance');
  // T159: LongText render mode (field_meta.render_mode). 'auto' == absent == legacy
  // heuristic; new long_text fields default to 'markdown' (the maintainer); 'html' renders pasted HTML.
  const [renderMode,     setRenderMode]     = useState('markdown');
  // T26: global per-field attachment cap (field_meta.maxFiles; '' = unlimited).
  const [maxFilesCfg,   setMaxFilesCfg]   = useState('');
  const { maxFileMbCfg, setMaxFileMbCfg, maxTotalMbCfg, setMaxTotalMbCfg, maxUploadMb } = useFileSizeCfg(type);   // T2705
  // Progress bar (numeric fields): GLOBAL per-field appearance (field_meta).
  // '' max = default 100; colours default to the red->green ramp.
  const [progressMax,     setProgressMax]     = useState('');
  const [progressStart,     setProgressStart]     = useState('#ef4444');
  const [progressEnd,     setProgressEnd]     = useState('#22c55e');
  // T52: panel-side default value for types Baserow can't default natively
  // (field_meta.defaultValue {kind,value}; applied server-side on row create).
  // orig.defaultValue = loaded value for change-detection on save.
  const [dvRating,   setDvRating]   = useState(null);  // rating: int 1..max | null
  const [dvDuration, setDvDuration] = useState('');    // duration: display string ('' = none)
  const [dvLongText, setDvLongText] = useState('');    // long_text: string ('' = none)
  const [dvLink,     setDvLink]     = useState([]);    // link_row: [{id,label}]

  // Custom searchable type picker (replaces native <select>)
  const [typePickerOpen, setTypePickerOpen] = useState(false);
  const [typeSearch,     setTypeSearch]     = useState('');
  const typeBtnRef = useRef(null);
  const dragStateRef   = useRef(null);
  const [dragOffset, setDragOffset] = useState({ x: 0, y: 0 });
  // Resizable via bottom-right corner. The centered-box math + the grip markup
  // live in hooks/useModalResize (T746 pulled the copy that used to sit here,
  // and AttachmentModal's twin, into one source). Default sizing = 460 / 92vw /
  // 85vh caps until the user drags.
  const { boxRef: modalRef, sizeStyle: modalSizeStyle, startResize } = useModalResize({ minW: 400, minH: 320 });

  useEscapeKey(onClose, true);
  // Higher-priority Escape: close the type picker before the modal
  useEscapeKey(() => { setTypePickerOpen(false); setTypeSearch(''); }, typePickerOpen);

  // count/rollup/lookup may be CONVERTED to a select OR to plain text/long text
  // (a one-way freeze of the displayed values); while the user is doing that the
  // field behaves like a normal edit of that target type, so it isn't "locked".
  const _convertingComputedToConcrete = isEdit && _SELECT_CONVERTIBLE_LOCKED.has(orig.type)
    && ['single_select', 'multiple_select', 'text', 'long_text'].includes(type);
  // T199: rollup <-> count are the same scalar computed field over the same link
  // relation (count == rollup's `count` aggregation). Swapping between them just
  // recomputes from the through field -- no stored user data to preserve, so the
  // field isn't "locked" during the swap and buildPayload must emit p.type (+ the
  // source params) instead of taking the locked no-op branch.
  const _convertingRollupCount = isEdit
    && ((orig.type === 'rollup' && type === 'count') || (orig.type === 'count' && type === 'rollup'));
  const typeLocked = isEdit && LOCKED_TYPES.has(orig.type)
    && !_convertingComputedToConcrete && !_convertingRollupCount;
  // Numeric-result formula-engine field? Baserow computes the result type server-
  // side, so drive the number-format panel off the SAVED field object: formula_type,
  // or array_formula_type for array results (e.g. lookup()). Only a `number` result
  // gets decimals/format/prefix/suffix (date/boolean/text formulas do not).
  const _fEff = field?.array_formula_type || field?.formula_type;
  const formulaNumeric = ['formula', 'lookup', 'rollup', 'count'].includes(type) && _fEff === 'number';
  // T89 S6: the reverse edit -- a select being turned into a link_row. Baserow's
  // own converter just wipes the cells (2.2.2 empirics: no matching by name, no
  // row creation), so save routes to the by-name re-link endpoint instead.
  // S7 widens the source to plain string scalars (one cell = one value);
  // S8 adds number/rating/formula (stringified, exact match -- the preview
  // shows honest zero-match counts when formats disagree).
  const _isSelectToLinkConv = isEdit
    && (orig.type === 'single_select' || orig.type === 'multiple_select'
        || orig.type === 'text' || orig.type === 'long_text' || orig.type === 'url'
        || orig.type === 'email' || orig.type === 'phone_number'
        || orig.type === 'number' || orig.type === 'rating' || orig.type === 'formula')
    && type === 'link_row';

  // ── Prefill (edit) + lazy loaders — T215 stage 2: both effect groups live in
  // fieldEditor/useFieldPrefill (EDIT hydration; orchestrator keeps ALL state,
  // passes the setter surface) and fieldEditor/useFieldEditorLoaders (owns the
  // loader-only states and returns them). Bodies + dep arrays verbatim from the
  // monolith — zero behavior change. Called before the first derived const that
  // reads a loader state (_crTgt -> targetFields) to keep top-level TDZ-safe.
  useFieldPrefill({
    isEdit, tableId, fieldId,
    setLoading, setError, setField, setName, setDescription, setType, setRecomputeTouched, setOrig,
    setNumDecimals, setNumNegative, setNumSeparator, setNumPrefix, setNumSuffix,
    setRatingMax, setRatingColor, setRatingStyle, setRichText,
    setDateFormat, setDateIncludeTime, setDateTimeFormat, setDateForceTimezone, setDateShowTzinfo,
    setDurationFormat, setOptions, setLinkTableId, setLinkViewId, setLinkMulti, setFormula, setThroughFieldId, setTargetFieldId, setRollupFn, setNotifyOnAdd,
    setTextDefault, setNumDefault, setBoolDefault, setSsDefault, setMsDefault,
    setDisplayLabel, setLinkText, setDisplayAsUrl, setDisplayFieldId, setLinkFilter, setAllowAddNew, setAddNewFormId, setAllowAddOpts, setAddRoles, setRoleAccess, setEditRoles, setWebhookSilent, setRangeMin, setRangeMax, setUniqueCstr, setRequiredCstr, setCbStyle, setRatStyle, setSelOptions, setSelFallback, setSortAlpha, setDateAllowance, setLocFlag, setChecklistFlag, setRenderMode, setMaxFilesCfg, setMaxFileMbCfg, setMaxTotalMbCfg, setProgressMax, setProgressStart, setProgressEnd, setAiEnabled, setAiSourceKind, setAiSourceFieldId, setAiPrompt, setAiRecompute, setAiModel,
    setDvRating, setDvDuration, setDvLongText, setDvLink, setDvDate, setDateDefaultMode,
    setIsCondRollup, setCrRollupId, setCrFilter, setCrBroken, setAggFormula, setJoinCfg,
  });
  const {
    tables, optPrefillNote, selectConvStrategy, relConv, selLinkPrev,
    linkViews, setLinkViews, singleLinkImpact, relatedFieldName,
    addNewForms, linkDisplayFields, linkFields, targetTableId, targetFields, aiFields,
  } = useFieldEditorLoaders({
    isEdit, tableId, fieldId, type, orig,
    options, setOptions, dvLink, setDvLink,
    linkTableId, linkMulti, throughFieldId,
    canRoleAccess, _isSelectToLinkConv,
  });

  // T173: at CREATE the saved field doesn't exist yet, so formulaNumeric (which
  // reads the SAVED formula_type) is false and the number-format panel stays
  // hidden -- forcing a second open+save just to format. Predict a numeric result
  // from the chosen aggregation + target type so the panel shows and the format
  // rides the FIRST save; the backend re-checks the real formula_type and only
  // applies number_* when it truly resolves to number, so a wrong guess is inert.
  const _crTgt = (type === 'rollup' && targetFieldId != null)
    ? (targetFields || []).find(f => f.id === targetFieldId) : null;
  const _crTgtNumeric = !!_crTgt && ['number', 'duration', 'rating', 'autonumber', 'count'].includes(_crTgt.result_type || _crTgt.type);
  const _predictNumeric = !isEdit && !aggFormula.trim() && (
    type === 'count'
    || (type === 'rollup' && (['sum', 'avg', 'count'].includes(rollupFn) || (['min', 'max'].includes(rollupFn) && _crTgtNumeric)))
  );
  const showNumberFormat = formulaNumeric || _predictNumeric;
  // T147: date-result parity with formulaNumeric above. `count` excluded --
  // its result is always a number, never a date.
  const formulaDate = ['formula', 'lookup', 'rollup'].includes(type) && _fEff === 'date';
  // T981: TEXT-result formula -> the "Display as select" overlay (field_meta,
  // not a Baserow attribute). Same SAVED-result-type rule as the two above, so a
  // brand-new formula reveals the section after its first save. Restricted to
  // type 'formula' (the maintainer 2026-08-10: lookup/rollup/text out of scope for now).
  // `char` rides along -- Baserow reports it for constant-length text results.
  const formulaText = type === 'formula' && (_fEff === 'text' || _fEff === 'char');
  // The type is shown as a fixed (non-editable) chip only for fields that can't be
  // converted at all (lookup/ai/password); count/rollup get the (restricted) picker.
  const typeStaticDisplay = isEdit && LOCKED_TYPES.has(orig.type) && !_SELECT_CONVERTIBLE_LOCKED.has(orig.type);
  // For a convertible computed field, restrict the type picker to the current type
  // plus the select/text targets the freeze supports: lookup routes text through
  // the relational endpoint (verified S7), rollup/count through Baserow's own
  // passthrough (same path as their already-shipped ->select). No count->number
  // etc. -- those would ride a lossy passthrough with no value-preservation.
  const _restrictTypesTo = (isEdit && _SELECT_CONVERTIBLE_LOCKED.has(orig.type))
    ? new Set([orig.type, 'single_select', 'multiple_select', 'text', 'long_text',
        // T199: rollup <-> count swap (scalar computed, same relation, no data loss).
        ...(orig.type === 'rollup' ? ['count'] : []),
        ...(orig.type === 'count' ? ['rollup'] : [])])
    : null;
  // T89 S3: relational (link_row / lookup) -> select goes through the dedicated
  // server-side migration endpoint, not the passthrough PATCH (Baserow's own
  // converter wipes relational fields). S7 adds plain-text targets to the same
  // path (displayed names land verbatim, multi-value cells joined with ", ").
  const _isRelationalSelectConv = isEdit && _RELATIONAL_SELECT_SRC.has(orig.type)
    && (type === 'single_select' || type === 'multiple_select' || type === 'text' || type === 'long_text');

  // E18-S9c: live glyph preview. Picking an icon/colour applies it to the table
  // BEHIND the editor immediately (visible rows only, via a client event) so the
  // look can be tried without saving. Nothing persists until Save; closing
  // without saving re-syncs the grid from server truth (unmount effect below).
  const previewEmittedRef = useRef(false);
  const savedRef = useRef(false), transitionsRef = useRef(null);   // T2538: stage moves waiting for Save changes
  const emitStylePreview = (kind, style) => {
    if (kind === 'checkbox') setCbStyle(style); else setRatStyle(style);
    if (isEdit) {
      previewEmittedRef.current = true;
      window.dispatchEvent(new CustomEvent('edablo:field-style-preview', {
        detail: { tableId, colId: 'field_' + fieldId, kind, style },
      }));
    }
  };
  useEffect(() => () => {
    if (previewEmittedRef.current && !savedRef.current) {
      // T197: reverting an unsaved preview -> in-place refresh, no grid remount.
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId, structural: false } }));
    }
  }, []); // eslint-disable-line

  // ── Save ─────────────────────────────────────────────────────
  // ── Save pipeline — T215 stage 2: buildPayload / handleLinkDefaultSave /
  // saveConditionalRollup / save moved verbatim to fieldEditor/useFieldSave;
  // the whole panel state surface goes in via ctx, zero behavior change.
  const { handleLinkDefaultSave, save } = useFieldSave({
    _isRelationalSelectConv, _isSelectToLinkConv, addNewFormId, addRoles, aggFormula, aiEnabled,
    aiModel, aiPrompt, aiRecompute, aiSourceFieldId, aiSourceKind, allowAddNew, allowAddOpts,
    boolDefault, cbStyle, crFilter, crRollupId, dateDefaultMode, dateForceTimezone, dateFormat,
    dateIncludeTime, dateShowTzinfo, dateTimeFormat, description, displayAsUrl, displayFieldId,
    displayLabel, durationFormat, dvDate, dvDuration, dvLink, dvLongText, dvRating, editRoles,
    field, fieldId, formula, formulaDate, formulaNumeric, isCondRollup, isEdit, linkFilter,
    linkMulti, linkTableId, linkText, linkViewId, maxFilesCfg, maxFileMbCfg, maxTotalMbCfg, maxUploadMb, msDefault, name, notifyOnAdd,
    numDecimals, numDefault, numNegative, numPrefix, numSeparator, numSuffix, onClose, onSaved,
    options, orig, progressEnd, progressMax,
    progressStart, rangeMax, rangeMin, ratStyle, ratingMax, recomputeTouched, relConv, renderMode,
    requiredCstr, richText, roleAccess, rollupFn, savedRef, selLinkPrev, setCrBroken, setDvLink,
    setError, setImpactWarn, setSaving, showNumberFormat, locFlag, checklistFlag, sortAlpha, ssDefault, tableId,
    targetFieldId, textDefault, throughFieldId, type, typeLocked, uniqueCstr, webhookSilent,
    formulaText, selOptions, selFallback, dateAllowance, impactWarn, joinCfg, transitionsRef,   // T981, T2266, T2475, T709
  });

  // E18-S3: role-access allowlist. T920: the picker hands back the WHOLE list
  // (RolePicker + roleListFromPerms already keep owner in and order it), so
  // these are plain setters now instead of per-role toggles. All checked ==
  // everyone == no restriction, saved as ABSENT roleAccess; ['owner'] == owner alone.
  const setRoleAccessList = (next) => {
    setRoleAccess(next.length ? next : null);
  };

  // T101-S2: parallel setter for the +New allowlist (addRoles). Same semantics,
  // but stores [] (not null) for "everyone" to match the field_meta key.
  const setAddRolesList = (next) => {
    setAddRoles(next.length ? next : []);
  };

  // T112: parallel setter for the WRITE allowlist (editRoles).
  const setEditRolesList = (next) => {
    setEditRoles(next.length ? next : null);
  };

  // T52: translate LinkedRecordPicker actions into the link_row default list.

  const runAi = async () => {
    const d = aiDesc.trim();
    if (!d) return;
    setAiBusy(true); setAiErr(''); setAiNote('');
    try {
      const r = await apiPost('/api/ai/formula-assist', { tableId, description: d, currentFormula: formula });
      if (r?.formula) { setAiPrev(formula); setFormula(r.formula); setAiNote(r.explanation || ''); }
      else setAiErr('No formula returned — try rephrasing.');
    } catch (e) {
      setAiErr(e?.message || 'AI assist failed');
    } finally {
      setAiBusy(false);
    }
  };

  // T9: AI assist for the rollup free-form aggregation. Same endpoint, aggregation
  // mode — the model writes a Baserow expression over the `values` array (the
  // rolled-up field), not over table fields.
  const runAggAi = async () => {
    const d = aggAiDesc.trim();
    if (!d || aggAiBusy) return;
    setAggAiBusy(true); setAggAiNote('');
    try {
      const _tf = (targetFields || []).find(f => f.id === targetFieldId);
      const r = await apiPost('/api/ai/formula-assist', {
        tableId, description: d, currentFormula: aggFormula, aggValues: _tf?.name || 'value',
      });
      if (r?.formula) { setAggFormula(r.formula); setAggAiNote(r.explanation || ''); setAggAiOpen(false); setAggAiDesc(''); setRecomputeTouched(true); }
      else setError('No formula returned — try rephrasing.');
    } catch (e) {
      setError(e?.message || 'AI assist failed');
    } finally {
      setAggAiBusy(false);
    }
  };

  const doDelete = async () => {
    setError(null);
    setDeleting(true);
    try {
      await apiDelete(`/api/raw/tables/${tableId}/fields/${fieldId}`);
      // T1045: the field is in the Baserow trash, not gone — register the undo
      // step BEFORE the modal closes (fieldId/name are about to go out of
      // scope). Ctrl+Z restores it with its values for the trash window.
      registerFieldDeleteUndo(tableId, fieldId, name);
      // T1045 S4: catch the moment of doubt. Ctrl+Z and the Recently deleted
      // list both cover this, but neither is visible at the instant the field
      // vanishes. Routed through undoStore.undo() rather than the restore
      // endpoint directly, so the button and Ctrl+Z are the SAME operation and
      // the stack pointer moves either way - otherwise a click here would
      // leave the entry on the stack and Ctrl+Z would try to restore twice.
      window.dispatchEvent(new CustomEvent('edablo:toast', {
        detail: {
          message: `Deleted "${name || 'field'}"`,
          type: 'info',
          action: { label: 'Undo', failMessage: 'Could not restore the field', run: () => undoStore.undo() },
        },
      }));
      savedRef.current = true;
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId } }));
      onSaved?.();
      onClose();
    } catch (e) {
      setError(e?.message || 'Delete failed');
      setDeleting(false);
    }
  };

  // A value-preserving select conversion keeps the data (text-like pre-fills the
  // options; other scalars round-trip through text server-side), so the generic
  // "may permanently remove values that don't fit" warning would be misleading
  // -> suppress it there. isSelect is declared below, so inline the type check.
  // For non-computed scalars the static set is authoritative; for computed fields
  // (count/formula/rollup) preservation depends on the RESULT type, so suppress the
  // data-loss warning only once the server confirms a preservable strategy.
  const _isPreservingSelectConv = (type === 'single_select' || type === 'multiple_select')
    && _PRESERVABLE_SELECT_SRC.has(orig.type)
    && (!_COMPUTED_RESULT_SRC.has(orig.type) || selectConvStrategy === 'direct' || selectConvStrategy === 'twostep');
  // T89 S3: the relational->select path shows its own (stronger, red) notice --
  // values survive there, it's the RELATION that dies -- so the generic amber
  // "may remove values" warning would be both wrong and redundant.
  const showTypeWarning = isEdit && !typeLocked && orig.type != null && type !== orig.type && !isCondRollup && !_isPreservingSelectConv && !_isRelationalSelectConv && !_isSelectToLinkConv && !_convertingRollupCount;
  // T7-S1 smart picker: restrict the rollup aggregation list to functions the
  // chosen TARGET field type accepts. Before a target is picked (or while the
  // target table's fields load) fall back to the full list.
  const _rollupTargetDef = (type === 'rollup' && targetFieldId != null)
    ? (targetFields || []).find(f => f.id === targetFieldId) : null;
  const _allowedRollupFns = _rollupTargetDef
    ? allowedRollupFns(_rollupTargetDef.type, _rollupTargetDef.result_type, _rollupTargetDef.result_is_array)
    : ROLLUP_FUNCTIONS.map(f => f.v);
  const isSelect = !typeLocked && (type === 'single_select' || type === 'multiple_select');

  // T857: pointer events, so the modal can be dragged by its header on touch.
  const onHeaderPointerDown = (e) => {
    if (e.button !== 0) return;
    if (e.target.closest('button, input, select, textarea')) return;
    e.preventDefault();
    const bx = dragOffset.x, by = dragOffset.y;
    const sx = e.clientX, sy = e.clientY;
    dragStateRef.current = { sx, sy, bx, by };
    startPointerDrag(e, {
      onMove: (mv) => {
        if (!dragStateRef.current) return;
        const d = dragStateRef.current;
        setDragOffset({ x: d.bx + mv.clientX - d.sx, y: d.by + mv.clientY - d.sy });
      },
      onEnd: () => { dragStateRef.current = null; },
    });
  };

  // data-portal on BOTH the backdrop and the modal container: this modal renders
  // via createPortal into document.body, i.e. OUTSIDE the panelRef of any record
  // drawer it was opened from (RecordLayoutModal). That drawer's click-away guard
  // treats an unmarked mousedown outside its panel as navigate-away and closes the
  // record. Mirroring SmartPortal's data-portal marker makes the guard ignore
  // clicks inside this stacked editor; the backdrop's onClose then dismisses only
  // the editor, leaving the record drawer below open.
  return portal(
    <>
      <div data-portal="" style={{ position: 'fixed', inset: 0, zIndex: Z.modal, background: 'var(--backdrop)' }} onMouseDown={onClose} />
      <div ref={modalRef} data-portal="" style={{ position: 'fixed', top: '50%', left: '50%', transform: `translate(calc(-50% + ${dragOffset.x}px), calc(-50% + ${dragOffset.y}px))`, zIndex: Z.modal + 1,
                    background: 'var(--surface)', borderRadius: 'calc(12px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)',
                    display: 'flex', flexDirection: 'column', overflow: 'hidden',
                    ...(modalSizeStyle || { width: 460, maxWidth: 'var(--overlay-max-w)', maxHeight: '85vh' }) }}>

        {/* Header */}
        <div onPointerDown={onHeaderPointerDown} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '12px 16px', borderBottom: '1px solid var(--surface-2)', flexShrink: 0, cursor: 'grab', userSelect: 'none', touchAction: 'none' }}>
          <span className="text-sm truncate" style={{ fontWeight: 600, color: 'var(--fg)', flex: 1 }}>
            {isEdit ? `Edit field${field?.name ? ' — ' + field.name : ''}` : 'New field'}
          </span>
          <button onClick={onClose}
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)', padding: 4, lineHeight: 0, borderRadius: 'calc(8px * var(--radius-factor, 1))' }}>
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div ref={bodyScrollRef} style={{ padding: '14px 16px', overflowY: 'auto', flex: 1, display: 'flex', flexDirection: 'column', gap: 12 }}>
          {loading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : (
            <>
              {/* Name */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                <span className={lblCls}>Field name</span>
                <input value={name} onChange={e => setName(e.target.value)} placeholder="e.g. Status" className={inputCls} autoFocus={!isEdit} />
              </div>

              {/* Type */}
              <TypePickerControl
                typeStaticDisplay={typeStaticDisplay}
                type={type}
                typeBtnRef={typeBtnRef}
                typePickerOpen={typePickerOpen}
                setTypePickerOpen={setTypePickerOpen}
                typeSearch={typeSearch}
                setTypeSearch={setTypeSearch}
                restrictTypesTo={_restrictTypesTo}
                onPickType={(v) => { setType(v); setTypePickerOpen(false); setTypeSearch(''); }}
              />

              {/* T89 S8: the static "may remove values" box became a live
                  checker -- convert-check answers with the real survivor
                  counts before the user approves with Save. */}
              <ConversionCheckNotice active={showTypeWarning} tableId={tableId}
                fieldId={fieldId} targetType={type} />

              <RelationalConvertNotice active={_isRelationalSelectConv} kind={orig.type}
                relConv={relConv} targetType={type} />

              <SelectToLinkNotice active={_isSelectToLinkConv} preview={selLinkPrev}
                targetName={(tables || []).find(t => String(t.id) === String(linkTableId))?.name}
                hasTarget={!!linkTableId} />


              {/* Type-specific options — each panel self-gates on `type` */}
              <NumberOptions typeLocked={typeLocked} type={type}
                numDecimals={numDecimals} setNumDecimals={setNumDecimals}
                numNegative={numNegative} setNumNegative={setNumNegative}
                numSeparator={numSeparator} setNumSeparator={setNumSeparator}
                numPrefix={numPrefix} setNumPrefix={setNumPrefix}
                numSuffix={numSuffix} setNumSuffix={setNumSuffix} />

              <RatingOptions typeLocked={typeLocked} type={type}
                ratingMax={ratingMax} setRatingMax={setRatingMax}
                ratStyle={ratStyle} onStylePreview={emitStylePreview} />

              <BooleanOptions typeLocked={typeLocked} type={type}
                cbStyle={cbStyle} onStylePreview={emitStylePreview} />

              <LongTextOptions typeLocked={typeLocked} type={type}
                richText={richText} setRichText={setRichText}
                renderMode={renderMode} setRenderMode={setRenderMode} />

              <DurationOptions typeLocked={typeLocked} type={type}
                durationFormat={durationFormat} setDurationFormat={setDurationFormat} />

              <DateOptions typeLocked={typeLocked} type={type}
                dateFormat={dateFormat} setDateFormat={setDateFormat}
                dateIncludeTime={dateIncludeTime} setDateIncludeTime={setDateIncludeTime}
                dateTimeFormat={dateTimeFormat} setDateTimeFormat={setDateTimeFormat}
                dateForceTimezone={dateForceTimezone} setDateForceTimezone={setDateForceTimezone}
                dateShowTzinfo={dateShowTzinfo} setDateShowTzinfo={setDateShowTzinfo} dateAllowance={dateAllowance} setDateAllowance={setDateAllowance} />

              <SelectOptionsEditor isSelect={isSelect} isEdit={isEdit}
                options={options} setOptions={setOptions} optPrefillNote={optPrefillNote} />

              <LinkRowOptions typeLocked={typeLocked} type={type}
                tables={tables} linkTableId={linkTableId}
                onPickTable={(v) => { setLinkTableId(v); setLinkViewId(null); setLinkViews(null); }}
                linkMulti={linkMulti} setLinkMulti={setLinkMulti}
                isEdit={isEdit} origLinkMulti={orig.linkMulti} singleLinkImpact={singleLinkImpact}
                linkViews={linkViews} linkViewId={linkViewId} setLinkViewId={setLinkViewId}
                relatedFieldName={relatedFieldName} />

              <SortAlphaOption type={type} sortAlpha={sortAlpha} setSortAlpha={setSortAlpha} />
              <VirtualTypeOptions type={type} locFlag={locFlag} checklistFlag={checklistFlag} setMetaFlags={setMetaFlags} richText={richText} setRichText={setRichText} />

              <FileOptions type={type} maxFilesCfg={maxFilesCfg} setMaxFilesCfg={setMaxFilesCfg}
                maxFileMbCfg={maxFileMbCfg} setMaxFileMbCfg={setMaxFileMbCfg}
                maxTotalMbCfg={maxTotalMbCfg} setMaxTotalMbCfg={setMaxTotalMbCfg} maxUploadMb={maxUploadMb} />

              <ComputedPanel type={type} isEdit={isEdit}
                recomputeTouched={recomputeTouched} setRecomputeTouched={setRecomputeTouched}
                linkFields={linkFields} throughFieldId={throughFieldId} setThroughFieldId={setThroughFieldId}
                targetFields={targetFields} targetFieldId={targetFieldId} setTargetFieldId={setTargetFieldId}
                rollupFn={rollupFn} setRollupFn={setRollupFn}
                allowedFns={_allowedRollupFns} rollupTargetDef={_rollupTargetDef}
                aggAdvanced={aggAdvanced} setAggAdvanced={setAggAdvanced}
                aggFormula={aggFormula} setAggFormula={setAggFormula}
                aggAiOpen={aggAiOpen} setAggAiOpen={setAggAiOpen}
                aggAiDesc={aggAiDesc} setAggAiDesc={setAggAiDesc}
                aggAiBusy={aggAiBusy} runAggAi={runAggAi} aggAiNote={aggAiNote}
                crBroken={crBroken} crFilter={crFilter} setCrFilter={setCrFilter}
                targetTableId={targetTableId} joinCfg={joinCfg} setJoinCfg={setJoinCfg} tableId={tableId} />

              <CollaboratorsOptions typeLocked={typeLocked} type={type}
                notifyOnAdd={notifyOnAdd} setNotifyOnAdd={setNotifyOnAdd} />

              <FormulaPanel typeLocked={typeLocked} type={type} tableId={tableId} fieldId={fieldId} saving={saving}
                formula={formula} setFormula={setFormula}
                explainText={explainText} setExplainText={setExplainText}
                explainBusy={explainBusy} runExplain={runExplain}
                aiOpen={aiOpen} setAiOpen={setAiOpen} setAiErr={setAiErr}
                aiDesc={aiDesc} setAiDesc={setAiDesc} aiBusy={aiBusy} aiErr={aiErr}
                aiNote={aiNote} setAiNote={setAiNote} aiPrev={aiPrev} setAiPrev={setAiPrev}
                runAi={runAi} />

              <FormulaNumberOptions type={type} formulaNumeric={showNumberFormat}
                numDecimals={numDecimals} setNumDecimals={setNumDecimals}
                numSeparator={numSeparator} setNumSeparator={setNumSeparator}
                numPrefix={numPrefix} setNumPrefix={setNumPrefix}
                numSuffix={numSuffix} setNumSuffix={setNumSuffix} />

              <FormulaDateOptions type={type} formulaDate={formulaDate}
                dateFormat={dateFormat} setDateFormat={setDateFormat}
                dateIncludeTime={dateIncludeTime} setDateIncludeTime={setDateIncludeTime}
                dateTimeFormat={dateTimeFormat} setDateTimeFormat={setDateTimeFormat}
                dateForceTimezone={dateForceTimezone} setDateForceTimezone={setDateForceTimezone}
                dateShowTzinfo={dateShowTzinfo} setDateShowTzinfo={setDateShowTzinfo} />

              <FormulaSelectOptions type={type} formulaText={formulaText}
                selOptions={selOptions} setSelOptions={setSelOptions}
                selFallback={selFallback} setSelFallback={setSelFallback} />

              {/* Description */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                <span className={lblCls}>Description <span style={{ fontWeight: 400, textTransform: 'none' }}>(optional)</span></span>
                <textarea value={description} onChange={e => setDescription(e.target.value)} rows={2}
                  className={inputCls} style={{ resize: 'vertical', minHeight: 52 }} />
              </div>

              {/* Default value — T11 native (7 types) + T52 panel-side (rating / specific date / duration / long text / link) */}
              <DefaultValueSection type={type} isEdit={isEdit} tableId={tableId} fieldId={fieldId}
                textDefault={textDefault} setTextDefault={setTextDefault}
                numDefault={numDefault} setNumDefault={setNumDefault}
                boolDefault={boolDefault} setBoolDefault={setBoolDefault}
                dateDefaultMode={dateDefaultMode} setDateDefaultMode={setDateDefaultMode}
                dvDate={dvDate} setDvDate={setDvDate}
                dvRating={dvRating} setDvRating={setDvRating} ratingMax={ratingMax} ratStyle={ratStyle}
                dvDuration={dvDuration} setDvDuration={setDvDuration} durationFormat={durationFormat}
                dvLongText={dvLongText} setDvLongText={setDvLongText}
                dvLink={dvLink} onLinkDefaultSave={handleLinkDefaultSave}
                ssDefault={ssDefault} setSsDefault={setSsDefault}
                msDefault={msDefault} setMsDefault={setMsDefault}
                options={options} />

              <ConstraintsSection type={type} fieldPrimary={!!field?.primary}
                requiredCstr={requiredCstr} setRequiredCstr={setRequiredCstr}
                uniqueCstr={uniqueCstr} setUniqueCstr={setUniqueCstr}
                rangeMin={rangeMin} setRangeMin={setRangeMin}
                rangeMax={rangeMax} setRangeMax={setRangeMax} />

              <ProgressBarSection type={type} formulaNumeric={formulaNumeric}
                progressMax={progressMax} setProgressMax={setProgressMax}
                progressStart={progressStart} setProgressStart={setProgressStart}
                progressEnd={progressEnd} setProgressEnd={setProgressEnd} />

              <LinkedAddSection type={type}
                allowAddNew={allowAddNew} setAllowAddNew={setAllowAddNew}
                linkTableId={linkTableId} addNewForms={addNewForms}
                addNewFormId={addNewFormId} setAddNewFormId={setAddNewFormId}
                canRoleAccess={canRoleAccess} addRoles={addRoles} onToggleAddRole={setAddRolesList} />

              <SelectAddSection type={type}
                allowAddOpts={allowAddOpts} setAllowAddOpts={setAllowAddOpts}
                canRoleAccess={canRoleAccess} addRoles={addRoles} onToggleAddRole={setAddRolesList} />

              <WebhookButtonSection type={type} field={field}
                webhookSilent={webhookSilent} setWebhookSilent={setWebhookSilent} />

              <PickerFilterSection type={type} linkTableId={linkTableId} sourceTableId={tableId}
                linkFilter={linkFilter} setLinkFilter={setLinkFilter} />

              <PanelDisplaySection type={type} name={name}
                displayLabel={displayLabel} setDisplayLabel={setDisplayLabel}
                linkTableId={linkTableId} linkDisplayFields={linkDisplayFields}
                displayFieldId={displayFieldId} setDisplayFieldId={setDisplayFieldId}
                linkText={linkText} setLinkText={setLinkText}
                displayAsUrl={displayAsUrl} setDisplayAsUrl={setDisplayAsUrl}
                canRoleAccess={canRoleAccess} roleAccess={roleAccess} onToggleRole={setRoleAccessList}
                editRoles={editRoles} onToggleEditRole={setEditRolesList} transitionsTableId={tableId} transitionsFieldId={fieldId} transitionsRef={transitionsRef}
                stageSteps={options.filter(o => (o.value || '').trim()).map(o => ({ value: o.value.trim(), label: o.value.trim() }))} />

              <AiFillSection type={type} canRoleAccess={canRoleAccess}
                aiEnabled={aiEnabled} setAiEnabled={setAiEnabled}
                aiModel={aiModel} setAiModel={setAiModel}
                aiSourceKind={aiSourceKind} setAiSourceKind={setAiSourceKind}
                aiSourceFieldId={aiSourceFieldId} setAiSourceFieldId={setAiSourceFieldId}
                aiPrompt={aiPrompt} setAiPrompt={setAiPrompt}
                aiRecompute={aiRecompute} setAiRecompute={setAiRecompute}
                aiFields={aiFields} fieldId={fieldId} aiEditorRef={aiEditorRef} />

              {/* T1088 S2: read-only dependency view, above the danger zone —
                  seeing where a field is used must not require opening the
                  delete flow. Self-gates on the raw-browse endpoint. */}
              {isEdit && <DependenciesLink tableId={tableId} fieldId={fieldId} />}

              <DangerZone isEdit={isEdit} canDelete={canDelete} fieldPrimary={!!field?.primary}
                tableId={tableId} fieldId={fieldId}
                confirmOpen={confirmOpen}
                onOpenConfirm={() => { setConfirmOpen(true); setConfirmText(''); }}
                onCancelConfirm={() => setConfirmOpen(false)}
                deleting={deleting} onDelete={doDelete} />
            </>
          )}
        </div>

        {/* T68 S6 / T2475: what this save would break or empty */}
        {impactWarn && <SaveImpactWarning warn={impactWarn} onKeep={() => setImpactWarn(null)} onConfirm={() => save(true)} />}

        {/* Error */}
        {error && (
          <div className="text-xs" style={{ margin: '0 16px 10px', padding: '8px 10px', background: 'rgba(220,38,38,0.07)', border: '1px solid #fecaca', borderRadius: 'calc(8px * var(--radius-factor, 1))', color: '#dc2626', flexShrink: 0 }}>
            {error}
          </div>
        )}

        {/* Footer */}
        <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', padding: '12px 16px', borderTop: '1px solid var(--surface-2)', flexShrink: 0 }}>
          <button type="button" onClick={onClose}
            style={{ padding: '7px 16px', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)', border: '1px solid var(--line)', cursor: 'pointer', color: 'var(--fg-2)' }}
            className="text-sm hover:bg-surface-2 transition-colors">
            Cancel
          </button>
          <button type="button" onClick={save} disabled={saving || loading} className="text-sm"
            style={{ padding: '7px 16px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', cursor: (saving || loading) ? 'not-allowed' : 'pointer', fontWeight: 600, color: 'var(--accent-fg)', background: ACCENT, opacity: (saving || loading) ? 0.6 : 1 }}>
            {saving ? 'Saving…' : (isEdit ? 'Save changes' : 'Create field')}
          </button>
        </div>

        {/* Resize handle (bottom-right corner) */}
        <ResizeHandle onPointerDown={startResize} />
      </div>
    </>,
    document.body
  );
}
