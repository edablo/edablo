// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/formVisibility.js — conditional visibility of record-FORM fields.
//
// T152 gave a form field widget `config.visibleWhen`. T947 replaced its private
// flat dialect with the SAME condition tree the table filters build:
//   { logicalOperator:'and'|'or', conditions:[ leaf | group ] }
//   leaf  = { field:'field_XXXX', operator, value?, fieldUidt? }
//   group = { type:'group', logicalOperator, conditions:[…] }
// Rules saved before T947 are flat — { logic, conditions:[{fieldId, op, value}] }
// — and are upgraded ON READ (upgradeVisibleWhen). Nothing is rewritten on disk
// until the designer edits the rule, so a build that predates T947 keeps reading
// the shape it wrote (Key learning T924: data written with the old dictionary
// does not heal itself, so the reader — not the file — carries the upgrade).
//
// The upgrade is SCHEMA-AWARE on purpose. Legacy `contains` on a Links field
// compared link LABELS; the generic `contains` of a tree compares the stringified
// cell, which for an array of chips is JSON — so it would happily match a record
// id. The uidt therefore picks the token: Links -> link_row_contains,
// MultiSelect -> multiple_select_has, Checkbox -> boolean.
//
// Semantics (Airtable model), unchanged by T947:
// - absent / empty visibleWhen == always visible;
// - a condition whose controller field is itself HIDDEN counts as NOT met, so
//   `and` cascades the dependent hidden while `or` can still show it — computed
//   as a fixpoint, capped;
// - an operator this build does not implement evaluates as MET (fail-open: a
//   rule written by a newer build must never blank a field on an older one).
//   That is `unknownOp:'drop'` below; colour rules keep the opposite default.
//
// The server re-evaluates the same rules on submit (backend/form_visibility.py):
// a hidden field's value is stripped and its `required` is skipped. That module
// is the Python twin of this one and must stay in behavioural lockstep — when a
// case is added to scripts/test_form_visibility.cjs, mirror it there.
import { evalNode, conditionFieldIds } from './conditionEval';
import { VISIBILITY_SAFE_OPS } from '../components/FilterControl/visibilityOps';

// The operator tokens BOTH twins implement for visibility. The set itself lives
// with the rest of the operator vocabulary (FilterControl/visibilityOps), because that is where the picker reads it from — a second
// literal here would be a second dictionary for the same thing, and the one that
// is edited less often silently wins. The Python twin mirrors it in
// backend/form_visibility.py, and backend/scripts/test_visibility_ops_sync.py
// fails the build if the two drift.
export const VISIBILITY_OPS = VISIBILITY_SAFE_OPS;

const LEGACY_VALUELESS = new Set(['empty', 'not_empty']);
const _isMulti = (uidt) => uidt === 'MultiSelect';
const _isLink = (uidt) => uidt === 'Links' || uidt === 'LinkToAnotherRecord';
const _isBool = (uidt) => uidt === 'Boolean' || uidt === 'Checkbox';

// Legacy op -> tree token. `value` and `uidt` participate because the flat
// dialect leaned on the evaluator to guess the shape, and the tree does not.
function legacyOperator(op, value, uidt) {
  if (op === 'empty' || op === 'not_empty') return op;
  if (op === 'eq' || op === 'neq') {
    const positive = op === 'eq';
    if (typeof value === 'boolean' || _isBool(uidt)) return 'boolean';
    if (_isMulti(uidt) || Array.isArray(value)) return positive ? 'multiple_select_has' : 'multiple_select_has_not';
    if (_isLink(uidt)) return positive ? 'link_row_contains' : 'link_row_not_contains';
    return positive ? 'equal' : 'not_equal';
  }
  if (op === 'contains' || op === 'not_contains') {
    const positive = op === 'contains';
    if (_isLink(uidt)) return positive ? 'link_row_contains' : 'link_row_not_contains';
    if (_isMulti(uidt)) return positive ? 'multiple_select_has' : 'multiple_select_has_not';
    return positive ? 'contains' : 'contains_not';
  }
  if (op === 'gt') return 'higher_than';
  if (op === 'gte') return 'higher_than_or_equal';
  if (op === 'lt') return 'lower_than';
  if (op === 'lte') return 'lower_than_or_equal';
  if (op === 'has_any') return 'multiple_select_has';
  if (op === 'has_none') return 'multiple_select_has_not';
  return null;   // not a legacy op — the caller drops the leaf
}

