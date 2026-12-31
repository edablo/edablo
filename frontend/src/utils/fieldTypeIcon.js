// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/fieldTypeIcon.js — shared field-type → lucide icon mapping
// Used by:
//   • RecordLayoutDesigner.jsx  (returns name string for dynamic IconDisplay)
//   • HeaderRow.jsx             (FieldTypeIcon component, raw-data column headers)
//   • FieldEditorModal.jsx      (type-picker icons — future)
//
// NOTE: this file is .js (not .jsx) so JSX is not available.
// FieldTypeIcon uses React.createElement directly.
// RULES: only icons confirmed to exist in lucide-react@0.383.0.

import { createElement } from 'react';
import {
  Hash, Type, Calendar, CalendarDays, Star, Paperclip, Link2, ExternalLink,
  Search, Clock, CheckSquare, Users, List, Lock,
  ChevronsUpDown, ListChecks, CalendarClock, TextQuote, Mail,
  Phone, SquareFunction, Sigma, Fingerprint, UserPlus, SquareCheck,
  User, Calculator, ListOrdered, MousePointerClick,
} from 'lucide-react';

// Map: lucide component name string → actual component (for FieldTypeIcon).
const ICON_COMPONENTS = {
  Hash, Type, Calendar, CalendarDays, Star, Paperclip, Link2, ExternalLink,
  Search, Clock, CheckSquare, Users, List, Lock,
  ChevronsUpDown, ListChecks, CalendarClock, TextQuote, Mail,
  Phone, SquareFunction, Sigma, Fingerprint, UserPlus, SquareCheck,
  User, Calculator, ListOrdered, MousePointerClick,
};

// Map: Baserow uidt → lucide icon name string.
// The name string is what RecordLayoutDesigner passes to IconDisplay (dynamic).
const TYPE_TO_NAME = {
  // Numeric
  Number: 'Hash', Decimal: 'Hash', Currency: 'Hash', Percent: 'Hash',
  AutoNumber: 'ListOrdered', Count: 'Calculator', UUID: 'Fingerprint',
  // Select
  SingleSelect: 'ChevronsUpDown', MultiSelect: 'ListChecks', MultipleSelect: 'ListChecks',
  // Date / time
  Date: 'Calendar', DateTime: 'CalendarClock',
  CreatedOn: 'Calendar', CreatedTime: 'Calendar',
  LastModifiedOn: 'CalendarDays', LastModifiedTime: 'CalendarDays',
  // Boolean
  Checkbox: 'SquareCheck', Boolean: 'SquareCheck',
  // Text
  TextField: 'Type', Text: 'Type', SingleLineText: 'Type', LongText: 'TextQuote',
  Email: 'Mail', URL: 'ExternalLink', PhoneNumber: 'Phone', Phone: 'Phone',
  // Rating
  Rating: 'Star',
  // Files / links
  Attachment: 'Paperclip',
  LinkToAnotherRecord: 'Link2', Links: 'Link2',
  // Formula / computed
  Formula: 'SquareFunction', FormulaNumber: 'SquareFunction',
  FormulaDate: 'SquareFunction', FormulaBoolean: 'SquareFunction', FormulaButton: 'SquareFunction',
  Rollup: 'Sigma', Lookup: 'Search',
  // Users
  User: 'User', Collaborator: 'User', CreatedBy: 'UserPlus',
  LastModifiedBy: 'User', MultipleCollaborators: 'Users',
  // Time
  Duration: 'Clock',
  // Native button (T2733)
  Button: 'MousePointerClick',
  // Security
  Password: 'Lock',
};

