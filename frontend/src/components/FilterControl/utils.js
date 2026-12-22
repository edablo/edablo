// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/utils.js

// T2275: choice-dropdown core lives in the import-free sibling ./choiceDrop.js
import { isChoiceDrop, choiceGroup } from './choiceDrop';

// ─── OPERATOR DEFINITIONS ──────────────────────────────────────────────────
// value  = internal key stored in filter JSON (sent to backend)
// label  = UI label (English, matches Baserow UI)
// noValue  = true → no value input rendered
// valueType = 'date_sub'|'boolean'|'number'|'select_single'|'select_multi'|'linked'
//             (absent = plain text input)

export const OPERATORS = {
  text: [
    { value: 'equal',                label: 'is' },
    { value: 'not_equal',            label: 'is not' },
    { value: 'contains',             label: 'contains' },
    { value: 'contains_not',         label: "doesn't contain" },
    { value: 'contains_word',        label: 'contains word' },
    { value: 'doesnt_contain_word',  label: "doesn't contain word" },
    { value: 'starts_with',          label: 'starts with' },
    { value: 'length_is_lower_than', label: 'length is lower than', valueType: 'number' },
    { value: 'empty',                label: 'is empty',     noValue: true },
    { value: 'not_empty',            label: 'is not empty', noValue: true },
  ],
  number: [
    { value: 'equal',                label: 'is' },
    { value: 'not_equal',            label: 'is not' },
    { value: 'higher_than',          label: 'higher than' },
    { value: 'higher_than_or_equal', label: 'higher than or equal' },
    { value: 'lower_than',           label: 'lower than' },
    { value: 'lower_than_or_equal',  label: 'lower than or equal' },
    { value: 'contains',             label: 'contains' },
    { value: 'contains_not',         label: "doesn't contain" },
    { value: 'starts_with',          label: 'starts with' },
    { value: 'is_even_and_whole',    label: 'is even and whole', noValue: true },
    { value: 'empty',                label: 'is empty',     noValue: true },
    { value: 'not_empty',            label: 'is not empty', noValue: true },
  ],
  date: [
    { value: 'date_is',              label: 'is',              valueType: 'date_sub' },
    { value: 'date_is_not',          label: 'is not',          valueType: 'date_sub' },
    { value: 'date_is_before',       label: 'is before',       valueType: 'date_sub' },
    { value: 'date_is_on_or_before', label: 'is on or before', valueType: 'date_sub' },
    { value: 'date_is_after',        label: 'is after',        valueType: 'date_sub' },
    { value: 'date_is_on_or_after',  label: 'is on or after',  valueType: 'date_sub' },
    { value: 'date_is_within',       label: 'is within',       valueType: 'date_sub' },
    { value: 'day_of_month_is',      label: 'day of month is', valueType: 'number' },
    { value: 'contains',             label: 'contains' },
    { value: 'contains_not',         label: "doesn't contain" },
    { value: 'empty',                label: 'is empty',     noValue: true },
    { value: 'not_empty',            label: 'is not empty', noValue: true },
  ],
  boolean: [
    { value: 'boolean',   label: 'is', valueType: 'boolean' },
    { value: 'empty',     label: 'is empty',     noValue: true },
    { value: 'not_empty', label: 'is not empty', noValue: true },
  ],
  singleSelect: [
    { value: 'equal',                    label: 'is',        valueType: 'select_single' },
    { value: 'not_equal',                label: 'is not',    valueType: 'select_single' },
    { value: 'single_select_is_any_of',  label: 'has any of', valueType: 'select_multi' },
    { value: 'single_select_is_none_of', label: 'has none of',valueType: 'select_multi' },
    { value: 'contains',                 label: 'contains' },
    { value: 'contains_not',             label: "doesn't contain" },
    { value: 'contains_word',            label: 'contains word' },
    { value: 'doesnt_contain_word',      label: "doesn't contain word" },
    { value: 'starts_with',              label: 'starts with' },
    { value: 'empty',                    label: 'is empty',     noValue: true },
    { value: 'not_empty',                label: 'is not empty', noValue: true },
  ],
  multiSelect: [
    { value: 'contains',                   label: 'contains' },
    { value: 'contains_not',               label: "doesn't contain" },
    { value: 'contains_word',              label: 'contains word' },
    { value: 'doesnt_contain_word',        label: "doesn't contain word" },
    { value: 'multiple_select_has',        label: 'has any of',       valueType: 'select_multi' },
    { value: 'multiselect_has_all_of',     label: 'has all of',       valueType: 'select_multi' },
    { value: 'multiple_select_has_not',    label: 'has none of',      valueType: 'select_multi' },
    { value: 'multiselect_is_exactly',     label: 'is exactly',       valueType: 'select_multi' },
    { value: 'multiselect_is_not_exactly', label: 'is not exactly',   valueType: 'select_multi' },
    { value: 'multiselect_has_only',       label: 'has only',         valueType: 'select_multi' },
    { value: 'multiselect_count_eq',       label: 'count is',         valueType: 'number' },
    { value: 'multiselect_count_gt',       label: 'count more than',  valueType: 'number' },
    { value: 'multiselect_count_lt',       label: 'count fewer than', valueType: 'number' },
    { value: 'multiselect_count_gte',      label: 'count at least',   valueType: 'number' },
    { value: 'multiselect_count_lte',      label: 'count at most',    valueType: 'number' },
    { value: 'empty',                      label: 'is empty',     noValue: true },
    { value: 'not_empty',                  label: 'is not empty', noValue: true },
  ],
  links: [
    { value: 'link_row_has',            label: 'has any of',       valueType: 'linked' },
    { value: 'link_row_has_all_of',     label: 'has all of',       valueType: 'linked' },
    { value: 'link_row_has_not',        label: 'has none of',      valueType: 'linked' },
    { value: 'link_row_is_exactly',     label: 'is exactly',       valueType: 'linked' },
    { value: 'link_row_is_not_exactly', label: 'is not exactly',   valueType: 'linked' },
    { value: 'link_row_has_only',       label: 'has only',         valueType: 'linked' },
    { value: 'link_row_contains',       label: 'contains' },
    { value: 'link_row_not_contains',   label: "doesn't contain" },
    { value: 'link_count_eq',           label: 'count is',         valueType: 'number' },
    { value: 'link_count_gt',           label: 'count more than',  valueType: 'number' },
    { value: 'link_count_lt',           label: 'count fewer than', valueType: 'number' },
    { value: 'link_count_gte',          label: 'count at least',   valueType: 'number' },
    { value: 'link_count_lte',          label: 'count at most',    valueType: 'number' },
    { value: 'empty',                   label: 'is empty',     noValue: true },
    { value: 'not_empty',               label: 'is not empty', noValue: true },
  ],
  rating: [
    { value: 'equal',                label: 'is' },
    { value: 'not_equal',            label: 'is not' },
    { value: 'higher_than',          label: 'higher than' },
    { value: 'higher_than_or_equal', label: 'higher than or equal' },
    { value: 'lower_than',           label: 'lower than' },
    { value: 'lower_than_or_equal',  label: 'lower than or equal' },
  ],
  uuid: [
    { value: 'equal',     label: 'is' },
    { value: 'not_equal', label: 'is not' },
  ],
  autonumber: [
    { value: 'equal',                label: 'is' },
    { value: 'not_equal',            label: 'is not' },
    { value: 'contains',             label: 'contains' },
    { value: 'contains_not',         label: "doesn't contain" },
    { value: 'higher_than',          label: 'higher than' },
    { value: 'higher_than_or_equal', label: 'higher than or equal' },
    { value: 'lower_than',           label: 'lower than' },
    { value: 'lower_than_or_equal',  label: 'lower than or equal' },
    { value: 'starts_with',          label: 'starts with' },
    { value: 'is_even_and_whole',    label: 'is even and whole', noValue: true },
  ],
  password: [
    { value: 'empty',     label: 'is empty',     noValue: true },
    { value: 'not_empty', label: 'is not empty', noValue: true },
  ],
  formula_text: [
    { value: 'equal',               label: 'is' },
    { value: 'not_equal',           label: 'is not' },
    { value: 'contains',            label: 'contains' },
    { value: 'contains_not',        label: "doesn't contain" },
    { value: 'contains_word',       label: 'contains word' },
    { value: 'doesnt_contain_word', label: "doesn't contain word" },
    { value: 'starts_with',         label: 'starts with' },
    { value: 'empty',               label: 'is empty',     noValue: true },
    { value: 'not_empty',           label: 'is not empty', noValue: true },
  ],
  formula_select: [
    // T985: a FORMULA field whose text result is displayed as a select (T981
    // selectStyle) filters like a single select -- same operators, same option
    // picker. The set operators are resolved SERVER-side against the overlay
    // (filters_sql), so picking the fallback option means "the chip shows this",
    // not "the stored text equals this" -- for a formula returning '' the two are
    // not the same thing and only the first is what the user is asking about.
    // The text operators below stay, and stay literal: they still match the raw
    // stored value, which is what someone reaching for "contains" wants.
    { value: 'equal',                    label: 'is',         valueType: 'select_single' },
    { value: 'not_equal',                label: 'is not',     valueType: 'select_single' },
    { value: 'single_select_is_any_of',  label: 'has any of',  valueType: 'select_multi' },
    { value: 'single_select_is_none_of', label: 'has none of', valueType: 'select_multi' },
    { value: 'contains',                 label: 'contains' },
    { value: 'contains_not',             label: "doesn't contain" },
    { value: 'contains_word',            label: 'contains word' },
    { value: 'doesnt_contain_word',      label: "doesn't contain word" },
    { value: 'starts_with',              label: 'starts with' },
    { value: 'empty',                    label: 'is empty',     noValue: true },
    { value: 'not_empty',                label: 'is not empty', noValue: true },
  ],
  formula_number: [
    { value: 'equal',                label: 'is' },
    { value: 'not_equal',            label: 'is not' },
    { value: 'contains',             label: 'contains' },
    { value: 'contains_not',         label: "doesn't contain" },
    { value: 'higher_than',          label: 'higher than' },
    { value: 'higher_than_or_equal', label: 'higher than or equal' },
    { value: 'lower_than',           label: 'lower than' },
    { value: 'lower_than_or_equal',  label: 'lower than or equal' },
    { value: 'starts_with',          label: 'starts with' },
    { value: 'is_even_and_whole',    label: 'is even and whole', noValue: true },
    { value: 'empty',                label: 'is empty',     noValue: true },
    { value: 'not_empty',            label: 'is not empty', noValue: true },
  ],
  lookup: [
    { value: 'has_empty_value',               label: 'has empty value',              noValue: true },
    { value: 'has_not_empty_value',           label: "doesn't have empty value",     noValue: true },
    { value: 'has_value_equal',               label: 'has value equal' },
    { value: 'has_not_value_equal',           label: "doesn't have value equal" },
    { value: 'has_value_contains',            label: 'has value contains' },
    { value: 'has_not_value_contains',        label: "doesn't have value contains" },
    { value: 'has_value_contains_word',       label: 'has value contains word' },
    { value: 'has_not_value_contains_word',   label: "doesn't have value contains word" },
    { value: 'has_value_length_is_lower_than',label: 'has value length is lower than', valueType: 'number' },
    { value: 'has_value_higher',              label: 'has value higher than',          valueType: 'number' },
    { value: 'has_not_value_higher',          label: "doesn't have value higher than", valueType: 'number' },
    { value: 'has_value_higher_or_equal',     label: 'has value higher or equal',      valueType: 'number' },
    { value: 'has_not_value_higher_or_equal', label: "doesn't have value higher or equal", valueType: 'number' },
    { value: 'has_value_lower',               label: 'has value lower than',           valueType: 'number' },
    { value: 'has_not_value_lower',           label: "doesn't have value lower than",  valueType: 'number' },
    { value: 'has_value_lower_or_equal',      label: 'has value lower or equal',       valueType: 'number' },
    { value: 'has_not_value_lower_or_equal',  label: "doesn't have value lower or equal", valueType: 'number' },
    { value: 'has_date_equal',                label: 'has date',                 valueType: 'date_sub' },
    { value: 'has_not_date_equal',            label: "doesn't have date",        valueType: 'date_sub' },
    { value: 'has_date_before',               label: 'has date before',          valueType: 'date_sub' },
    { value: 'has_not_date_before',           label: "doesn't have date before", valueType: 'date_sub' },
    { value: 'has_date_on_or_before',         label: 'has date on or before',    valueType: 'date_sub' },
    { value: 'has_not_date_on_or_before',     label: "doesn't have date on or before", valueType: 'date_sub' },
    { value: 'has_date_after',                label: 'has date after',           valueType: 'date_sub' },
    { value: 'has_not_date_after',            label: "doesn't have date after",  valueType: 'date_sub' },
    { value: 'has_date_on_or_after',          label: 'has date on or after',     valueType: 'date_sub' },
    { value: 'has_not_date_on_or_after',      label: "doesn't have date on or after", valueType: 'date_sub' },
    { value: 'has_date_within',               label: 'has date within',          valueType: 'date_sub' },
    { value: 'has_not_date_within',           label: "doesn't have date within", valueType: 'date_sub' },
    { value: 'has_any_select_option_equal',   label: 'has any of',      valueType: 'select_multi' },
    { value: 'has_not_select_option_equal',   label: 'has none of', valueType: 'select_multi' },
    { value: 'empty',                         label: 'is empty',     noValue: true },
    { value: 'not_empty',                     label: 'is not empty', noValue: true },
  ],
  // T1019: a lookup whose TARGET is a select. The generic `lookup` list above is
  // 30 operators wide and most of it is nonsense for a select value ("has date
  // after", "has value higher than", "has value length is lower than"), while
  // the only two ops that speak select sit at positions 29 and 30. Same signal
  // as formula_select: the field carries `options`, so it gets the select
  // vocabulary -- and has_value_equal/has_not_value_equal move to select_single
  // so the value editor is the coloured option picker instead of a box the
  // label has to be retyped into by hand. Every op here is one filters_sql can
  // actually run on a select lookup: anyof/nanyof match the option value inside
  // the jsonb array, the rest go through the element-wise text path
  // (COALESCE(elem->'value'->>'value', elem->>'value')).
  lookup_select: [
    { value: 'has_any_select_option_equal', label: 'has any of',                valueType: 'select_multi' },
    { value: 'has_not_select_option_equal', label: 'has none of',               valueType: 'select_multi' },
    { value: 'has_value_equal',             label: 'has value equal',           valueType: 'select_single' },
    { value: 'has_not_value_equal',         label: "doesn't have value equal",  valueType: 'select_single' },
    { value: 'has_value_contains',          label: 'has value contains' },
    { value: 'has_not_value_contains',      label: "doesn't have value contains" },
    { value: 'has_empty_value',             label: 'has empty value',           noValue: true },
    { value: 'has_not_empty_value',         label: "doesn't have empty value",  noValue: true },
    { value: 'empty',                       label: 'is empty',     noValue: true },
    { value: 'not_empty',                   label: 'is not empty', noValue: true },
  ],
  file: [
    { value: 'filename_contains',  label: 'filename contains' },
    { value: 'has_file_type',      label: 'has file type',      valueType: 'file_type' },
    { value: 'files_lower_than',   label: 'files lower than',   valueType: 'number' },
    { value: 'empty',              label: 'is empty',           noValue: true },
    { value: 'not_empty',          label: 'is not empty',       noValue: true },
  ],
  collaborators: [
    { value: 'user_is',     label: 'has',              valueType: 'user' },
    { value: 'user_is_not',     label: "doesn't have",     valueType: 'user' },
    { value: 'user_is_exactly', label: 'is exactly',       valueType: 'user' },
    { value: 'empty',           label: 'is empty',         noValue: true },
    { value: 'not_empty',   label: 'is not empty',     noValue: true },
  ],
  userSingle: [
    { value: 'user_is',     label: 'is',     valueType: 'user' },
    { value: 'user_is_not', label: 'is not', valueType: 'user' },
  ],
};