// Tree leaves carry STRINGS: the select / link families read a comma list and
// `boolean` reads 'true'/'false'. A legacy leaf could hold a real boolean, a
// number or an array, so flatten here rather than in the evaluator.
function legacyValue(value, operator) {
  if (operator === 'boolean') return value === true || String(value) === 'true' ? 'true' : 'false';
  if (Array.isArray(value)) return value.map(v => String(v)).join(',');
  if (value == null) return '';
  return String(value);
}

function upgradeLeaf(c, schemaMap) {
  const fid = c?.fieldId;
  const op = c?.op;
  if (typeof fid !== 'string' || !fid || !op) return null;
  const uidt = schemaMap?.[fid]?.uidt || '';
  const operator = legacyOperator(op, c.value, uidt);
  if (!operator) return null;
  const leaf = { field: fid, operator };
  if (uidt) leaf.fieldUidt = uidt;
  if (!LEGACY_VALUELESS.has(op)) leaf.value = legacyValue(c.value, operator);
  return leaf;
}

// Walks a node upgrading any LEGACY leaf it meets and leaving tree leaves alone,
// so a rule that is half-migrated (a pasted tree next to an old condition) still
// evaluates instead of half-vanishing.
function upgradeNode(node, schemaMap) {
  const raw = Array.isArray(node?.conditions) ? node.conditions : [];
  const conditions = [];
  for (const c of raw) {
    if (!c) continue;
    if (c.type === 'group') {
      const g = upgradeNode(c, schemaMap);
      if (g.conditions.length) conditions.push({ ...c, ...g });
      continue;
    }
    if (c.field == null && c.fieldId != null) {
      const leaf = upgradeLeaf(c, schemaMap);
      if (leaf) conditions.push(leaf);
      continue;
    }
    conditions.push(c);
  }
  const logical = node?.logicalOperator != null ? node.logicalOperator : node?.logic;
  return { logicalOperator: String(logical || 'and').toLowerCase() === 'or' ? 'or' : 'and', conditions };
}

// visibleWhen (either dialect) -> canonical tree, or null when the rule carries
// nothing evaluable (which means "always visible", never "hidden").
export function upgradeVisibleWhen(vw, schemaMap = {}) {
  if (!vw || typeof vw !== 'object') return null;
  if (!Array.isArray(vw.conditions) || !vw.conditions.length) return null;
  const tree = upgradeNode(vw, schemaMap);
  return tree.conditions.length ? tree : null;
}

// Field ids a rule READS, in either dialect — the cascade, the designer badge
// (T947 S3) and the dependency reverse index (S2) all ask this question.
export function visibleWhenFieldIds(vw, out = []) {
  return conditionFieldIds(vw, out);
}

// Evaluate one rule against the live draft. `draft` is keyed by field TITLE and
// leaves reference field ids — conditionEval resolves that through schemaMap.
export function evalVisibleWhen(vw, draft, schemaMap = {}, isHiddenController = () => false) {
  const tree = upgradeVisibleWhen(vw, schemaMap);
  if (!tree) return true;
  const res = evalNode(tree, draft || {}, schemaMap, {
    unknownOp: 'drop',
    leafOverride: (c) => (isHiddenController(c?.field) ? false : undefined),
  });
  return res == null ? true : !!res;   // nothing evaluable == always visible
}

// The main entry: Set of field ids ('field_XXXX') currently HIDDEN, given the
// form's flat widget map, the live draft and the schemaMap (id -> {title,uidt}).
export function hiddenFieldIds(formWidgets, draft, schemaMap, maxIter = 10) {
  const rules = new Map();
  Object.values(formWidgets || {}).forEach(w => {
    const vw = w?.type === 'field' ? w.config?.visibleWhen : null;
    const tree = w?.config?.fieldId ? upgradeVisibleWhen(vw, schemaMap) : null;
    if (tree) rules.set(w.config.fieldId, tree);
  });
  const hidden = new Set();
  if (!rules.size) return hidden;
  for (let i = 0; i < maxIter; i++) {
    let changed = false;
    for (const [fid, tree] of rules) {
      const vis = evalVisibleWhen(tree, draft, schemaMap, cfid => hidden.has(cfid));
      if (!vis && !hidden.has(fid)) { hidden.add(fid); changed = true; }
      else if (vis && hidden.has(fid)) { hidden.delete(fid); changed = true; }
    }
    if (!changed) break;
  }
  return hidden;
}
