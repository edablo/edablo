// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/useFieldPrefill.js — T215 (split stage 2): the field
// editor's EDIT hydration effect, extracted verbatim from FieldEditorModal.jsx.
// The orchestrator keeps every piece of state (single source of truth) and
// passes the whole setter surface in via the shared `ctx` bag; this hook only
// hosts the Promise.all fetch + the seed logic. Dep array is byte-for-byte
// ([tableId, fieldId]) — zero behavior change.
import { useEffect } from 'react';
import { apiGet } from '../../api/client';
import { getFieldMeta, getConditionalRollups } from '../../api/builder';
import { fmtDuration } from '../table/columnHelpers';
import { joinFromEntry } from './rollupJoin';
import { DATE_TYPES, _optKey, ORIG_DEFAULTS } from './catalog';   // T1480: one source for the baseline
import { allowanceFromMeta } from '../../utils/dateAllowance';   // T2266

export default function useFieldPrefill(ctx) {
  const {
    isEdit, tableId, fieldId,
    setLoading, setError, setField, setName, setDescription, setType, setRecomputeTouched, setOrig,
    setNumDecimals, setNumNegative, setNumSeparator, setNumPrefix, setNumSuffix,
    setRatingMax, setRatingColor, setRatingStyle, setRichText,
    setDateFormat, setDateIncludeTime, setDateTimeFormat, setDateForceTimezone, setDateShowTzinfo,
    setDurationFormat, setOptions, setLinkTableId, setLinkViewId, setLinkMulti, setFormula, setThroughFieldId, setTargetFieldId, setRollupFn, setNotifyOnAdd,
    setTextDefault, setNumDefault, setBoolDefault, setSsDefault, setMsDefault,
    setDisplayLabel, setLinkText, setDisplayAsUrl, setDisplayFieldId, setLinkFilter, setAllowAddNew, setAddNewFormId, setAllowAddOpts, setAddRoles, setRoleAccess, setEditRoles, setWebhookSilent, setRangeMin, setRangeMax, setUniqueCstr, setRequiredCstr, setCbStyle, setRatStyle, setSelOptions, setSelFallback, // T981
    setSortAlpha, setDateAllowance, setLocFlag, setChecklistFlag, setRenderMode, setMaxFilesCfg, setMaxFileMbCfg, setMaxTotalMbCfg, setProgressMax, setProgressStart, setProgressEnd, setAiEnabled, setAiSourceKind, setAiSourceFieldId, setAiPrompt, setAiRecompute, setAiModel,
    setDvRating, setDvDuration, setDvLongText, setDvLink, setDvDate, setDateDefaultMode,
    setIsCondRollup, setCrRollupId, setCrFilter, setCrBroken, setAggFormula, setJoinCfg,
  } = ctx;

  // ── Prefill (edit) ───────────────────────────────────────────
  useEffect(() => {
    if (!isEdit) return;
    let alive = true;
    setLoading(true);
    Promise.all([
      apiGet(`/api/raw/tables/${tableId}/fields/${fieldId}`),
      getFieldMeta(tableId).catch(() => ({})),   // E18-S2: fail-open
      getConditionalRollups(tableId).catch(() => null),  // T9: detect conditional rollup/count
    ]).then(([f, fmData, crData]) => {
        if (!alive || !f) return;
        setField(f);
        setName(f.name || '');
        setDescription(f.description || '');
        setType(f.type || 'text');
        setRecomputeTouched(false);   // T7-S1: fresh edit session, source not yet changed
        // T1480: the change-detection baseline is ONE object now. It is built up
        // as this effect walks the payload -- the same order, the same values -- and
        // committed once at the end. Twenty-nine setState calls became one, and the
        // setter surface this hook takes lost twenty-nine parameters with them.
        const _orig = {};
        _orig.type = f.type || 'text';
        if (f.type === 'number')    { setNumDecimals(f.number_decimal_places ?? 0); setNumNegative(f.number_negative !== false); setNumSeparator(f.number_separator ?? ''); setNumPrefix(f.number_prefix || ''); setNumSuffix(f.number_suffix || ''); }
        if (f.type === 'rating')    { setRatingMax(f.max_value ?? 5); setRatingColor(f.color || 'dark-orange'); setRatingStyle(f.style || 'star'); }
        if (f.type === 'long_text') { setRichText(!!f.long_text_enable_rich_text); }
        if (DATE_TYPES.has(f.type)) {
          setDateFormat(f.date_format || 'EU');
          setDateIncludeTime(!!f.date_include_time);
          setDateTimeFormat(f.date_time_format || '24');
          setDateForceTimezone(f.date_force_timezone || '');
          setDateShowTzinfo(!!f.date_show_tzinfo);
        }
        if (f.type === 'duration')  { setDurationFormat(f.duration_format || 'h:mm'); }
        if (f.type === 'single_select' || f.type === 'multiple_select') {
          setOptions((f.select_options || []).map(o => ({ _key: 'opt_id_' + o.id, id: o.id, value: o.value ?? '', color: o.color || 'blue' })));
        }
        if (f.type === 'link_row')  { setLinkTableId(f.link_row_table_id ?? null); setLinkViewId(f.link_row_limit_selection_view_id ?? null); const _lm = f.link_row_multiple_relationships !== false; setLinkMulti(_lm); _orig.linkMulti = _lm; }
        if (f.type === 'formula')   { setFormula(f.formula || ''); }
        if (f.type === 'count')     { setThroughFieldId(f.through_field_id ?? null); }
        if (f.type === 'rollup')    { setThroughFieldId(f.through_field_id ?? null); setTargetFieldId(f.target_field_id ?? null); setRollupFn(f.rollup_function || 'sum'); }
        if (f.type === 'lookup')    { setThroughFieldId(f.through_field_id ?? null); setTargetFieldId(f.target_field_id ?? null); }
        // Numeric-result formula-engine fields carry Baserow number formatting
        // (decimals / separator enum / prefix / suffix). Seed it so the format panel
        // prefills; for array results (lookup) the result type is array_formula_type.
        if (['formula','rollup','lookup','count'].includes(f.type) && (f.array_formula_type || f.formula_type) === 'number') {
          setNumDecimals(f.number_decimal_places ?? 0);
          setNumSeparator(f.number_separator ?? '');
          setNumPrefix(f.number_prefix || '');
          setNumSuffix(f.number_suffix || '');
        }
        // T147: date-result parity with the numeric block above -- seed the
        // same date-format state DATE_TYPES uses, from the SAVED field's
        // formula_type/array_formula_type.
        if (['formula','rollup','lookup'].includes(f.type) && (f.array_formula_type || f.formula_type) === 'date') {
          setDateFormat(f.date_format || 'EU');
          setDateIncludeTime(!!f.date_include_time);
          setDateTimeFormat(f.date_time_format || '24');
          setDateForceTimezone(f.date_force_timezone || '');
          setDateShowTzinfo(!!f.date_show_tzinfo);
        }
        if (f.type === 'multiple_collaborators') setNotifyOnAdd(f.notify_user_when_added !== false);
        // T11: seed default-value state from Baserow REST field object
        // T722: text_default is TextFieldType's alone; email/url/phone are
        // seeded from field_meta further down.
        if (f.type === 'text') setTextDefault(f.text_default ?? '');
        if (f.type === 'number')        setNumDefault(f.number_default != null ? String(f.number_default) : '');
        if (f.type === 'boolean')       setBoolDefault(!!f.boolean_default);
        // T52: date default MODE is seeded in the field_meta block below (it is
        // fully panel-side — "today" sentinel or a specific ISO date).
        if (f.type === 'single_select') setSsDefault(f.single_select_default ?? null);
        if (f.type === 'multiple_select') setMsDefault(Array.isArray(f.multiple_select_default) ? f.multiple_select_default : []);
        // E18-S2: seed display-label and link-text from field_meta overlay
        const _fKey = `field_${fieldId}`;
        const _fm = fmData?.fields?.[_fKey] ?? {};
        const _dl = _fm.displayLabel || '';
        const _lt = _fm.linkReplacementText || '';
        setDisplayLabel(_dl); _orig.displayLabel = _dl;
        setLinkText(_lt);     _orig.linkText = _lt;
        const _dau = _fm.displayAsUrl === true; setDisplayAsUrl(_dau); _orig.displayAsUrl = _dau;   // T175
        // T22: seed display field (link_row only; '' = primary)
        const _df = typeof _fm.displayFieldId === 'string' ? _fm.displayFieldId : '';
        setDisplayFieldId(_df); _orig.displayFieldId = _df;
        // T101: seed GLOBAL picker filter (link_row only; null = no filter)
        const _plf = (_fm.linkFilter && typeof _fm.linkFilter === 'object'
          && Array.isArray(_fm.linkFilter.conditions)) ? _fm.linkFilter : null;
        setLinkFilter(_plf); _orig.linkFilter = _plf;
        // T101: seed GLOBAL "+New from picker" + chosen form (link_row only)
        const _aan = _fm.allowAddLinked === true;
        setAllowAddNew(_aan); _orig.allowAddNew = _aan;
        const _anf = typeof _fm.addLinkedFormId === 'string' ? _fm.addLinkedFormId : '';
        setAddNewFormId(_anf); _orig.addNewFormId = _anf;
        // T101-S2: seed GLOBAL select "+New value" toggle + the +New role allowlist
        const _aao = _fm.allowAddOptions === true;
        setAllowAddOpts(_aao); _orig.allowAddOpts = _aao;
        const _arr = Array.isArray(_fm.addRoles) ? _fm.addRoles.filter(r => typeof r === 'string') : [];
        setAddRoles(_arr); _orig.addRoles = _arr;
        // E18-S3: seed role-access (null = everyone)
        const _ra = Array.isArray(_fm.roleAccess) && _fm.roleAccess.length ? _fm.roleAccess : null;
        setRoleAccess(_ra);   _orig.roleAccess = _ra;
        // T112: seed WRITE allowlist (null = everyone may edit)
        const _er = Array.isArray(_fm.editRoles) && _fm.editRoles.length ? _fm.editRoles : null;
        setEditRoles(_er);    _orig.editRoles = _er;
        // Silent formula-button toggle (false = open link in a new tab)
        const _ws = _fm.webhookSilent === true;
        setWebhookSilent(_ws); _orig.webhookSilent = _ws;
        // E18-S4: seed constraints (range / unique / required)
        const _rng = (_fm.range && typeof _fm.range === 'object') ? _fm.range : null;
        setRangeMin(_rng && _rng.min != null ? String(_rng.min) : '');
        setRangeMax(_rng && _rng.max != null ? String(_rng.max) : '');
        _orig.range = _rng;
        setUniqueCstr(_fm.unique === true);     _orig.unique = _fm.unique === true;
        setRequiredCstr(_fm.required === true);  _orig.required = _fm.required === true;
        // E18-S9: seed checkbox / rating glyph style (objects {icon,color}; null = default)
        const _cbs = (_fm.checkboxStyle && typeof _fm.checkboxStyle === 'object') ? _fm.checkboxStyle : null;
        const _rts = (_fm.ratingStyle && typeof _fm.ratingStyle === 'object') ? _fm.ratingStyle : null;
        setCbStyle(_cbs);  _orig.cbStyle = _cbs;
        setRatStyle(_rts); _orig.ratStyle = _rts;
        // T981: seed the formula "display as select" overlay. The editor rows carry
        // an extra _key for React identity; origSelectStyle keeps the PERSISTED shape
        // so change detection compares like with like.
        const _ss = (_fm.selectStyle && Array.isArray(_fm.selectStyle.options) && _fm.selectStyle.options.length)
          ? _fm.selectStyle : null;
        setSelOptions((_ss?.options ?? []).map(o => ({ _key: _optKey(), value: o.value ?? '', color: o.color || 'blue' })));
        setSelFallback(typeof _ss?.fallback === 'string' ? _ss.fallback : '');
        _orig.selectStyle = _ss;
        // E18-S10: seed global alphabetical sort flag
        const _sa = _fm.sortAlphabetically === true;
        setSortAlpha(_sa); _orig.sortAlpha = _sa;
        // T2266: seed the "Date allowance" rule ('' == any date == absent); the legacy
        // pastDates key reads as an alias, and its presence forces a migrating save.
        const _pd = allowanceFromMeta(_fm);
        setDateAllowance(_pd); _orig.dateAllowance = _pd; _orig._legacyPastDates = _fm.pastDates != null;
        // T829: seed the Location flag (virtual type on text/long_text)
        const _lf = _fm.location === true;
        setLocFlag(_lf); _orig.locFlag = _lf;
        const _clf = _fm.checklist === true;   // T701
        setChecklistFlag(_clf); _orig.checklistFlag = _clf;
        // T159: seed LongText render mode (absent == 'auto' = legacy heuristic)
        const _rm = (_fm.render_mode === 'markdown' || _fm.render_mode === 'html') ? _fm.render_mode : 'auto';
        setRenderMode(_rm); _orig.renderMode = _rm;
        // T26: seed global max-files cap ('' = unlimited)
        const _mfSeed = (typeof _fm.maxFiles === 'number' && _fm.maxFiles >= 1) ? String(Math.floor(_fm.maxFiles)) : '';
        setMaxFilesCfg(_mfSeed); _orig.maxFiles = _mfSeed;
        const _mbSeed = v => (typeof v === 'number' && v >= 1 ? String(Math.floor(v)) : '');   // T2705
        setMaxFileMbCfg(_mbSeed(_fm.maxFileMb)); _orig.maxFileMb = _mbSeed(_fm.maxFileMb);
        setMaxTotalMbCfg(_mbSeed(_fm.maxTotalMb)); _orig.maxTotalMb = _mbSeed(_fm.maxTotalMb);
        // Progress bar appearance: max + start/end colours (default red->green / 100)
        const _pmSeed = (typeof _fm.progressMax === 'number' && _fm.progressMax > 0) ? String(_fm.progressMax) : '';
        setProgressMax(_pmSeed); _orig.progressMax = _pmSeed;
        const _pHexRe = /^#[0-9a-fA-F]{6}$/;
        const _psSeed = (typeof _fm.progressStart === 'string' && _pHexRe.test(_fm.progressStart)) ? _fm.progressStart : '#ef4444';
        const _peSeed = (typeof _fm.progressEnd === 'string' && _pHexRe.test(_fm.progressEnd)) ? _fm.progressEnd : '#22c55e';
        setProgressStart(_psSeed); _orig.progressStart = _psSeed;
        setProgressEnd(_peSeed);   _orig.progressEnd = _peSeed;
        // T24: seed ai_fill config from the field_meta overlay
        const _af = (_fm.ai_fill && typeof _fm.ai_fill === 'object') ? _fm.ai_fill : null;
        _orig.aiFill = _af;
        setAiEnabled(_af?.enabled === true);
        setAiSourceKind(_af?.source?.kind === 'fields' ? 'fields' : 'attachment');
        setAiSourceFieldId(typeof _af?.source?.field_id === 'string' ? _af.source.field_id : '');
        setAiPrompt(typeof _af?.prompt === 'string' ? _af.prompt : '');
        setAiRecompute(_af?.recompute_on_source_change === true);
        setAiModel(['haiku', 'sonnet', 'opus'].includes(_af?.model) ? _af.model : '');
        // T52: seed panel-side default value (field_meta.defaultValue {kind,value})
        // + resolve the date default mode (native "today" wins; else specific from
        // field_meta; else none). Link labels are resolved by a later effect.
        const _dv = (_fm.defaultValue && typeof _fm.defaultValue === 'object') ? _fm.defaultValue : null;
        _orig.defaultValue = _dv;
        setOrig({ ...ORIG_DEFAULTS, ..._orig });   // T1480: one update, over the named defaults
        // T722: email/url/phone_number keep their default panel-side (Baserow
        // drops text_default for them), so the text input is seeded from there
        // rather than from the field payload — otherwise a saved default came
        // back empty on reopen and the next save wiped it.
        if (['email', 'url', 'phone_number'].includes(f.type)) {
          setTextDefault(_dv && _dv.kind === 'text' ? String(_dv.value || '') : '');
        }
        setDvRating(_dv && _dv.kind === 'rating' && Number.isFinite(_dv.value) ? _dv.value : null);
        setDvDuration(_dv && _dv.kind === 'duration' ? fmtDuration(_dv.value, f.duration_format || 'h:mm') : '');
        setDvLongText(_dv && (_dv.kind === 'long_text' || _dv.kind === 'rich_text') ? String(_dv.value || '') : '');
        setDvLink(_dv && _dv.kind === 'link_row' && Array.isArray(_dv.value)
          ? _dv.value.filter(id => Number.isFinite(id)).map(id => ({ id, label: '' }))
          : []);
        // T52: date default mode is resolved purely from field_meta — Baserow
        // 2.2.2 REST does not expose date_default_now, so "today" is stored as a
        // panel-side sentinel ({kind:date, value:"today"}) and resolved on create.
        const _dvDateRaw = _dv && _dv.kind === 'date' ? String(_dv.value || '').trim() : '';
        const _dateIsToday = _dvDateRaw.toLowerCase() === 'today';
        setDvDate(_dateIsToday ? '' : _dvDateRaw);
        setDateDefaultMode(f.type === 'date'
          ? (_dateIsToday ? 'today' : (_dvDateRaw ? 'specific' : 'none'))
          : 'none');
        // T9: a formula field that has a conditional-rollup sidecar entry is
        // reconstructed INTO the native rollup/count editor (type rollup/count +
        // its source pickers + the FilterControl filter), not shown as a raw
        // formula. Clearing the filter on save converts it back to native.
        if (f.type === 'formula' && crData) {
          const _ce = (crData.rollups || []).find(r => r.fieldId === _fKey);
          if (_ce) {
            const _cs = (crData.status || []).find(s => s.rollupId === _ce.rollupId) || {};
            setIsCondRollup(true);
            setCrRollupId(_ce.rollupId);
            setType(_ce.kind === 'count' ? 'count' : (_ce.kind === 'lookup' ? 'lookup' : 'rollup'));
            setThroughFieldId(_ce.linkFieldId ? Number(String(_ce.linkFieldId).split('_')[1]) : null);
            setTargetFieldId(_ce.targetFieldId ? Number(String(_ce.targetFieldId).split('_')[1]) : null);
            if (_ce.agg) setRollupFn(_ce.agg);
            setJoinCfg(joinFromEntry(_ce));   // T709
            if (typeof _ce.aggFormula === 'string') setAggFormula(_ce.aggFormula);
            setCrFilter(_ce.filter || null);
            if (_cs.broken) setCrBroken({ missingFields: _cs.missingFields || [] });
          }
        }
        setLoading(false);
      })
      .catch(e => { if (!alive) return; setError(e?.message || 'Failed to load field'); setLoading(false); });
    return () => { alive = false; };
  }, [tableId, fieldId]); // eslint-disable-line
}