// Map: Baserow uidt → header tint color (Raw Data "type X-ray").
// Values are rgba tints composited over an OPAQUE var(--canvas) base in
// HeaderRow (linear-gradient(tint,tint), var(--canvas)) so sticky/frozen header
// cells never let scrolling columns bleed through. Alpha is mid-strength (not
// faint pastels) so the colours stay clearly distinguishable — including for
// colour-vision-deficient users — and families are spaced in LIGHTNESS (which
// survives all colour-blindness types) as well as hue. The header type ICON is
// the definitive non-colour cue and always disambiguates.
// Keyed by uidt — same keys as TYPE_TO_NAME — so it stays in lock-step with the
// icon map. The accent orange (#f47c20) is deliberately NOT used by any type so
// the tint never reads as "active/selected".
const TYPE_TO_COLOR = {
  // Numeric — teal
  Number: 'rgba(13,148,136,0.32)', Decimal: 'rgba(13,148,136,0.32)',
  Currency: 'rgba(13,148,136,0.32)', Percent: 'rgba(13,148,136,0.32)',
  AutoNumber: 'rgba(20,184,166,0.26)', Duration: 'rgba(8,145,162,0.30)',
  Rating: 'rgba(45,212,191,0.34)',
  // Select — amber
  SingleSelect: 'rgba(217,119,6,0.32)',
  MultiSelect: 'rgba(180,83,9,0.36)', MultipleSelect: 'rgba(180,83,9,0.36)',
  // Date / time — green
  Date: 'rgba(22,163,74,0.30)', DateTime: 'rgba(22,163,74,0.30)',
  CreatedOn: 'rgba(34,197,94,0.24)', CreatedTime: 'rgba(34,197,94,0.24)',
  LastModifiedOn: 'rgba(101,163,13,0.32)', LastModifiedTime: 'rgba(101,163,13,0.32)',
  // Boolean — emerald
  Checkbox: 'rgba(5,150,105,0.32)', Boolean: 'rgba(5,150,105,0.32)',
  // Text — slate; contact — blue
  TextField: 'rgba(100,116,139,0.30)', Text: 'rgba(100,116,139,0.30)',
  SingleLineText: 'rgba(100,116,139,0.30)', LongText: 'rgba(71,85,105,0.34)',
  Email: 'rgba(2,132,199,0.30)', URL: 'rgba(37,99,235,0.32)',
  PhoneNumber: 'rgba(14,165,233,0.30)', Phone: 'rgba(14,165,233,0.30)',
  // Files — brown; links — violet
  Attachment: 'rgba(141,110,99,0.36)',
  LinkToAnotherRecord: 'rgba(139,92,246,0.34)', Links: 'rgba(139,92,246,0.34)',
  // Formula / computed — indigo → purple
  Formula: 'rgba(79,70,229,0.32)', FormulaNumber: 'rgba(79,70,229,0.32)',
  FormulaDate: 'rgba(79,70,229,0.32)', FormulaBoolean: 'rgba(79,70,229,0.32)',
  FormulaButton: 'rgba(79,70,229,0.32)', Button: 'rgba(79,70,229,0.32)',
  Rollup: 'rgba(109,40,217,0.36)', Lookup: 'rgba(147,51,234,0.32)',
  Count: 'rgba(99,102,241,0.32)',
  // Users — rose / pink
  User: 'rgba(225,29,72,0.28)', Collaborator: 'rgba(225,29,72,0.28)',
  CreatedBy: 'rgba(244,63,94,0.24)', LastModifiedBy: 'rgba(219,39,119,0.28)',
  MultipleCollaborators: 'rgba(236,72,153,0.30)',
  // Identity / security — neutral
  UUID: 'rgba(148,163,184,0.32)', Password: 'rgba(120,113,108,0.32)',
};

/**
 * Returns the lucide icon name string for a Baserow field uidt.
 * Kept as a name string (not a component) so RecordLayoutDesigner can
 * pass it directly to <IconDisplay> (dynamic import path).
 *
 * baseUidt (optional): the field's ORIGINAL type before Baserow's
 * result-type override. For computed/identity fields the icon must
 * reflect the chosen field type, not the result type — e.g. a numeric
 * rollup stays Σ (not fx), a date lookup stays the magnifying glass
 * (not a calendar/text icon). For these we prefer baseUidt.
 */
const STABLE_ICON_TYPES = new Set(['Lookup', 'Rollup', 'Count', 'Formula', 'AutoNumber']);

export function fieldTypeIcon(uidt, baseUidt) {
  const t = (baseUidt && STABLE_ICON_TYPES.has(baseUidt)) ? baseUidt : uidt;
  return TYPE_TO_NAME[t] || TYPE_TO_NAME[baseUidt] || 'Type';
}

/**
 * Returns the header tint color (rgba string) for a Baserow field uidt, or null
 * if the type has no tint. Mirrors fieldTypeIcon's "true type" resolution: for
 * computed/identity fields (Lookup/Rollup/Count/Formula/AutoNumber) the colour
 * follows the CHOSEN field type, not Baserow's result-type override — so a
 * formula returning a number is coloured as a formula, never as a number.
 */
export function fieldTypeColor(uidt, baseUidt) {
  const t = (baseUidt && STABLE_ICON_TYPES.has(baseUidt)) ? baseUidt : uidt;
  return TYPE_TO_COLOR[t] || TYPE_TO_COLOR[baseUidt] || null;
}

/**
 * React component: renders a small lucide icon for a Baserow field type.
 * Statically imported → no dynamic-import overhead.
 * Uses createElement (not JSX) since this is a .js file.
 * Usage: <FieldTypeIcon uidt="SingleSelect" size={12} />
 */
export function FieldTypeIcon({ uidt, baseUidt, size, style, className }) {
  const name = fieldTypeIcon(uidt, baseUidt);
  const Ico = ICON_COMPONENTS[name] || Type;
  return createElement(Ico, { size: size ?? 11, style, className });
}

// ── REST type string → icon (for FieldEditorModal type picker) ──────────────
// Maps Baserow REST API field type strings (snake_case) to uidt, then to an
// icon name. Kept separate from TYPE_TO_NAME so the lookup stays unambiguous.
const BR_REST_TO_UIDT = {
  text: 'Text', long_text: 'LongText', url: 'URL', email: 'Email',
  phone_number: 'PhoneNumber', number: 'Number', rating: 'Rating',
  duration: 'Duration', autonumber: 'AutoNumber',
  single_select: 'SingleSelect', multiple_select: 'MultipleSelect',
  boolean: 'Checkbox', date: 'Date', created_on: 'CreatedOn',
  last_modified: 'LastModifiedOn', link_row: 'LinkToAnotherRecord',
  count: 'Count', rollup: 'Rollup', lookup: 'Lookup',
  file: 'Attachment', multiple_collaborators: 'MultipleCollaborators',
  created_by: 'CreatedBy', last_modified_by: 'LastModifiedBy',
  uuid: 'UUID', formula: 'Formula', button: 'Button',
};