// ─── FIELD KIND ─────────────────────────────────────────────────────────────
export function getFieldKind(uidt) {
  const map = {
    SingleLineText: 'text', LongText: 'text', Email: 'text', URL: 'text', PhoneNumber: 'text',
    Decimal: 'number', Number: 'number', Currency: 'number', Percent: 'number', Duration: 'number',
    Date: 'date', DateTime: 'date', CreatedTime: 'date', LastModifiedTime: 'date',
    Checkbox: 'boolean',
    SingleSelect: 'singleSelect',
    MultiSelect: 'multiSelect',
    Links: 'links', LinkToAnotherRecord: 'links',
    Attachment: 'file', file: 'file',
    Rating: 'rating',
    Formula: 'formula_text',
    FormulaNumber: 'formula_number',
    FormulaDate: 'date',
    FormulaBoolean: 'boolean',
    Lookup: 'lookup',
    Count: 'formula_number', Rollup: 'formula_number',
    AutoNumber: 'autonumber',
    UUID: 'uuid',
    Password: 'password',
    MultipleCollaborators: 'collaborators', CreatedBy: 'userSingle', LastModifiedBy: 'userSingle',
  };
  return map[uidt] || 'text';
}

export function getOperators(uidt, field = null) {
  // T985: a formula field carries `options` ONLY when applyFieldMeta synthesised
  // them from a T981 selectStyle overlay -- native formulas have none. So the
  // presence of options on a Formula IS the signal, which means every caller that
  // already hands over a field object (filter builder, dropdown config, section
  // filters, the end-user dropdown's fieldMeta) gets the select vocabulary for
  // free, without a selectStyle key having to travel through widget configs.
  if (uidt === 'Formula' && field?.options?.length) return OPERATORS.formula_select;
  const kind = getFieldKind(uidt);
  // T1019: the same signal reads a LOOKUP of a select. router_baserow_schema
  // fills `options` from the target field only when the looked-up field IS a
  // SingleSelect/MultiSelect, so their presence identifies a select lookup
  // without a second flag having to travel through widget configs.
  if (kind === 'lookup' && field?.options?.length) return OPERATORS.lookup_select;
  return OPERATORS[kind] || OPERATORS.text;
}

