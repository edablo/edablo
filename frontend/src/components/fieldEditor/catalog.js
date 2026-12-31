// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/catalog.js — T81-S0: field-type catalog, option/format
// constants and tiny pure helpers shared by the FieldEditorModal orchestrator
// and its per-type panels. Extracted VERBATIM from FieldEditorModal.jsx —
// behavior identical; identifiers kept byte-for-byte (incl. the historical
// underscore-prefixed names) so every call site is a mechanical import swap.
import { modelTypeToUidt } from '../../utils/fieldTypeIcon';
import { canJoin } from './rollupJoin';   // T709
import { HELP } from '../../help/registry';   // T1112: one wording, several consumers

// ── Field type catalog (Baserow REST type strings) ──────────────
export const TYPE_GROUPS = [
  { label: 'Text', items: [
    { v: 'text',          l: 'Single line text' },
    { v: 'long_text',     l: 'Long text' },
    { v: 'url',           l: 'URL' },
    { v: 'email',         l: 'Email' },
    { v: 'phone_number',  l: 'Phone number' },
  ]},
  { label: 'Number', items: [
    { v: 'number',     l: 'Number' },
    { v: 'rating',     l: 'Rating' },
    { v: 'duration',   l: 'Duration' },
    { v: 'autonumber', l: 'Autonumber' },
  ]},
  { label: 'Select', items: [
    { v: 'single_select',   l: 'Single select' },
    { v: 'multiple_select', l: 'Multiple select' },
    { v: 'boolean',         l: 'Boolean' },
  ]},
  { label: 'Date', items: [
    { v: 'date',          l: 'Date' },
    { v: 'created_on',    l: 'Created on' },
    { v: 'last_modified', l: 'Last modified' },
  ]},
  { label: 'Relation', items: [
    { v: 'link_row', l: 'Link to table' },
    { v: 'count',    l: 'Count' },
    { v: 'rollup',   l: 'Rollup' },
    { v: 'lookup',   l: 'Lookup' },
  ]},
  { label: 'Other', items: [
    { v: 'file',                   l: 'File' },
    { v: 'multiple_collaborators', l: 'Collaborators' },
    { v: 'created_by',             l: 'Created by' },
    { v: 'last_modified_by',       l: 'Last modified by' },
    { v: 'uuid',                   l: 'UUID' },
    { v: 'formula',                l: 'Formula' },
  ]},
];
export const TYPE_LABEL = {};
TYPE_GROUPS.forEach(g => g.items.forEach(it => { TYPE_LABEL[it.v] = it.l; }));
TYPE_LABEL.button = 'Button';   // T2733: made and set up in Baserow, so it is not in the picker
// Types the panel cannot configure yet (count/rollup/lookup need field+target
// pickers — later slice; ai/password are Baserow-only): rename + description
// allowed, type stays locked. Formula is editable (E12 S2).
export const LOCKED_TYPES = new Set(['count', 'rollup', 'lookup', 'ai', 'password', 'button']);
// Locked computed fields that may still be CONVERTED to a select (a one-way
// "freeze the computed values as options"). lookup joins in T89: Baserow's own
// converter clears it (array result), but the server-side relational migration
// (convert-relational-to-select) preserves the displayed values. ai/password
// stay fully fixed.
export const _SELECT_CONVERTIBLE_LOCKED = new Set(['count', 'rollup', 'lookup']);
// T89: sources whose ->select conversion goes through the dedicated relational
// endpoint (custom migration around Baserow's converter, which wipes them) --
// NOT the update_raw_field passthrough. link_row keeps its full type picker;
// lookup gets the restricted one via _SELECT_CONVERTIBLE_LOCKED above.
export const _RELATIONAL_SELECT_SRC = new Set(['link_row', 'lookup']);
// Formula-engine fields whose value-preservation on select-convert depends on the
// RESULT type (resolved server-side); used to gate the data-loss warning.
export const _COMPUTED_RESULT_SRC = new Set(['count', 'formula', 'rollup']);
// T65: roles for the global field role-access editor come from utils/roles
// (tenant-aware, active-only, opaque slots); owner is always implicitly included.
// E18-S4: which field types expose each panel-side constraint editor. Range is
// number-only; unique is restricted to scalar text/number types that compare
// cleanly server-side (mirrors validate._UNIQUE_MODELS); required excludes
// read-only / file / collaborator / boolean types where it makes no sense.
export const REQUIRED_UI_TYPES = new Set(['text', 'long_text', 'url', 'email', 'phone_number',
  'number', 'rating', 'date', 'single_select', 'multiple_select', 'link_row', 'duration']);
