// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/fieldMetaBuild.js — T81-S0: the pure field_meta
// builders extracted verbatim from FieldEditorModal.save(). No React, no I/O —
// unit-testable in plain node (frontend/scripts/test_field_meta_build.cjs).
// The orchestrator still owns change detection and the getFieldMeta/putFieldMeta
// round-trip; these only translate editor state into the persisted shape.
import { parseDuration } from '../table/tableHelpers';
import { AI_FILL_SUPPORTED } from './catalog';
import { isHexColor } from '../../utils/progressColor';
import { DATE_ALLOWANCE_MODES } from '../../utils/dateAllowance';   // T2266

// T52: panel-side default value (field_meta.defaultValue {kind,value}) for
// types Baserow has no native field default for. Built from the active
// type's editor state; empty/zero == no default (key dropped server-side).
export function buildDefaultValueObj({ type, dvRating, dvDuration, dvLongText, dvLink, dateDefaultMode, dvDate, textDefault }) {
  let _dvObj = null;
  if (type === 'rating' && Number.isFinite(dvRating) && dvRating >= 1) {
    _dvObj = { kind: 'rating', value: Math.round(dvRating) };
  } else if (['email', 'url', 'phone_number'].includes(type) && (textDefault || '').trim()) {
    // T722: these three LOOK like text to Baserow but their FieldTypes do not
    // accept `text_default`, so a native default silently vanished on save.
    // Stored panel-side instead, same shape as the other non-native kinds.
    _dvObj = { kind: 'text', value: textDefault.trim() };
  } else if (type === 'duration') {
    const _secs = parseDuration(dvDuration);
    if (_secs != null && _secs > 0) _dvObj = { kind: 'duration', value: _secs };
  } else if (type === 'long_text' && dvLongText.trim()) {
    _dvObj = { kind: 'long_text', value: dvLongText };
  } else if (type === 'link_row' && dvLink.length) {
    const _ids = dvLink.map(l => l.id).filter(v => Number.isFinite(v));
    if (_ids.length) _dvObj = { kind: 'link_row', value: _ids };
  } else if (type === 'date' && dateDefaultMode === 'today') {
    _dvObj = { kind: 'date', value: 'today' };   // dynamic: resolved to the create date server-side
  } else if (type === 'date' && dateDefaultMode === 'specific' && dvDate.trim()) {
    _dvObj = { kind: 'date', value: dvDate.trim() };
  }
  return _dvObj;
}

// T24: build the ai_fill overlay from the AI-fill section state. Kept
// (non-null) whenever any meaningful part survives, so toggling the
// feature off does not discard a configured prompt/source.
export function buildAiFillObj({ type, aiEnabled, aiSourceKind, aiSourceFieldId, aiPrompt, aiRecompute, aiModel }) {
  let _aiFillObj = null;
  if (AI_FILL_SUPPORTED.has(type)) {
    const _o = {};
    if (aiEnabled) _o.enabled = true;
    const _sk = aiSourceKind === 'fields' ? 'fields' : (aiSourceKind === 'attachment' ? 'attachment' : '');
    const _src = {};
    if (_sk) _src.kind = _sk;
    if (_sk === 'attachment' && aiSourceFieldId) _src.field_id = aiSourceFieldId;
    if (Object.keys(_src).length) _o.source = _src;
    if (aiPrompt.trim()) _o.prompt = aiPrompt.trim();
    if (aiRecompute) _o.recompute_on_source_change = true;
    if (['haiku', 'sonnet', 'opus'].includes(aiModel)) _o.model = aiModel;   // T25: tier key
    _aiFillObj = Object.keys(_o).length ? _o : null;
  }
  return _aiFillObj;
}

// T981: build the selectStyle overlay (formula TEXT result rendered as a select
// chip) from the editor rows. Mirrors the server normalizer in
// recordlayout_schema._norm_field_meta_entry so the round-trip is a no-op: blank
// values dropped, duplicates keep the FIRST row, the fallback survives only when
// it still names a surviving option. Null (== key dropped) when the field is not
// a text-result formula or no option survives -> plain text everywhere.
export function buildSelectStyleObj({ formulaText, selOptions, selFallback }) {
  if (!formulaText || !Array.isArray(selOptions)) return null;
  const seen = new Set();
  const options = [];
  for (const o of selOptions) {
    const v = String(o?.value ?? '').trim();
    if (!v || seen.has(v)) continue;
    seen.add(v);
    const e = { value: v };
    if (typeof o?.color === 'string' && o.color.trim()) e.color = o.color.trim();
    options.push(e);
  }
  if (!options.length) return null;
  const out = { options };
  const fb = String(selFallback ?? '').trim();
  if (fb && seen.has(fb)) out.fallback = fb;
  return out;
}