// Field KINDS whose meaningful operators the conditional-rollup formula compiler
// can express. T158 added `date` (todate()/today()/year()/month() comparisons)
// and `links` (text-contains over the linked primaries). Still EXCLUDED: lookup,
// file, collaborators, password (no formula path), so FilterControl with
// formulaSafe hides those fields rather than letting the user build a filter that
// won't compile.
export const FORMULA_SAFE_KINDS = new Set([
  'text', 'number', 'boolean', 'singleSelect', 'multiSelect',
  'rating', 'autonumber', 'uuid', 'formula_text', 'formula_number',
  'date', 'links',
]);

// T185: the conditional-rollup formula compiler now covers EVERY date_sub
// token. Baserow 2.3.1 DOES have date_interval() and datetime_format() is a raw
// to_char passthrough (ISO-week keys IYYY/IW work) -- both verified empirically
// on the live instance -- so relative offsets and week/month/year periods stay
// live on recompute (T158's "no date_interval" assumption was wrong). Keep this
// list in sync with DATE_SUB_OPTIONS below and conditional_rollup._date_expr.
export const FORMULA_SAFE_DATE_TOKENS = new Set([
  'today', 'yesterday', 'tomorrow',
  'one_week_ago', 'last_week', 'this_week', 'next_week',
  'one_month_ago', 'last_month', 'this_month', 'next_month',
  'one_year_ago', 'last_year', 'this_year', 'next_year',
  'days_ago', 'days_from_now', 'weeks_ago', 'weeks_from_now',
  'months_ago', 'months_from_now', 'years_ago', 'years_from_now',
  'exact_date',
]);