export const UNIQUE_UI_TYPES = new Set(['text', 'long_text', 'url', 'email', 'phone_number', 'number']);
// T722: which field types can carry a default value AT ALL — native Baserow
// defaults (T11: text/email/url/phone/number/boolean/date/single/multi) plus
// the panel-side ones (T52: rating/duration/long_text/link_row and a specific
// date). ONE list: DefaultValueSection renders its editor for exactly these,
// DefaultValuesPanel calls exactly these settable. Two hand-kept copies is how
// the panel drifted out of sync with the editor in the first place.
export const DEFAULT_VALUE_TYPES = new Set(['text', 'email', 'url', 'phone_number',
  'number', 'boolean', 'date', 'single_select', 'multiple_select',
  'rating', 'duration', 'long_text', 'link_row']);
// T722: every type a person can actually put a value into — i.e. everything
// that is neither computed (formula/count/rollup/lookup) nor written by the
// system (autonumber/uuid/created_*/last_modified*/password/ai). Superset of
// DEFAULT_VALUE_TYPES: `file` and `multiple_collaborators` are editable but
// have no default editor yet, so the overview lists them as "not supported"
// rather than hiding them and pretending the table has fewer fields.
export const EDITABLE_TYPES = new Set([...DEFAULT_VALUE_TYPES,
  'file', 'multiple_collaborators']);
// T722: which of those Baserow ACTUALLY persists as a native field default —
// measured against 2.3.3, not inferred from the DB columns. Only these five
// appear in a FieldType's `allowed_fields`, so only these survive a field
// PATCH; they are also the only ones applied on EVERY creation path (panel,
// n8n, raw API, batch), because Baserow wires them as Django model-field
// defaults. Everything else in DEFAULT_VALUE_TYPES is ours to store and apply.
export const NATIVE_DEFAULT_TYPES = new Set(['text', 'number', 'boolean',
  'single_select', 'multiple_select']);
// T722: the trap this replaced — `text_default` was being PATCHed for email,
// url and phone_number too. Those FieldTypes do not list it in allowed_fields,
// so Baserow dropped it silently: no error, no saved value, the user's default
// simply never existed. They now ride the panel-side layer like rating and
// duration, which means they apply to panel-created rows only.
export const TEXT_DEFAULT_TYPES = new Set(['text', 'email', 'url', 'phone_number']);

// T722: where a given type's default actually gets applied. The maintainer needs this
// visible in the UI, because "the field has a default" means two very
// different guarantees depending on the type:
//   'native' -> Baserow itself fills it on EVERY creation path (panel, REST
//               API, n8n, batch, Baserow's own UI). Nothing can bypass it.
//   'panel'  -> EDABLO applies it in _apply_create_defaults, so it covers rows
//               created THROUGH THE PANEL only (Raw Data add-row, forms,
//               widgets, bulk-create). A row inserted straight through the
//               Baserow API or by n8n will NOT get it.
// Returns null for a type that cannot carry a default at all.
export function defaultScope(type) {
  if (!DEFAULT_VALUE_TYPES.has(type)) return null;
  return NATIVE_DEFAULT_TYPES.has(type) ? 'native' : 'panel';
}