/**
 * Returns the lucide icon name string for a Baserow REST field type string
 * (e.g. 'single_select', 'long_text', 'link_row').
 */
export function brFieldTypeIcon(brType) {
  return fieldTypeIcon(BR_REST_TO_UIDT[brType] || '');
}

/**
 * REST field type string (snake_case) → Baserow uidt. Exposed so callers that
 * only have the REST type (e.g. the Raw Data schema) can resolve to the same
 * uidt the grid uses for icons/colours, keeping the legend and the header tint
 * keyed on identical values.
 */

// ── Baserow Django model name → uidt (mirror of router_baserow._TYPE_MAP) ────
// The Raw Data schema endpoint returns the field's Django model name
// (e.g. 'singleselectfield'), not a uidt or REST string. This lets callers that
// only have the model (e.g. FormulaEditor's field dropdown) resolve to the same
// icon the grid headers use. Formula result-type override (number/date/boolean)
// is intentionally ignored — a formula field always shows the fx icon.
const MODEL_TO_UIDT = {
  buttonfield: 'Button',
  textfield: 'SingleLineText', longtextfield: 'LongText', numberfield: 'Decimal',
  booleanfield: 'Checkbox', datefield: 'Date', singleselectfield: 'SingleSelect',
  multipleselectfield: 'MultiSelect', linkrowfield: 'LinkToAnotherRecord',
  filefield: 'Attachment', emailfield: 'Email', urlfield: 'URL',
  phonenumberfield: 'PhoneNumber', ratingfield: 'Rating', formulafield: 'Formula',
  lookupfield: 'Lookup', countfield: 'Count', rollupfield: 'Rollup',
  autonumberfield: 'AutoNumber', durationfield: 'Duration', uuidfield: 'UUID',
  passwordfield: 'Password', createdbyfield: 'CreatedBy',
  lastmodifiedbyfield: 'LastModifiedBy', createdonfield: 'CreatedTime',
  lastmodifiedfield: 'LastModifiedTime', multiplecollaboratorsfield: 'MultipleCollaborators',
};

/**
 * Baserow Django model name → uidt (''). Falls back to the REST bridge so a
 * caller that hands us a REST string still resolves. Pair with <FieldTypeIcon
 * uidt={modelTypeToUidt(model)} /> to render the icon.
 */
export function modelTypeToUidt(model) {
  return MODEL_TO_UIDT[model] || BR_REST_TO_UIDT[model] || '';
}

// ── Baserow Django model name → REST type string ────────────────────────────
// The Raw Data schema endpoint (router_rawdata.get_table_schema) ships the
// field's Django model name ('linkrowfield'), while every type-keyed constant
// in the field editor is keyed on the REST string ('link_row'). Comparing the
// two directly silently matches nothing — that is how DefaultValuesPanel lost
// every link_row / rating / duration / long_text row (T722). ONE bridge here,
// so no caller has to hand-roll the translation again.
const MODEL_TO_BR_TYPE = {
  buttonfield: 'button',
  textfield: 'text', longtextfield: 'long_text', numberfield: 'number',
  booleanfield: 'boolean', datefield: 'date', singleselectfield: 'single_select',
  multipleselectfield: 'multiple_select', linkrowfield: 'link_row',
  filefield: 'file', emailfield: 'email', urlfield: 'url',
  phonenumberfield: 'phone_number', ratingfield: 'rating', formulafield: 'formula',
  lookupfield: 'lookup', countfield: 'count', rollupfield: 'rollup',
  autonumberfield: 'autonumber', durationfield: 'duration', uuidfield: 'uuid',
  passwordfield: 'password', createdbyfield: 'created_by',
  lastmodifiedbyfield: 'last_modified_by', createdonfield: 'created_on',
  lastmodifiedfield: 'last_modified',
  multiplecollaboratorsfield: 'multiple_collaborators',
};

/**
 * Baserow Django model name → REST type string (''). A value that is already a
 * REST string passes through unchanged, so a caller holding either shape can
 * normalise with one call before comparing against the field-editor catalogs.
 */
export function modelTypeToBrType(model) {
  if (MODEL_TO_BR_TYPE[model]) return MODEL_TO_BR_TYPE[model];
  return BR_REST_TO_UIDT[model] ? model : '';
}

/**
 * Header tint color (rgba string|null) for a Baserow REST field type string.
 */

/**
 * React component: icon for a Baserow REST field type string (not uidt).
 * Usage: <FieldTypeIconBr brType="single_select" size={14} />
 */
export function FieldTypeIconBr({ brType, size, style, className }) {
  const name = brFieldTypeIcon(brType);
  const Ico = ICON_COMPONENTS[name] || Type;
  return createElement(Ico, { size: size ?? 11, style, className });
}