// T158: operator list for a field in formulaSafe mode. Only the two new kinds are
// narrowed — links drop `is exactly` (an id-set match, not expressible as a
// formula) and date drops the free-text contains ops; every other kind keeps its
// full list (the backend still reports anything it cannot compile as unsupported).
// Every node needs an `id` (React key, SortableContext item, findItem handle). A
// tree from OUTSIDE the builder (T947 upgrade, paste, API) may lack one: id-less rows
// collide on key `undefined` and an edit lands on the wrong row. Returns the SAME
// object when nothing was missing. T2422: a missing id is derived from the row's
// place (`auto_1_0`), never random -- this runs on every render, and a random key
// re-mounted the whole group in a loop.
export function ensureIds(node) {
  if (!node || !Array.isArray(node.conditions)) return node;
  const taken = new Set(), kids = (n) => n.conditions || [];
  const collect = (n) => kids(n).forEach((c) => { if (c?.id) taken.add(String(c.id)); if (c?.type === 'group') collect(c); });
  collect(node);
  let changed = false;
  const walk = (n, path) => ({ ...n, conditions: n.conditions.map((c, i) => {
    if (!c) return c;
    const here = path + '_' + i, withKids = (c.type === 'group' && Array.isArray(c.conditions)) ? walk(c, here) : c;
    if (withKids.id) return withKids;
    let id = 'auto' + here;
    while (taken.has(id)) id += 'x';   // never take an id another row carries
    taken.add(id); changed = true; return { ...withKids, id };
  }) });
  const out = walk(node, '');
  return changed ? out : node;
}

export function formulaSafeOperators(uidt) {
  const kind = getFieldKind(uidt);
  const ops = getOperators(uidt);
  if (kind === 'links') {
    // rollup (formula) can only express these link ops; the richer set/count
    // operators exist in normal (server-side) filters only.
    const rollupOk = new Set(['link_row_has', 'link_row_has_not', 'link_row_contains', 'link_row_not_contains', 'empty', 'not_empty']);
    return ops.filter(o => rollupOk.has(o.value));
  }
  if (kind === 'date')  return ops.filter(o => o.value !== 'contains' && o.value !== 'contains_not');
  if (kind === 'multiSelect') {
    // the richer set/count multi-select operators are normal (server-side)
    // filters only; the rollup formula path keeps has any of / none of / text.
    const msNew = new Set(['multiselect_has_all_of', 'multiselect_is_exactly', 'multiselect_is_not_exactly', 'multiselect_has_only', 'multiselect_count_eq', 'multiselect_count_gt', 'multiselect_count_lt', 'multiselect_count_gte', 'multiselect_count_lte']);
    return ops.filter(o => !msNew.has(o.value));
  }
  return ops;
}

// ─── DATE SUB-VALUE OPTIONS (shown when valueType === 'date_sub') ────────────
export const DATE_SUB_OPTIONS = [
  { value: 'today',           label: 'today',           needsN: false },
  { value: 'yesterday',       label: 'yesterday',       needsN: false },
  { value: 'tomorrow',        label: 'tomorrow',        needsN: false },
  // T884: `one_* ago` is a single DAY (today minus one week/month/year); the
  // `last_*` trio is the CALENDAR PERIOD before the current one, mirroring
  // this_*/next_*. Two different notions, both kept — saved filters unchanged.
  // T886: the "(that day)" suffix carries that distinction in the UI. Only the
  // POINT tokens are marked; the periods read as periods already, and marking
  // every row would just add noise. Labels are presentation only — the stored
  // token values never change.
  { value: 'one_week_ago',    label: 'one week ago (that day)',  needsN: false },
  { value: 'last_week',       label: 'last week',       needsN: false },
  { value: 'this_week',       label: 'this week',       needsN: false },
  { value: 'next_week',       label: 'next week',       needsN: false },
  { value: 'one_month_ago',   label: 'one month ago (that day)', needsN: false },
  { value: 'last_month',      label: 'last month',      needsN: false },
  { value: 'this_month',      label: 'this month',      needsN: false },
  { value: 'next_month',      label: 'next month',      needsN: false },
  { value: 'one_year_ago',    label: 'one year ago (that day)',  needsN: false },
  { value: 'last_year',       label: 'last year',       needsN: false },
  { value: 'this_year',       label: 'this year',       needsN: false },
  { value: 'next_year',       label: 'next year',       needsN: false },
  { value: 'days_ago',        label: 'days ago',        needsN: true },
  { value: 'days_from_now',   label: 'days from now',   needsN: true },
  { value: 'weeks_ago',       label: 'weeks ago',       needsN: true },
  { value: 'weeks_from_now',  label: 'weeks from now',  needsN: true },
  { value: 'months_ago',      label: 'months ago',      needsN: true },
  { value: 'months_from_now', label: 'months from now', needsN: true },
  { value: 'years_ago',       label: 'years ago',       needsN: true },
  { value: 'years_from_now',  label: 'years from now',  needsN: true },
  { value: 'exact_date',      label: 'exact date',      needsN: false, isExact: true },
];