// T1112: the wording lives in help/registry.js -- this map is a thin adapter so
// the older consumers (the field editor's Default value section, the table-wide
// Default values panel) keep their {native|panel} shape while reading ONE text.
// registry.js is plain data with no imports, so this does not create a cycle.
export const DEFAULT_SCOPE_LABEL = { native: 'All sources', panel: 'edablo only' };
export const DEFAULT_SCOPE_HINT = {
  native: HELP['field.defaultValueAllSources'].long,
  panel: HELP['field.defaultValue'].long,
};
// count/rollup/lookup walk a "through" link field (the relation to aggregate);
// rollup/lookup additionally target a field in the linked table (S2b).
export const COMPUTED_TYPES = new Set(['count', 'rollup', 'lookup']);
// E18-S10: types whose cell renders multiple values that can be alphabetically
// sorted globally (field_meta.sortAlphabetically): attachments, linked records,
// lookups and multi-selects.
export const SORT_ALPHA_TYPES = new Set(['file', 'link_row', 'lookup', 'multiple_select']);
// Baserow rollup aggregations -- VERIFIED against live Baserow 2.2.2 (probe
// 2026-06-14). The registry accepts only sum/avg/min/max/count/every/any
// (median/std_dev/variance/range/earliest_date/latest_date/unique_count do NOT
// exist -> ERROR_INVALID_ROLLUP_FORMULA_FUNCTION; concat is unusable as a rollup
// and was dropped). A valid name can still mismatch the TARGET field type, which
// is what ROLLUP_FNS_BY_UIDT filters below -- so the picker only offers what the
// chosen target accepts instead of letting Baserow reject the combo.
export const ROLLUP_FUNCTIONS = [
  { v: 'sum',     l: 'Sum' },
  { v: 'avg',     l: 'Average' },
  { v: 'min',     l: 'Min' },
  { v: 'max',     l: 'Max' },
  { v: 'count',   l: 'Count' },
  { v: 'every',   l: 'All checked (every)' },
  { v: 'any',     l: 'Any checked (any)' },
  { v: 'join',    l: 'Join text' },   // T709: never a native rollup, always a generated formula
];
// T7-S1 (smart picker): which rollup functions a given TARGET field type accepts.
// Verified combos (probe 2026-06-14): numeric -> sum/avg/min/max/count; orderable
// scalar text/date -> min/max/count; single_select & other non-scalar -> count
// only. boolean -> count/every/any (canonical; no boolean target was available to
// probe, but every/any are Baserow's boolean aggregates). Keyed by uidt =
// modelTypeToUidt(target field's Django model type); unknown -> count only.
const _RFN_NUMERIC = ['sum', 'avg', 'min', 'max', 'count'];
const _RFN_SCALAR  = ['min', 'max', 'count'];   // orderable but non-numeric
const _RFN_BOOL    = ['count', 'every', 'any'];
const ROLLUP_FNS_BY_UIDT = {
  Number: _RFN_NUMERIC, Decimal: _RFN_NUMERIC, Currency: _RFN_NUMERIC,
  Percent: _RFN_NUMERIC, AutoNumber: _RFN_NUMERIC, Rating: _RFN_NUMERIC,
  Duration: _RFN_NUMERIC, Count: _RFN_NUMERIC,
  Text: _RFN_SCALAR, SingleLineText: _RFN_SCALAR, LongText: _RFN_SCALAR,
  Email: _RFN_SCALAR, URL: _RFN_SCALAR, PhoneNumber: _RFN_SCALAR,
  Date: _RFN_SCALAR, CreatedOn: _RFN_SCALAR, CreatedTime: _RFN_SCALAR,
  LastModifiedOn: _RFN_SCALAR, LastModifiedTime: _RFN_SCALAR,
  Checkbox: _RFN_BOOL, Boolean: _RFN_BOOL,
};
// T148: computed target fields (formula/lookup/rollup/count) all report their
// Django model as *field -> modelTypeToUidt collapses every one to 'Formula'/
// 'Lookup'/'Rollup' (NOT in ROLLUP_FNS_BY_UIDT), so the picker used to fall to
// count-only even for a number-result formula. Baserow instead aggregates by the
// formula's RESULT type. The schema endpoint now ships that as field.result_type
// (formula_type; array -> element type). Mirror ROLLUP_FNS_BY_UIDT but keyed on
// that result-type string. Unknown/invalid result -> count only (via fallback).
const _RFN_BY_RESULT_TYPE = {
  number: _RFN_NUMERIC, duration: _RFN_NUMERIC,
  date: _RFN_SCALAR, text: _RFN_SCALAR, char: _RFN_SCALAR, url: _RFN_SCALAR,
  boolean: _RFN_BOOL,
};
const _COMPUTED_MODELS = new Set([
  'formulafield', 'lookupfield', 'rollupfield', 'countfield',
]);
// Allowed rollup functions for a target field. For plain fields the Django model
// type decides (e.g. 'numberfield'); for computed fields the formula RESULT type
// (resultType) decides, so a numeric-result formula offers sum/avg/min/max/count
// instead of count-only. Missing/unknown resultType on a computed field falls
// back to the model-type path (today's behaviour) -> never a regression. Falls
// back to count-only for select/link/file/etc.
export function allowedRollupFns(targetModelType, resultType = null, isArray = false) {
  const fns = _nativeRollupFns(targetModelType, resultType);
  return canJoin({ type: targetModelType, result_type: resultType, result_is_array: isArray }) ? [...fns, 'join'] : fns;
}
function _nativeRollupFns(targetModelType, resultType) {
  if (_COMPUTED_MODELS.has(targetModelType) && resultType) {
    const byResult = _RFN_BY_RESULT_TYPE[resultType];
    if (byResult) return byResult;
  }
  return ROLLUP_FNS_BY_UIDT[modelTypeToUidt(targetModelType)] || ['count'];
}
// T9: does a FilterControl tree carry at least one real condition? Presence of a
// condition is what turns a rollup/count "conditional" — implemented as a
// generated Baserow Formula field instead of a native rollup/count.
export function _filterHasConditions(node) {
  if (!node || !Array.isArray(node.conditions)) return false;
  return node.conditions.some(c => c && (c.type === 'group' ? _filterHasConditions(c) : (c.field && c.operator)));
}
export const DATE_TYPES = new Set(['date', 'created_on', 'last_modified']);
export const OPTION_COLORS = [
  'blue', 'darker-blue', 'cyan', 'darker-cyan', 'green', 'darker-green',
  'yellow', 'darker-yellow', 'orange', 'darker-orange', 'red', 'darker-red',
  'brown', 'darker-brown', 'purple', 'darker-purple', 'pink', 'darker-pink',
  'gray', 'darker-gray',
];
export const DURATION_FORMATS = ['h:mm', 'h:mm:ss', 'h:mm:ss.s', 'h:mm:ss.ss', 'h:mm:ss.sss', 'd h', 'd h:mm', 'd h:mm:ss'];
export const DATE_FORMATS = [['EU', 'European (25/04/2025)'], ['US', 'US (04/25/2025)'], ['ISO', 'ISO (2025-04-25)']];
const _TZ_FALLBACK = [
  'Africa/Abidjan','America/Anchorage','America/Chicago','America/Denver',
  'America/Los_Angeles','America/New_York','America/Sao_Paulo',
  'Asia/Bangkok','Asia/Dubai','Asia/Ho_Chi_Minh','Asia/Jerusalem',
  'Asia/Kolkata','Asia/Seoul','Asia/Shanghai','Asia/Singapore','Asia/Tokyo',
  'Atlantic/Azores','Australia/Sydney',
  'Europe/Amsterdam','Europe/Athens','Europe/Berlin','Europe/Bucharest',
  'Europe/Copenhagen','Europe/Dublin','Europe/Helsinki','Europe/Istanbul',
  'Europe/Kiev','Europe/Lisbon','Europe/London','Europe/Madrid',
  'Europe/Moscow','Europe/Oslo','Europe/Paris','Europe/Prague',
  'Europe/Rome','Europe/Stockholm','Europe/Vienna','Europe/Warsaw','Europe/Zurich',
  'Pacific/Auckland','Pacific/Honolulu','UTC',
];
export const IANA_TZ_OPTIONS = (() => {
  const zones = (() => { try { return Intl.supportedValuesOf('timeZone'); } catch { return _TZ_FALLBACK; } })();
  return zones.map(z => ({ value: z, label: z }));
})();
// Baserow 2.2.2 stores number_separator as a combined thousands+decimal ENUM
// token (verified live: SPACE_PERIOD / SPACE_COMMA / COMMA_PERIOD in the DB), and
// the display formatter (columnHelpers.fmtNumber) switches on exactly these tokens.
// The old raw-char values ('' ',' '.' ' ') matched NEITHER storage nor the
// formatter -> the dropdown never reflected the saved value and a picked option
// wrote a bad string. Enum tokens now round-trip for Number AND numeric-formula
// fields. Empty = no thousands grouping (field decimal mark only).
export const NUMBER_SEPARATORS = [
  ['', 'None (1000.00)'],
  ['COMMA_PERIOD', 'Comma / period (1,000.00)'],
  ['PERIOD_COMMA', 'Period / comma (1.000,00)'],
  ['SPACE_PERIOD', 'Space / period (1 000.00)'],
  ['SPACE_COMMA', 'Space / comma (1 000,00)'],
];
// Legacy (pre E18-S9): native Baserow rating colour/style catalogs. The panel
// renderer ignores native style/color (the glyph lives in field_meta) and no UI
// consumes these anymore — retained verbatim for the historical record; safe to
// drop in a dedicated cleanup once confirmed unused repo-wide.