// The set-or-delete ladder that turns the modal's snapshot into the persisted
// field_meta entry. Mutates and returns `existing` (the current entry copy) —
// same semantics as the original inline block so an entry that empties out
// can be dropped by the caller (Object.keys(existing).length check).
export function applyFieldMetaEntry(existing, snap) {
  const { type, displayLabel, linkText, displayAsUrl, displayFieldId, roleAccess, editRoles,
    rangeObj, uniqueCstr, requiredCstr, cbStyle, ratStyle, sortAlpha, renderMode, maxFilesCfg, maxFileMbCfg, maxTotalMbCfg, locationVal, checklistVal,
    dvObj, aiFillObj, plfObj, aanVal, anfVal, aaoVal, addRolesVal, webhookSilentVal,
    progressStart, progressEnd, progressMax, selectStyleObj, dateAllowanceVal, transitionsVal } = snap;
  if (displayLabel.trim()) existing.displayLabel = displayLabel.trim();
  else delete existing.displayLabel;
  // T175: link label applies to URL fields AND formula/text fields flagged Display as URL.
  // T175: link label for URL fields, formula fields (auto-linkified by value), or text with Display as URL.
  const _urlDisp = type === 'url' || type === 'formula' || (type === 'text' && displayAsUrl);
  if (_urlDisp && linkText.trim()) existing.linkReplacementText = linkText.trim();
  else delete existing.linkReplacementText;
  // displayAsUrl flag is only needed to opt in a plain-text field; formulas linkify by value.
  if (type === 'text' && displayAsUrl) existing.displayAsUrl = true;
  else delete existing.displayAsUrl;
  if (type === 'link_row' && displayFieldId) existing.displayFieldId = displayFieldId;  // T22
  else delete existing.displayFieldId;
  if (roleAccess && roleAccess.length) existing.roleAccess = roleAccess;  // E18-S3
  else delete existing.roleAccess;
  if (editRoles && editRoles.length) existing.editRoles = editRoles;  // T112
  else delete existing.editRoles;
  if (rangeObj) existing.range = rangeObj;          else delete existing.range;        // E18-S4
  if (uniqueCstr) existing.unique = true;           else delete existing.unique;        // E18-S4
  if (requiredCstr) existing.required = true;       else delete existing.required;      // E18-S4
  if (type === 'boolean' && cbStyle) existing.checkboxStyle = cbStyle; else delete existing.checkboxStyle;  // E18-S9
  if (type === 'rating'  && ratStyle) existing.ratingStyle  = ratStyle; else delete existing.ratingStyle;   // E18-S9
  if (sortAlpha) existing.sortAlphabetically = true; else delete existing.sortAlphabetically;   // E18-S10
  if (checklistVal) existing.checklist = true; else delete existing.checklist;   // T701: Checklist flag (long_text)
  if (locationVal) existing.location = true; else delete existing.location;   // T829: Location flag (text/long_text)
  if (type === 'date' && DATE_ALLOWANCE_MODES.includes(dateAllowanceVal)) existing.dateAllowance = dateAllowanceVal;   // T2266
  else delete existing.dateAllowance;
  delete existing.pastDates;   // T2266: legacy key, migrated to dateAllowance on the next save
  if (type === 'long_text' && (renderMode === 'markdown' || renderMode === 'html')) existing.render_mode = renderMode; else delete existing.render_mode;   // T159
  const _mfNum = parseInt(maxFilesCfg, 10);   // T26
  if (type === 'file' && Number.isInteger(_mfNum) && _mfNum >= 1) existing.maxFiles = _mfNum;
  else delete existing.maxFiles;
  for (const [_k, _raw] of [['maxFileMb', maxFileMbCfg], ['maxTotalMb', maxTotalMbCfg]]) {   // T2705
    const _n = parseInt(_raw, 10);
    if (type === 'file' && Number.isInteger(_n) && _n >= 1) existing[_k] = _n;
    else delete existing[_k];
  }
  if (dvObj) existing.defaultValue = dvObj;   // T52
  else delete existing.defaultValue;
  if (aiFillObj) existing.ai_fill = aiFillObj;   // T24
  else delete existing.ai_fill;
  if (plfObj) existing.linkFilter = plfObj;   // T101
  else delete existing.linkFilter;
  if (aanVal) existing.allowAddLinked = true;   // T101
  else delete existing.allowAddLinked;
  if (aanVal && anfVal) existing.addLinkedFormId = anfVal;   // T101
  else delete existing.addLinkedFormId;
  if (aaoVal) existing.allowAddOptions = true;   // T101-S2
  else delete existing.allowAddOptions;
  if (addRolesVal.length) existing.addRoles = addRolesVal;   // T101-S2
  else delete existing.addRoles;
  if (webhookSilentVal) existing.webhookSilent = true;   // silent formula-button
  else delete existing.webhookSilent;
  if (selectStyleObj) existing.selectStyle = selectStyleObj;   // T981
  else delete existing.selectStyle;
  if (Array.isArray(transitionsVal) && transitionsVal.length) existing.transitions = transitionsVal;   // T2538
  else if (transitionsVal === null) delete existing.transitions;   // undefined = not edited here, keep
  // Progress bar (numeric fields): per-field colours + max reference. Empty/invalid
  // == default appearance (key dropped), so the renderer falls back to red->green/100.
  if (isHexColor(progressStart)) existing.progressStart = progressStart; else delete existing.progressStart;
  if (isHexColor(progressEnd))   existing.progressEnd   = progressEnd;   else delete existing.progressEnd;
  if (Number.isFinite(progressMax) && progressMax > 0) existing.progressMax = progressMax; else delete existing.progressMax;
  return existing;
}

// T2215: the Progress bar keys ALONE, for the conditional rollup/count/lookup save
// path (useFieldSave.saveConditionalRollup). That path never runs the full
// applyFieldMetaEntry ladder (it would delete every key the path does not carry),
// so it used to drop Max / Start / End silently. Same rules as the three
// progress lines in applyFieldMetaEntry above -- keep the two in step.
export function applyProgressMeta(existing, { progressStart, progressEnd, progressMax }) {
  if (isHexColor(progressStart)) existing.progressStart = progressStart; else delete existing.progressStart;
  if (isHexColor(progressEnd))   existing.progressEnd   = progressEnd;   else delete existing.progressEnd;
  if (Number.isFinite(progressMax) && progressMax > 0) existing.progressMax = progressMax; else delete existing.progressMax;
  return existing;
}