// Parse sub-value string → [subToken, nOrDate]
// Formats: "today", "days_ago::3", "exact_date::2026-05-15" -- the separator is
// DOUBLE colon, here and in backend/date_tokens.py split_token(). One wire, one
// spelling: a single colon here would read as a different token and be dropped.
export function parseSubValue(v) {
  if (!v) return ['today', '']; 
  const col = v.indexOf('::');
  if (col !== -1) return [v.slice(0, col), v.slice(col + 2)];
  return [v, ''];
}

export function buildSubValue(sub, nOrDate) {
  if (!nOrDate) return sub;
  return sub + '::' + nOrDate;
}

// T2040: "exact date" picked, day not typed yet. buildSubValue('exact_date', '')
// is the bare token, and a dropdown applies on every change, so the bare token
// went out on the wire as the VALUE of eq/lte/gte on a Date column. The backend
// drops a value that is not a day (filters_sql._date_cmp, loudly) and the filter
// became WIDER than the screen said -- the kitchen dashboard listed every order
// instead of the day's (25 GlitchTip issues on LIVE in one evening). A day-less
// exact_date is "no value yet", and is treated like an empty value everywhere
// a value is read, instead of each reader learning the sentinel on its own.
const isDaylessExactDate = (v) => typeof v === 'string' && /^exact_date(::\s*)?$/.test(v.trim());

// ─── RESOLVE DATE VALUE TO ISO STRING ───────────────────────────────────────
export function resolveDateValue(v) {
  if (!v || isDaylessExactDate(v)) return '';   // T2040: no day -> no date, never the raw token
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const fmt  = d => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };
  const addD = (base, n) => { const d = new Date(base); d.setDate(d.getDate() + n); return d; };
  const addM = (base, n) => { const d = new Date(base); d.setMonth(d.getMonth() + n); return d; };
  const addY = (base, n) => { const d = new Date(base); d.setFullYear(d.getFullYear() + n); return d; };
  const monday = (base) => { const d = new Date(base); const wd = d.getDay(); d.setDate(d.getDate() - wd + (wd === 0 ? -6 : 1)); return d; };

  // exact_date::2026-05-15
  if (v.startsWith('exact_date::')) return v.slice(12);

  // N-based: token::N
  const col = v.indexOf('::');
  if (col !== -1) {
    const tok = v.slice(0, col);
    const n   = parseInt(v.slice(col + 2)) || 1;
    const nMap = {
      days_ago:       () => fmt(addD(today, -n)),
      days_from_now:  () => fmt(addD(today, n)),
      weeks_ago:      () => fmt(addD(today, -n * 7)),
      weeks_from_now: () => fmt(addD(today, n * 7)),
      months_ago:     () => fmt(addM(today, -n)),
      months_from_now:() => fmt(addM(today, n)),
      years_ago:      () => fmt(addY(today, -n)),
      years_from_now: () => fmt(addY(today, n)),
    };
    if (nMap[tok]) return nMap[tok]();
    return v;
  }

  const named = {
    today:        () => fmt(today),
    yesterday:    () => fmt(addD(today, -1)),
    tomorrow:     () => fmt(addD(today, 1)),
    one_week_ago: () => fmt(addD(today, -7)),
    last_week:    () => fmt(addD(monday(today), -7)),
    this_week:    () => fmt(monday(today)),
    next_week:    () => fmt(addD(monday(today), 7)),
    one_month_ago:() => fmt(addM(today, -1)),
    last_month:   () => { const d = new Date(today); d.setDate(1); d.setMonth(d.getMonth()-1); return fmt(d); },
    this_month:   () => { const d = new Date(today); d.setDate(1); return fmt(d); },
    next_month:   () => { const d = new Date(today); d.setDate(1); d.setMonth(d.getMonth()+1); return fmt(d); },
    one_year_ago: () => fmt(addY(today, -1)),
    last_year:    () => { const d = new Date(today); d.setFullYear(d.getFullYear()-1); d.setMonth(0); d.setDate(1); return fmt(d); },
    this_year:    () => { const d = new Date(today); d.setMonth(0); d.setDate(1); return fmt(d); },
    next_year:    () => { const d = new Date(today); d.setFullYear(d.getFullYear()+1); d.setMonth(0); d.setDate(1); return fmt(d); },
    // legacy compat
    oneWeekAgo:      () => fmt(addD(today, -7)),
    oneWeekFromNow:  () => fmt(addD(today, 7)),
    oneMonthAgo:     () => fmt(addM(today, -1)),
    oneMonthFromNow: () => fmt(addM(today, 1)),
  };
  if (named[v]) return named[v]();
  return v;
}