let _optSeq = 0;
export const _optKey = () => 'opt_' + (++_optSeq) + '_' + Math.random().toString(36).slice(2, 7);

// Source field types whose values are preserved when converting to a single/
// multiple select. Covers scalars plus scalar-result computed fields (count, and
// formula/rollup whose result is a scalar). The distinct-values endpoint returns
// the EXACT options the conversion will create for each (raw ::text for non-dates,
// to_char display for date results) and the pre-fill effect seeds the options
// editor with them; for a non-preservable computed result the endpoint ships no
// values, so the editor simply stays empty.
export const _PRESERVABLE_SELECT_SRC = new Set(['text', 'long_text', 'email', 'url', 'phone_number', 'number', 'date', 'boolean', 'rating', 'duration', 'count', 'formula', 'rollup']);

// T24: field types whose model the AI-fill engine supports (mirror of backend
// _FILL_SUPPORTED_MODELS). The AI-fill config section only renders for these.
export const AI_FILL_SUPPORTED = new Set(['text', 'long_text', 'email', 'url', 'phone_number', 'number', 'date', 'single_select']);
// T971 S2: the panel label became a CLASS. The old style object pinned
// fontSize:11 inline (58 sites); the class rides the text-2xs token, so the
// meta size now lives in tailwind.config only. letterSpacing 0.03em unified
// to tracking-wide (0.025em) -- the spelling MenuLabel and StepCards' labelCls
// already use, an imperceptible tightening that ends a third tracking value.
export const lblCls = 'text-2xs font-semibold uppercase tracking-wide text-fg-muted';
// Section eyebrow: same metrics, accent voice, natural tracking (the old
// spread variant `{...lblStyle, color: ACCENT, letterSpacing: 0}`).
export const lblHeadCls = 'text-2xs font-semibold uppercase text-accent';
// T968 S2: metrics come from the DENSITY map (form: h-9/36px, text-sm, px-3) --
// this family was already the form recipe, just spelled with py-2 (~38px), so
// the convergence is a 2px trim. `text-fg` and the softer disabled opacity are
// this catalog's own intent and ride as extras. Imported as mk* because these
// exports keep their historical STRING shape for the whole fieldEditor family.
import { inputCls as mkInputCls, selectCls as mkSelectCls } from '../fieldDensity';
export const inputCls = mkInputCls('form', 'w-full text-fg');
export const selectCls = mkSelectCls('form', 'w-full text-fg disabled:opacity-60');