// Resolve a date-sub token to an INCLUSIVE [startISO, endISO] range.
// Point tokens (today, exact_date, days_ago::N, one_month_ago, ...) return
// start === end (a single day). Period tokens (this_week/month/year and
// next_week/month/year) return the FULL span of the period, so that "is within"
// and the boundary operators (before / after / on-or-before / on-or-after)
// resolve against the correct edge instead of collapsing the whole period to its
// first day (old bug: "is within this_month" -> lte first-of-month -> matched
// every earlier row). T884 adds the missing PAST periods (last_week/month/year);
// `one_week/month/year ago` stay POINT tokens (today minus one unit).
export function resolveDateRange(v) {
  if (!v) return ['', ''];
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const fmt = d => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };
  const addD = (b, n) => { const d = new Date(b); d.setDate(d.getDate() + n); return d; };
  const monday = (b) => { const d = new Date(b); const wd = d.getDay(); d.setDate(d.getDate() - wd + (wd === 0 ? -6 : 1)); return d; };
  const firstOfMonth = b => { const d = new Date(b); d.setDate(1); return d; };
  const lastOfMonth  = b => new Date(b.getFullYear(), b.getMonth() + 1, 0);

  // T884: month arithmetic ALWAYS from the 1st (addM on a 29th-31st overflows —
  // Aug 31 + 1 month = Oct 1, so the old `addM(today, 1)` skipped September
  // entirely on those days). firstOfMonth first, then shift.
  const shiftMonth = (b, n) => { const d = firstOfMonth(b); d.setMonth(d.getMonth() + n); return d; };
  const tok = v.indexOf('::') !== -1 ? v.slice(0, v.indexOf('::')) : v;
  const ranges = {
    last_week:  () => { const s = addD(monday(today), -7); return [fmt(s), fmt(addD(s, 6))]; },
    this_week:  () => { const s = monday(today);         return [fmt(s), fmt(addD(s, 6))]; },
    next_week:  () => { const s = addD(monday(today), 7); return [fmt(s), fmt(addD(s, 6))]; },
    last_month: () => { const b = shiftMonth(today, -1);  return [fmt(b), fmt(lastOfMonth(b))]; },
    this_month: () => [fmt(firstOfMonth(today)), fmt(lastOfMonth(today))],
    next_month: () => { const b = shiftMonth(today, 1);   return [fmt(b), fmt(lastOfMonth(b))]; },
    last_year:  () => [`${today.getFullYear() - 1}-01-01`, `${today.getFullYear() - 1}-12-31`],
    this_year:  () => [`${today.getFullYear()}-01-01`,     `${today.getFullYear()}-12-31`],
    next_year:  () => [`${today.getFullYear() + 1}-01-01`, `${today.getFullYear() + 1}-12-31`],
  };
  if (ranges[tok]) return ranges[tok]();

  // Everything else is a single day (reuse the point resolver).
  const p = resolveDateValue(v);
  return [p, p];
}

// Resolve a date-sub token for the "is within" OPERATOR to an inclusive
// [startISO, endISO] span. Duration tokens (days/weeks/months/years ago &
// from_now, and one_week/month/year ago) span from that offset TO/FROM today
// (Airtable "the past / the next N ..."). Calendar-period tokens (last/this/next
// week/month/year) span their period — they fall through to resolveDateRange,
// which is the ONE place a period's edges are computed. True single-day tokens (today / yesterday
// / tomorrow / exact_date) stay a single day. Only "is within" uses this; the
// boundary operators keep resolveDateRange's point semantics for the same tokens
// (e.g. "is after months ago: 3" = date > the single day 3 months ago).
export function resolveWithinRange(v) {
  if (!v) return ['', ''];
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const fmt = d => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };
  const addD = (b, n) => { const d = new Date(b); d.setDate(d.getDate() + n); return d; };
  const addM = (b, n) => { const d = new Date(b); d.setMonth(d.getMonth() + n); return d; };
  const addY = (b, n) => { const d = new Date(b); d.setFullYear(d.getFullYear() + n); return d; };
  const todayStr = fmt(today);

  const col = v.indexOf('::');
  const tok = col !== -1 ? v.slice(0, col) : v;
  const n   = col !== -1 ? (parseInt(v.slice(col + 2)) || 1) : 1;

  // [today - X, today] — "within the past X"
  const agoMap = {
    days_ago:      () => fmt(addD(today, -n)),
    weeks_ago:     () => fmt(addD(today, -n * 7)),
    months_ago:    () => fmt(addM(today, -n)),
    years_ago:     () => fmt(addY(today, -n)),
    one_week_ago:  () => fmt(addD(today, -7)),
    one_month_ago: () => fmt(addM(today, -1)),
    one_year_ago:  () => fmt(addY(today, -1)),
  };
  if (agoMap[tok]) return [agoMap[tok](), todayStr];

  // [today, today + X] — "within the next X"
  const fwdMap = {
    days_from_now:   () => fmt(addD(today, n)),
    weeks_from_now:  () => fmt(addD(today, n * 7)),
    months_from_now: () => fmt(addM(today, n)),
    years_from_now:  () => fmt(addY(today, n)),
  };
  if (fwdMap[tok]) return [todayStr, fwdMap[tok]()];

  // period tokens & single-day tokens: standard boundary/point resolution
  return resolveDateRange(v);
}

// ─── OPERATOR → BACKEND OP MAPPING ──────────────────────────────────────────
const OP_TO_BACKEND = {
  equal:                      'eq',
  not_equal:                  'neq',
  contains:                   'like',
  contains_not:               'unlike',
  contains_word:              'like_word',
  doesnt_contain_word:        'unlike_word',
  length_is_lower_than:       'length_lt',
  empty:                      'empty',
  not_empty:                  'not_empty',
  higher_than:                'gt',
  higher_than_or_equal:       'gte',
  lower_than:                 'lt',
  lower_than_or_equal:        'lte',
  is_even_and_whole:          'is_even_and_whole',
  starts_with:                'starts_with',
  boolean:                    'boolean',
  single_select_is_any_of:    'anyof',
  single_select_is_none_of:   'nanyof',
  // T1155: these used to collapse onto 'like'/'unlike', which on a MultiSelect
  // reached the generic text branch and threw `column "field_N" does not exist`
  // -- a Baserow multiple-select is an M2M junction with no column on the row
  // table. They now keep their own names, matched by option id in the junction
  // branch of filters_sql. `contains` still maps to 'like' and is matched there
  // against the option LABEL, which is what the chip on screen shows.
  multiple_select_has:        'multiselect_has_any_of',
  multiple_select_has_not:    'multiselect_has_none_of',
  link_row_has:               'link_row_has',
  link_row_has_not:           'link_row_has_not',
  link_row_contains:          'link_row_contains',
  link_row_not_contains:      'link_row_not_contains',
  date_is:              'eq',
  date_is_not:          'neq',
  date_is_before:       'lt',
  date_is_on_or_before: 'lte',
  date_is_after:        'gt',
  date_is_on_or_after:  'gte',
  date_is_within:       'lte',
  day_of_month_is:      'day_of_month',
  multiple_collaborators_has:     'like',
  multiple_collaborators_has_not: 'unlike',
  user_is:                        'user_is',
  user_is_not:                    'user_is_not',
  user_is_exactly:                'user_is_exactly',
  link_row_is_exactly:            'link_row_is_exactly',
  filename_contains:              'filename_contains',
  has_file_type:                  'has_file_type',
  files_lower_than:               'files_lower_than',
  // T185: pass-through so the SQL side can tell "SOME element is empty" from
  // the array-level empty/not_empty (previously both collapsed to 'empty' and
  // the generic text branch never matched a jsonb column anyway).
  has_empty_value:          'has_empty_value',
  has_not_empty_value:      'has_not_empty_value',
  has_value_equal:          'eq',
  has_not_value_equal:      'neq',
  has_value_contains:       'like',
  has_not_value_contains:   'unlike',
  has_value_contains_word:  'like_word',
  has_not_value_contains_word: 'unlike_word',
  has_value_length_is_lower_than: 'length_lt',
  has_any_select_option_equal:  'anyof',
  has_not_select_option_equal:  'nanyof',
};

// ─── BUILD BACKEND FILTER JSON ───────────────────────────────────────────────
export function toWhereString(filter) {
  if (!filter || !filter.conditions || !filter.conditions.length) return '';
  const obj = _buildGroup(filter);
  if (!obj.filters.length && !obj.groups.length) return '';
  return JSON.stringify(obj);
}

function _buildGroup(filter) {
  const filters = [];
  const groups  = [];
  for (const c of filter.conditions) {
    if (c.type === 'group') {
      const g = _buildGroup(c);
      if (g.filters.length || g.groups.length) groups.push(g);
    } else {
      const f = _condToFilter(c);
      if (f) filters.push(f);
    }
  }
  return { filter_type: (filter.logicalOperator || 'and').toUpperCase(), filters, groups };
}

function _condToFilter(c) {
  if (!c.field || !c.operator) return null;
  const frontendOp = c.operator;
  const backendOp  = OP_TO_BACKEND[frontendOp] || frontendOp;
  const kind       = getFieldKind(c.fieldUidt || '');

  // noValue operators
  if (backendOp === 'empty' || backendOp === 'not_empty') {
    return { field: c.field, type: backendOp, value: '' };
  }
  if (frontendOp === 'has_empty_value' || frontendOp === 'has_not_empty_value') {
    return { field: c.field, type: frontendOp, value: '', fieldUidt: c.fieldUidt };
  }
  if (frontendOp === 'is_even_and_whole') {
    return { field: c.field, type: 'is_even_and_whole', value: '' };
  }

  // boolean
  if (frontendOp === 'boolean') {
    return { field: c.field, type: 'boolean', value: c.value || 'true', fieldUidt: c.fieldUidt };
  }

  // Date multistep operators — resolve sub-value to ISO date
  if (kind === 'date' && frontendOp.startsWith('date_')) {
    const fld = c.field, uidt = c.fieldUidt;
    const leaf = (type, value) => ({ field: fld, type, value, fieldUidt: uidt });
    // Range operators emit a nested group; the backend (filters_sql.py) handles
    // {type:'group'} entries inside `filters` and joins them under their own
    // filter_type. A collapsed single day (start===end) emits one leaf so saved
    // point filters keep byte-identical behaviour.
    const range = (logic, a, b) => ({ type: 'group', filter_type: logic, filters: [a, b], groups: [] });

    // "is within" is the only operator whose duration tokens (X ago / X from
    // now) mean a span reaching TO/FROM today (Airtable). It uses its own
    // resolver; every other operator keeps point/period semantics.
    if (frontendOp === 'date_is_within') {
      const [ws, we] = resolveWithinRange(c.value || 'today');
      if (!ws || !we) return null;
      return ws === we ? leaf('eq', ws)
                       : range('AND', leaf('gte', ws), leaf('lte', we));
    }

    const [start, end] = resolveDateRange(c.value || 'today');
    if (!start || !end) return null;
    switch (frontendOp) {
      case 'date_is_before':       return leaf('lt',  start);   // strictly before period start
      case 'date_is_on_or_after':  return leaf('gte', start);   // on/after period start
      case 'date_is_after':        return leaf('gt',  end);     // strictly after period end
      case 'date_is_on_or_before': return leaf('lte', end);     // on/before period end
      case 'date_is':                                           // date falls within the period
        return start === end ? leaf('eq', start)
                             : range('AND', leaf('gte', start), leaf('lte', end));
      case 'date_is_not':                                       // date falls outside the period
        return start === end ? leaf('neq', start)
                             : range('OR', leaf('lt', start), leaf('gt', end));
      default:
        return leaf(backendOp, start);
    }
  }

  // Lookup date operators (has_date_* / has_not_date_*, T185): resolve the
  // date_sub token to an inclusive 'startISO|endISO' span per request (so a
  // saved relative token stays relative), mirroring the main date operators'
  // point/period/within semantics; the SQL side compares per array element.
  if (kind === 'lookup' && (frontendOp.startsWith('has_date_') || frontendOp.startsWith('has_not_date_'))) {
    const within = frontendOp.endsWith('_within');
    const [ls, le] = within ? resolveWithinRange(c.value || 'today') : resolveDateRange(c.value || 'today');
    if (!ls || !le) return null;
    return { field: c.field, type: frontendOp, value: ls + '|' + le, fieldUidt: c.fieldUidt };
  }

  // day_of_month
  if (frontendOp === 'day_of_month_is') {
    if (!c.value) return null;
    return { field: c.field, type: 'day_of_month', value: String(c.value), fieldUidt: c.fieldUidt };
  }

  // Link row COUNT operators take a plain number (cardinality of the relation).
  if (['link_count_eq', 'link_count_gt', 'link_count_lt', 'link_count_gte', 'link_count_lte'].includes(backendOp)) {
    if (c.value === '' || c.value == null) return null;
    return { field: c.field, type: backendOp, value: String(c.value), fieldUidt: c.fieldUidt };
  }
  // Link row SET operators take picker records (JSON [{id,label}]).
  if (['link_row_has', 'link_row_has_all_of', 'link_row_has_not', 'link_row_is_exactly',
       'link_row_is_not_exactly', 'link_row_has_only'].includes(backendOp)) {
    if (!c.value) return null;
    return { field: c.field, type: backendOp, value: c.value, fieldUidt: c.fieldUidt };
  }

  // File field operators
  if (frontendOp === 'filename_contains' || frontendOp === 'has_file_type' || frontendOp === 'files_lower_than') {
    if (!c.value) return null;
    return { field: c.field, type: frontendOp, value: c.value, fieldUidt: c.fieldUidt };
  }

  // Select: parse multi-value (comma separated labels stored in value)
  let value = c.value != null ? String(c.value) : '';

  // SelectPill stores array as JSON string for multi — convert to comma labels
  if (value.startsWith('[')) {
    try {
      const parsed = JSON.parse(value);
      if (Array.isArray(parsed)) {
        value = parsed.map(x => (typeof x === 'string' ? x : x.label || x.title || '' )).filter(Boolean).join(',');
      }
    } catch { value = ''; }
  }

  if (!value) return null;
  return { field: c.field, type: backendOp, value, fieldUidt: c.fieldUidt };
}