// T1480: the change-detection baseline, and its defaults BY NAME. They are
// exported because useFieldPrefill builds the snapshot as it walks the payload and
// must merge onto them: `link_row` is the only branch that writes conditionally, so
// a bare object would leave `linkMulti` undefined on every other field type and the
// multi->single warning would compare against nothing. One default, two readers.
export const ORIG_DEFAULTS = {
    type:            null,
    linkFilter:      null,
    allowAddNew:     false,
    addNewFormId:    '',
    linkMulti:       true,
    allowAddOpts:    false,
    addRoles:        [],
    displayLabel:    '',
    displayFieldId:  '',
    linkText:        '',
    displayAsUrl:    false,
    roleAccess:      null,
    editRoles:       null,
    webhookSilent:   false,
    aiFill:          null,
    range:           null,
    unique:          false,
    required:        false,
    cbStyle:         null,
    ratStyle:        null,
    selectStyle:     null,
    sortAlpha:       false,
    dateAllowance:   '',   // T2266
    locFlag:         false,
    checklistFlag:   false,   // T701
    renderMode:      'auto',
    maxFiles:        '',
    maxFileMb:       '',
    maxTotalMb:      '',
    progressMax:     '',
    progressStart:   '#ef4444',
    progressEnd:     '#22c55e',
    defaultValue:    null,
};