export const genId = () => 'f' + Math.random().toString(36).slice(2, 7);

// ─── TREE HELPERS ─── moved to ./treeHelpers.js (T2036; stampFieldLabels T2275), re-exported unchanged
export { buildItemGroupMap, findItem, removeItem, insertAfter, reorderInGroup, stampFieldLabels } from './treeHelpers';
// T2275: CHOICE dropdown core (named options, each a condition set) -- ./choiceDrop.js
export { CHOICE_CONDITION, isChoiceDrop, choiceOf, choiceGroup } from './choiceDrop';

// ─── DROPDOWN / COMBINE HELPERS ─────────────────────────────────────────────
// Resolve dropdown defs + their {condition,value,disabled} values into a flat
// list of FilterControl condition objects (a choice dropdown adds ONE group, T2275). Shared by the table user-dropdown
// bar, section filters (table/chart WHERE), and StatTile (object post-filter).
export function dropdownsToConditions(dropdowns, values) {
  const conds = [];
  (dropdowns ?? []).forEach(dd => {
    const cur = (values ?? {})[dd.id];
    if (!cur || typeof cur !== 'object' || cur.disabled) return;
    if (isChoiceDrop(dd)) { const g = choiceGroup(dd, cur.value); if (g) conds.push(g); return; }   // T2275: the picked option as ONE group
    const op  = cur.condition;
    const val = cur.value ?? '';
    const noVal = ['empty', 'not_empty'].includes(op);
    // T2040: a day-less exact_date is an empty value, not a filter (isDaylessExactDate).
    if (!noVal && (!val || isDaylessExactDate(val))) return;
    if (dd.rangeEndFieldId) {
      conds.push(...dateRangeConditions(dd, val));
      return;
    }
    conds.push({ id: dd.id, field: dd.fieldId, fieldUidt: dd.fieldUidt ?? '', operator: op, value: val });
  });
  return conds;
}

// T2036: a DATE-RANGE dropdown. Records carry a period in two fields (start =
// dd.fieldId, end = dd.rangeEndFieldId) and the user picks ONE day: the record
// matches when the day lies inside its period. One picked value, two conditions
// -- start <= day AND end >= day -- whatever operator the popover shows, because
// "covers" is the only question this dropdown asks. `workdaysOnly` makes a
// Saturday/Sunday match nothing (a pair no row can satisfy), for businesses that
// deliver Mon-Fri only. Built here, in the one function every dropdown consumer
// already calls (table bar, section filters, pivot, chart, stat tile).
function dateRangeConditions(dd, val) {
  const startUidt = dd.fieldUidt ?? '';
  const endUidt = dd.rangeEndFieldUidt ?? startUidt;
  if (dd.workdaysOnly) {
    const iso = resolveDateValue(String(val));
    const wd = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(iso + 'T12:00:00').getDay() : -1;
    if (wd === 0 || wd === 6) {
      return [
        { id: dd.id, field: dd.fieldId, fieldUidt: startUidt, operator: 'date_is_before', value: val },
        { id: dd.id + '__end', field: dd.fieldId, fieldUidt: startUidt, operator: 'date_is_after', value: val },
      ];
    }
  }
  return [
    { id: dd.id, field: dd.fieldId, fieldUidt: startUidt, operator: 'date_is_on_or_before', value: val },
    { id: dd.id + '__end', field: dd.rangeEndFieldId, fieldUidt: endUidt, operator: 'date_is_on_or_after', value: val },
  ];
}

// Same, returned as a WHERE string (for endpoints that filter by WHERE).
export function dropdownsToWhere(dropdowns, values) {
  const conds = dropdownsToConditions(dropdowns, values);
  if (!conds.length) return '';
  return toWhereString({ logicalOperator: 'and', conditions: conds });
}

// AND-combine several already-built WHERE strings (each a toWhereString JSON)
// into one, wrapping them as AND-ed groups. Empty parts ignored.
export function andWhereStrings(parts) {
  const real = (parts ?? []).filter(Boolean);
  if (!real.length) return '';
  if (real.length === 1) return real[0];
  try {
    const groups = real.map(p => JSON.parse(p));
    return JSON.stringify({ filter_type: 'AND', filters: [], groups });
  } catch { return real[0]; }
}
