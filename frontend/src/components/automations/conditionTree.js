// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/conditionTree.js — T142, retargeted to the automation
// RUNTIME language in T1055, and to ANY producer node (not just the trigger) in
// T1056.
// A branch condition is built with the SAME filter builder the tables use
// (components/FilterControl: groups, AND/OR, drag&drop, AI assist). This module
// is the bridge between that filter tree and the raw Baserow formula Baserow
// actually runs on a router branch:
//
//   {logicalOperator:'and', conditions:[{field:'field_9', operator:'equal', value:'Done'}]}
//        <-- compileTree / parseTree -->
//   "equal(concat(get('previous_node.5.field_9'), ''), 'Done')"
//
// ⚠ THE AUTOMATION RUNTIME IS NOT THE FIELD-FORMULA LANGUAGE (T1055, measured on
// Baserow 2.3.3). A table field compiles through contrib/database/formula, where
// `totext()`, `tonumber()` and the operator `<>` exist. An automation service
// resolves through core/formula/registries.formula_runtime_function_registry,
// where NONE of them do. Until T1055 this module emitted the field dialect, so
// EVERY built condition was rejected — and not quietly: since 2.3.x the formula
// is validated when the SERVICE IS SAVED (core/formula/parser/
// formula_validation_visitor.py) and an unknown function raises
// InvalidRuntimeFormula, which Baserow does not catch -> HTTP 500 on save.
//
// The vocabulary this module may emit (each one measured against the live
// registry; anything outside it is a save-time 500 waiting to happen):
//   equal / not_equal / greater_than / greater_than_or_equal /
//   less_than / less_than_or_equal / contains / lower / is_empty /
//   concat / add / and / or / if      … and the infix `=` (but NOT `<>`).
// There is NO not(): a negation is written if(<cond>, false, true).
// There is NO totext()/tonumber(): text is coerced with concat(x, '') and a
// number with add(x, 0).
//
// ⚠ NUMERIC CONDITIONS ARE NOT EMPTY-SAFE, and cannot be made so. add(x, 0)
// raises ValidationError on '' / null / non-numeric text, `if` is EAGER (it
// evaluates both branches, measured), and a raised formula aborts the WHOLE
// workflow run — mid-loop, without rolling back what earlier iterations wrote.
// So a `>` on a column that is blank on some row will break the run. The UI says
// so next to the builder; there is no formula-level guard to add here.
//
// ── SOURCES (T1056) ────────────────────────────────────────────────────────
// A condition reads ONE producer, and the two kinds of producer are addressed
// DIFFERENTLY by the engine:
//   {kind:'node', id}          -> get('previous_node.<id>.field_<fieldId>')
//   {kind:'node', id, list}    -> get('previous_node.<id>.0.field_<fieldId>')
//   {kind:'iter', id, fields}  -> get('current_iteration.<id>.item.<Title>')
// The loop item is keyed by USER FIELD TITLE, not by id (T144 S10, live E2E
// finding), so an 'iter' source needs the field list to translate between the
// tree's `field_123` and the title the engine wants. Titles containing a dot or
// a quote cannot be path-addressed at all — those conditions are reported as
// unsupported rather than compiled into something that silently never matches.
// Nothing persists WHICH source a condition uses: Baserow stores the formula
// only, so parseTreeAny() recognises it by trying each candidate.
//
// Two things Baserow's own filters cannot do and an automation needs:
//   • the right side may be a VARIABLE, not just a constant:
//     value = {kind:'var', expr:"get('previous_node.5.field_7')"} compiles to
//     concat(...)/add(...) on the RIGHT side too — "Status is <the Owner
//     field>", not just "Status is 'Done'". Since T1056 the variable may come
//     from ANY node, not only the one the condition reads.
//   • there is NO sidecar to persist the tree: Baserow stores the formula only,
//     so parseTree() reads the canonical shapes back. A formula we did NOT emit
//     parses to null and the UI stays in raw-formula mode — we never rewrite a
//     hand-written (or AI-written) formula behind the user's back.
//
// Pure: covered by scripts/test_condition_tree.cjs.

import { quoteText, unquoteText } from './formula';

// Baserow FILTER operator names (FilterControl/utils OPERATORS) we can compile.
// Anything else the picker can produce (contains_word, date_*, starts_with,
// is_even_and_whole, length_is_lower_than, …) is reported as
// unsupported rather than silently loosened.
export const SUPPORTED_OPS = new Set([
  'equal', 'not_equal', 'contains', 'contains_not',
  'higher_than', 'higher_than_or_equal', 'lower_than', 'lower_than_or_equal',
  'empty', 'not_empty', 'boolean',
  // T2495
  'single_select_is_any_of', 'single_select_is_none_of', 'multiple_select_has', 'multiple_select_has_not',
  'link_row_has', 'link_row_has_not', 'link_row_contains', 'link_row_not_contains',
]);
// "one of these": any -> its opposite
const ANY = { single_select_is_any_of: 'single_select_is_none_of', multiple_select_has: 'multiple_select_has_not',
  link_row_has: 'link_row_has_not' };
const NONE = Object.fromEntries(Object.entries(ANY).map(([a, b]) => [b, a]));
const LINKS = new Set(['Links', 'LinkToAnotherRecord']);

// T2495 — a Single select value is an OBJECT ({id, color, value}); a Multiple select, a
// link and a lookup are LISTS of such objects. As text they are JSON, so `Status is Done`
// was never true. The option's name is one step deeper; a list joins with commas and an
// empty field gives ''. Saved formulas are repaired by backend/automation_row_refs.py.
export const textSuffix = (uidt) => (uidt === 'SingleSelect' ? '.value'
  : (uidt === 'MultiSelect' || uidt === 'Lookup' || LINKS.has(uidt)) ? '.*.value' : '');
const deeper = (expr, uidt) => expr.replace(/'\)$/, textSuffix(uidt) + "')");

const NUMERIC_UIDT = new Set(['Number', 'Decimal', 'Currency', 'Percent', 'Rating',
  'Duration', 'AutoNumber', 'Count', 'Rollup', 'FormulaNumber']);
const NUMERIC_OPS = new Set(['higher_than', 'higher_than_or_equal', 'lower_than', 'lower_than_or_equal']);
// filter operator -> runtime comparison FUNCTION (there are no infix <, >, <> …)
const CMP = { equal: 'equal', not_equal: 'not_equal',
  higher_than: 'greater_than', higher_than_or_equal: 'greater_than_or_equal',
  lower_than: 'less_than', lower_than_or_equal: 'less_than_or_equal' };
const CMP_BACK = { equal: 'equal', not_equal: 'not_equal',
  greater_than: 'higher_than', greater_than_or_equal: 'higher_than_or_equal',
  less_than: 'lower_than', less_than_or_equal: 'lower_than_or_equal' };

const q = quoteText;
const genId = () => 'f' + Math.random().toString(36).slice(2, 7);

// T2489 — a row trigger hands over a LIST of rows, so its values are read with a row
// number: `.0`, the first row (the others need a loop). Without it the engine finds
// nothing and says nothing. A step that hands over ONE row (Get single row, Create /
// Update a row) is read without a number.
const nodePath = (nodeId, isList) => "get('previous_node." + nodeId + (isList ? '.0' : '');
export const refExpr = (nodeId, fieldId, isList) => nodePath(nodeId, isList) + '.field_' + fieldId + "')";
export const refExprRowId = (nodeId, isList) => nodePath(nodeId, isList) + ".id')";

// Automations saved before T2489 carry the trigger's references without the number.
// Repaired when the editor opens them; backend/automation_row_refs.py does the same on
// save. Both run over backend/scripts/automation_row_refs_cases.json.
export function firstRowRefs(value, triggerId) {
  if (triggerId == null) return value;
  if (typeof value === 'string') {
    const short = new RegExp("(\\bget\\(\\s*['\"]previous_node\\." + triggerId + "\\.)(?=(?:id|field_\\d+)[.'\"])", 'g');
    return value.replace(short, '$10.');
  }
  if (Array.isArray(value)) return value.map(v => firstRowRefs(v, triggerId));
  if (!value || typeof value !== 'object') return value;
  // plain text, not a formula: a raw value, or a filter compared with a constant
  if (value.mode === 'raw' || value.value_is_formula === false) return value;
  return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, firstRowRefs(v, triggerId)]));
}
export const refExprItem = (iterId, title) =>
  "get('current_iteration." + iterId + '.item.' + title + "')";
export const fieldNumId = (f) => Number(String(f?.id ?? f ?? '').replace(/^field_/, ''));

// A field title the engine cannot path-address (T144 S10 / T1056).
const addressableTitle = (t) => !!t && !String(t).includes('.') && !String(t).includes("'");

// Normalise whatever the caller passed into {kind, id, titleById, idByTitle}.
// A bare number / string stays the legacy "the trigger node" shorthand.
export function asSource(src) {
  if (src == null) return null;
  if (typeof src === 'number' || typeof src === 'string') return { kind: 'node', id: src };
  const kind = src.kind === 'iter' ? 'iter' : 'node';
  const uidtById = {};
  for (const f of (Array.isArray(src.fields) ? src.fields : [])) uidtById[String(fieldNumId(f))] = String(f?.base_uidt || f?.uidt || '');
  if (kind === 'node') return { kind, id: src.id, list: !!src.list, uidtById };
  const titleById = {};
  const idByTitle = {};
  for (const f of (Array.isArray(src.fields) ? src.fields : [])) {
    const id = fieldNumId(f);
    const t = f?.title;
    if (!id || !t) continue;
    titleById[String(id)] = t;
    idByTitle[t] = id;
  }
  return { kind, id: src.id, titleById, idByTitle, uidtById };
}

// The left-hand side of one condition, or null when this source cannot address
// that field at all.
function leftRef(source, fieldId) {
  if (!source || source.id == null) return null;
  if (source.kind === 'iter') {
    const title = source.titleById?.[String(fieldId)];
    return addressableTitle(title) ? refExprItem(source.id, title) : null;
  }
  return refExpr(source.id, fieldId, source.list);
}

// `raw` = the whole value, where it differs from the text: a link written into a link field
// keeps its record ids that way (linkValueVariables).
function fieldVariable(f, raw, group) {
  const type = String(f.base_uidt || f.uidt || '');
  const expr = deeper(raw, type);
  return { name: f.title, type, expr, group, ...(expr !== raw ? { raw } : {}) };
}
export const linkValueVariables = (variables) =>
  (variables || []).map(v => (v.raw && LINKS.has(v.type) ? { ...v, expr: v.raw } : v));

// The variable catalogue for ONE producer node: its row read through
// get('previous_node.<id>.…'). Same shape for a Get-single-row step and
// Create/Update-row steps (the engine returns the upserted row); the trigger's
// first row needs its number (`isList`).
// `group` is the human label the pickers group under.
export function nodeVariables(nodeId, fields, group, isList) {
  if (nodeId == null) return [];
  const g = group || 'Node ' + nodeId;
  const out = [{ name: 'Row ID', type: 'Number', expr: refExprRowId(nodeId, isList), group: g }];
  for (const f of (Array.isArray(fields) ? fields : [])) {
    const id = fieldNumId(f);
    if (!id || !f?.title) continue;
    out.push(fieldVariable(f, refExpr(nodeId, id, isList), g));
  }
  return out;
}

const LIST_SKIP = new Set(['Lookup', 'Rollup', 'MultiSelect', 'Attachment', 'MultipleCollaborators', 'CreatedBy', 'LastModifiedBy']);
// T2494 — the rows of a "List multiple rows" step outside a loop: each field gives the values of
// ALL rows, one on each line (a mail that names every overdue invoice; a name may hold a comma). A choice field gives the
// option names; a link or lookup is a list inside each row and would lose the row borders: not offered.
export function listVariables(nodeId, fields, group) {
  if (nodeId == null) return [];
  return (Array.isArray(fields) ? fields : []).flatMap(f => {
    const id = fieldNumId(f), type = String(f?.base_uidt || f?.uidt || '');
    if (!id || !f?.title || LIST_SKIP.has(type) || LINKS.has(type)) return [];
    const path = 'previous_node.' + nodeId + '.*.field_' + id + (type === 'SingleSelect' ? '.value' : '');
    return [{ name: f.title + ' of all rows', type, expr: "join(get('" + path + "'), '\n')", group }];
  });
}

// T2494 — an HTTP trigger: the names in the data of the last call, so nobody has to type a path.
export function requestVariables(nodeId, runs) {
  const base = 'previous_node.' + nodeId;
  const out = [{ name: 'Request data', type: 'JSON', expr: "get('" + base + "')", group: 'Trigger' }];
  for (const r of (Array.isArray(runs) ? runs : [])) {
    let p = r?.event_payload;
    try { if (typeof p === 'string') p = JSON.parse(p); } catch { continue; }
    const body = p?.body;
    if (!body || typeof body !== 'object' || Array.isArray(body)) continue;
    for (const k of Object.keys(body).slice(0, 50)) {
      if (!/^[A-Za-z0-9_ -]+$/.test(k) || (body[k] && typeof body[k] === 'object')) continue;
      out.push({ name: k, type: typeof body[k] === 'number' ? 'Number' : 'Text', expr: "get('" + base + '.body.' + k + "')", group: 'Data of the last call' });
    }
    break;
  }
  return out;
}

// T1057 — the File fields of ONE producer, as the CSV step reads them: the first
// file of the field (`.0`). A trigger hands over a LIST of rows, so its first row
// needs an index too; a single-row step does not. backend/automation_step_guard.py
// accepts exactly these two shapes.
export function fileSources(nodeId, fields, group, isList) {
  return (Array.isArray(fields) ? fields : [])
    .filter(f => String(f?.base_uidt || f?.uidt || '') === 'Attachment')
    .map(f => ({
      label: group + ': ' + f.title,
      expr: nodePath(nodeId, isList) + '.field_' + fieldNumId(f) + ".0')",
    }));
}

// T144 S7/S10 — the variables a step INSIDE a loop gets for the CURRENT item.
// The engine's `current_iteration` data provider (verified in 2.2.2 source +
// its own web-frontend) exposes {index, item} per iteration, where `item` is
// the raw row keyed by USER FIELD NAMES — so, unlike previous_node reads,
// fields are addressed by title: get('current_iteration.<iter>.item.<Title>').
// previous_node.<iter>.x does NOT resolve to the current item (it returns the
// whole source list) — that was the live E2E failure. Titles containing a dot
// or quote can't be path-addressed by the engine; they are skipped, matching
// upstream behavior. `import_path` migrates the iterator id on publish/test.
export function iterItemVariables(iterId, fields, group) {
  if (iterId == null) return [];
  const g = group || 'Loop ' + iterId;
  const base = "get('current_iteration." + iterId + '.';
  const out = [
    { name: 'Row ID', type: 'Number', expr: base + "item.id')", group: g },
    { name: 'Index', type: 'Number', expr: base + "index')", group: g },
  ];
  for (const f of (Array.isArray(fields) ? fields : [])) {
    const t = f?.title;
    if (!addressableTitle(t)) continue;
    out.push(fieldVariable(f, base + 'item.' + t + "')", g));
  }
  return out;
}

// A Summarize-field (aggregate_rows) step exposes one value under the `result`
// key of its output schema; an AI-prompt step does the same with its answer
// (both verified in the engine source). `type` labels the icon in the pickers.
export function resultVariable(nodeId, group, type = 'Number') {
  if (nodeId == null) return [];
  return [{ name: 'Result', type,
    expr: "get('previous_node." + nodeId + ".result')", group: group || 'Node ' + nodeId }];
}

// The trigger row's catalogue (kept as a named wrapper — tests and older call
// sites use it directly).
export function triggerVariables(nodeId, fields) {
  return nodeVariables(nodeId, fields, 'Trigger', true);
}

export const isVarValue = (v) => !!(v && typeof v === 'object' && v.kind === 'var' && v.expr);

// Human summary of the node references a formula uses ("Trigger → Status").
export function refsUsed(formula, variables) {
  const f = String(formula ?? '');
  const out = [];
  for (const v of (Array.isArray(variables) ? variables : [])) {
    if (v?.expr && (f.includes(v.expr) || (v.raw && f.includes(v.raw)))) out.push(v.group ? v.group + ' → ' + v.name : v.name);
  }
  return out;
}

// ── compile ─────────────────────────────────────────────────────────────────

// Coercions. NOT totext()/tonumber() — see the header.
const asText = (expr) => 'concat(' + expr + ", '')";
const asNum = (expr) => 'add(' + expr + ', 0)';
// The runtime has no not(); if() is the only negation, and it is eager (which is
// fine here: both branches are literals).
const negate = (expr) => 'if(' + expr + ', false, true)';

// Baserow's and()/or() take exactly two arguments -> nest right: and(a, and(b, c)).
function nestBinary(op, exprs) {
  const list = exprs.filter(Boolean);
  if (!list.length) return null;
  let acc = list[list.length - 1];
  for (let i = list.length - 2; i >= 0; i--) acc = op + '(' + list[i] + ', ' + acc + ')';
  return acc;
}

// The names behind "has any of": option names joined with commas (SelectPill), or the
// records of the link picker, '[{"id":1,"label":"Acme"}]' -- matched by name.
function pickedNames(v) {
  const s = String(v ?? '').trim();
  if (s.startsWith('[')) {
    try { return JSON.parse(s).map(x => String(x?.label ?? '')).filter(Boolean); } catch { /* an option name */ }
  }
  return s.split(',').map(x => x.trim()).filter(Boolean);
}
const joinPicked = (op, names) => (op.startsWith('link_row')
  ? JSON.stringify([...new Set(names)].map(label => ({ id: 'name:' + label, label }))) : [...new Set(names)].join(','));

function compileCondition(c, source, uidtById, unsupported) {
  const fid = fieldNumId(c?.field);
  const op = String(c?.operator || '');
  if (!fid || !op) return null;
  if (!SUPPORTED_OPS.has(op)) { unsupported.push(op); return null; }

  const L = leftRef(source, fid);
  if (!L) {
    // an 'iter' source whose title carries a dot or a quote: the engine cannot
    // address it, so say so instead of emitting a condition that never matches.
    unsupported.push('a field the loop item cannot address by title');
    return null;
  }
  const uidt = String(uidtById?.[String(c.field)] || c?.fieldUidt || '');
  const T = asText(deeper(L, uidt));
  const numeric = NUMERIC_OPS.has(op) || (NUMERIC_UIDT.has(uidt) && (op === 'equal' || op === 'not_equal'));

  if (op === 'empty') return 'is_empty(' + T + ')';
  if (op === 'not_empty') return negate('is_empty(' + T + ')');
  if (op === 'boolean') {
    const on = String(c.value ?? 'true') !== 'false';
    const test = 'contains(lower(' + T + "), 'true')";
    return on ? test : negate(test);
  }

  const v = c.value;
  if (ANY[op] || NONE[op]) {
    const has = (x) => 'contains(concat(\',\', ' + deeper(L, uidt) + ", ','), " + x + ')';
    const any = isVarValue(v) ? has("concat(',', " + v.expr + ", ',')")
      : nestBinary('or', pickedNames(v).map(n => has(q(',' + n + ','))));
    if (!any || ANY[op]) return any;
    // like the tables: "has none of" on a single select also asks for a value
    return op === 'single_select_is_none_of' ? 'and(' + negate('is_empty(' + T + ')') + ', ' + negate(any) + ')' : negate(any);
  }
  const rhs = numeric
    ? (isVarValue(v) ? asNum(v.expr) : (String(v ?? '').trim() === '' ? '0' : String(v).trim()))
    : (isVarValue(v) ? asText(v.expr) : q(v ?? ''));

  if (op === 'contains' || op === 'link_row_contains') return 'contains(' + T + ', ' + rhs + ')';
  if (op === 'contains_not' || op === 'link_row_not_contains') return negate('contains(' + T + ', ' + rhs + ')');
  return CMP[op] + '(' + (numeric ? asNum(L) : T) + ', ' + rhs + ')';
}

function compileNode(node, source, uidtById, unsupported, depth) {
  if (!node || depth > 20) return null;
  const conds = Array.isArray(node.conditions) ? node.conditions : [];
  const parts = [];
  for (const item of conds) {
    const e = item?.type === 'group'
      ? compileNode(item, source, uidtById, unsupported, depth + 1)
      : compileCondition(item, source, uidtById, unsupported);
    if (e) parts.push(e);
  }
  const op = String(node.logicalOperator).toLowerCase() === 'or' ? 'or' : 'and';
  return nestBinary(op, parts);
}

// tree -> {formula, unsupported[]}. An empty tree = empty formula = the branch
// always matches (Baserow's own semantics), so it is never an error.
// `src` is a source object (T1056) or a bare node id (the legacy shorthand).
export function compileTree(tree, src, uidtById) {
  const unsupported = [];
  const source = asSource(src);
  if (!source || source.id == null) return { formula: '', unsupported };
  const formula = compileNode(tree, source, uidtById || {}, unsupported, 0) || '';
  return { formula, unsupported: [...new Set(unsupported)] };
}

// True when the tree contains a condition that will be compiled as NUMERIC —
// i.e. one that errors the whole run on a blank cell (see the header). The
// editor uses it to warn; it is not an error, so compileTree stays unchanged.
export function numericFields(tree, uidtById, depth = 0) {
  const out = [];
  if (!tree || depth > 20) return out;
  for (const c of (Array.isArray(tree.conditions) ? tree.conditions : [])) {
    if (c?.type === 'group') { out.push(...numericFields(c, uidtById, depth + 1)); continue; }
    const op = String(c?.operator || '');
    if (!SUPPORTED_OPS.has(op)) continue;
    const uidt = String(uidtById?.[String(c?.field)] || c?.fieldUidt || '');
    if (NUMERIC_OPS.has(op) || (NUMERIC_UIDT.has(uidt) && (op === 'equal' || op === 'not_equal'))) {
      out.push(String(c.field));
    }
  }
  return [...new Set(out)];
}

// ── parse ───────────────────────────────────────────────────────────────────

// Split "a, b" on TOP-LEVEL commas only (parens and quoted literals are opaque).
export function splitArgs(s) {
  const out = [];
  let depth = 0, quote = null, start = 0;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (quote) {
      if (ch === '\\') i++;                       // \' does not end the text (T2622)
      else if (ch === quote) quote = null;
      continue;
    }
    if (ch === "'" || ch === '"') { quote = ch; continue; }
    if (ch === '(') depth++;
    else if (ch === ')') depth--;
    else if (ch === ',' && depth === 0) { out.push(s.slice(start, i)); start = i + 1; }
  }
  out.push(s.slice(start));
  return out.map(x => x.trim());
}

// If `s` is exactly name(...) with the closing paren at the very end, return the
// inner text; otherwise null (so "and(a,b) = 1" is NOT mistaken for a group).
export function unwrapCall(s, name) {
  const head = name + '(';
  if (!s.startsWith(head) || !s.endsWith(')')) return null;
  let depth = 0, quote = null;
  for (let i = head.length - 1; i < s.length; i++) {
    const ch = s[i];
    if (quote) { if (ch === '\\') i++; else if (ch === quote) quote = null; continue; }
    if (ch === "'" || ch === '"') { quote = ch; continue; }
    if (ch === '(') depth++;
    else if (ch === ')') { depth--; if (depth === 0) return i === s.length - 1 ? s.slice(head.length, -1) : null; }
  }
  return null;
}

// The LEFT reference, per source kind. Both variants expose exactly two capture
// groups — (source id, field id | field title) — so one set of shape templates
// covers them. A list source (the trigger) is recognised with and without the row
// number, so a condition saved before T2489 still opens in the builder; every source with
// and without the select ending (T2495).
function refRe(source) {
  const end = "(?:\\.value|\\.\\*\\.value)?'\\)";
  return source.kind === 'iter'
    ? "get\\('current_iteration\\.(\\d+)\\.item\\.([^'.]+)" + end
    : "get\\('previous_node\\.(\\d+)" + (source.list ? '(?:\\.0)?' : '') + '\\.field_(\\d+)' + end;
}

// A right-hand-side VARIABLE may come from any node (T1056) — it is stored
// verbatim, so there is nothing to translate and no reason to reject it.
const VAR_RE = "get\\('((?:previous_node|current_iteration)\\.[^']+)'\\)";
const LIT_RE = "('(?:\\\\[\\s\\S]|[^'\\\\])*'|\"(?:\\\\[\\s\\S]|[^\"\\\\])*\")";   // with its quotes
const NUM_RE = '(-?[0-9]+(?:\\.[0-9]+)?)';
// comparison function names, LONGEST FIRST so the alternation cannot stop early
const CMP_RE = '(equal|not_equal|greater_than_or_equal|greater_than|less_than_or_equal|less_than)';

// A leaf's RHS match groups are [const, varPath] — build the stored value from
// whichever alternative hit.
function rhsValue(m, i) {
  const lit = m[i], varPath = m[i + 1];
  if (varPath != null) return { kind: 'var', expr: "get('" + varPath + "')" };
  if (lit == null) return '';
  return unquoteText(lit) ?? lit;   // a number stands without quotes
}

// `ni` = the match group holding the source id (the field ref is always ni + 1).
// `cmp` = group 1 is the comparison function name. `rhs` = first RHS group.
function leafShapes(source) {
  const REF = refRe(source);
  const T = 'concat\\(' + REF + ", ''\\)";
  const N = 'add\\(' + REF + ', 0\\)';
  const RHS_T = '(?:' + LIT_RE + '|concat\\(' + VAR_RE + ", ''\\))";
  const RHS_N = '(?:' + NUM_RE + '|add\\(' + VAR_RE + ', 0\\))';
  return [
    { has: true, ni: 1, rhs: 3, re: new RegExp("^contains\\(concat\\(',', " + REF + ", ','\\), (?:" + LIT_RE
      + "|concat\\(',', " + VAR_RE + ", ','\\))\\)$") },
    { op: 'empty', ni: 1, re: new RegExp('^is_empty\\(' + T + '\\)$') },
    { op: 'not_empty', ni: 1, re: new RegExp('^if\\(is_empty\\(' + T + '\\), false, true\\)$') },
    { op: 'boolean', val: 'true', ni: 1, re: new RegExp('^contains\\(lower\\(' + T + "\\), 'true'\\)$") },
    { op: 'boolean', val: 'false', ni: 1,
      re: new RegExp('^if\\(contains\\(lower\\(' + T + "\\), 'true'\\), false, true\\)$") },
    { op: 'contains_not', ni: 1, rhs: 3,
      re: new RegExp('^if\\(contains\\(' + T + ', ' + RHS_T + '\\), false, true\\)$') },
    { op: 'contains', ni: 1, rhs: 3, re: new RegExp('^contains\\(' + T + ', ' + RHS_T + '\\)$') },
    { cmp: true, ni: 2, rhs: 4, re: new RegExp('^' + CMP_RE + '\\(' + N + ', ' + RHS_N + '\\)$') },
    { cmp: true, ni: 2, rhs: 4, re: new RegExp('^' + CMP_RE + '\\(' + T + ', ' + RHS_T + '\\)$') },
  ];
}

const LINK_BACK = { contains: 'link_row_contains', contains_not: 'link_row_not_contains' };
const isLeaf = (n) => n?.type === 'condition';

// "has any of a, b" is written as or(has a, has b): the rows of one field go back into one.
function mergePicked(a, b) {
  if (!isLeaf(a) || !isLeaf(b) || !ANY[a.operator] || a.operator !== b.operator || a.field !== b.field
    || isVarValue(a.value) || isVarValue(b.value)) return null;
  return { ...a, value: joinPicked(a.operator, [...pickedNames(a.value), ...pickedNames(b.value)]) };
}

function parseLeaf(s, source, shapes) {
  for (const shape of shapes) {
    const m = s.match(shape.re);
    if (!m) continue;
    if (String(m[shape.ni]) !== String(source.id)) return null;   // another producer
    const raw = m[shape.ni + 1];
    const fid = source.kind === 'iter' ? source.idByTitle?.[raw] : raw;
    if (!fid) return null;                                        // a title we don't know
    const link = LINKS.has(source.uidtById?.[String(fid)]);
    const op = shape.has ? (link ? 'link_row_has' : s.includes(".*.value'") ? 'multiple_select_has' : 'single_select_is_any_of')
      : shape.cmp ? CMP_BACK[m[1]] : link ? (LINK_BACK[shape.op] || shape.op) : shape.op;
    if (!op) return null;
    let value = '';
    if (shape.val != null) value = shape.val;
    else if (shape.rhs) value = rhsValue(m, shape.rhs);
    if (shape.has && !isVarValue(value)) {
      if (!/^,.+,$/.test(value)) return null;
      value = joinPicked(op, [value.slice(1, -1)]);
    }
    return { id: genId(), type: 'condition', field: 'field_' + fid, operator: op, value };
  }
  return null;
}

function parseNode(s, source, shapes, depth) {
  const t = String(s || '').trim();
  if (!t || depth > 20) return null;
  const cond = unwrapCall(t, 'if');
  if (cond != null) {
    const [c, no, yes, more] = splitArgs(cond);
    const any = no === 'false' && yes === 'true' && more == null ? parseNode(c, source, shapes, depth + 1) : null;
    if (isLeaf(any) && ANY[any.operator]) return { ...any, operator: ANY[any.operator] };
  }
  for (const logical of ['and', 'or']) {
    const inner = unwrapCall(t, logical);
    if (inner == null) continue;
    const args = splitArgs(inner);
    if (args.length !== 2) return null;
    const kids = [];
    const both = args.map(a => parseNode(a, source, shapes, depth + 1));
    if (!both[0] || !both[1]) return null;
    const one = logical === 'or' ? mergePicked(both[0], both[1])
      : (both[0].operator === 'not_empty' && both[1].operator === 'single_select_is_none_of' && both[0].field === both[1].field) ? both[1] : null;
    if (one) return one;
    for (const child of both) {
      // and(a, and(b, c)) came from nestBinary -> flatten back into one group
      if (child.type === 'group' && child.logicalOperator === logical) kids.push(...child.conditions);
      else kids.push(child);
    }
    return { id: genId(), type: 'group', logicalOperator: logical, conditions: kids };
  }
  return parseLeaf(t, source, shapes);
}

// formula -> filter tree, or null when it is not one of ours (hand-written / AI /
// another producer) — the caller then stays in raw-formula mode.
// '' -> the empty tree (a fresh branch that always matches).
export function parseTree(formula, src) {
  const f = String(formula ?? '').trim();
  const source = asSource(src);
  if (!f) return { logicalOperator: 'and', conditions: [] };
  if (!source || source.id == null) return null;
  const node = parseNode(f, source, leafShapes(source), 0);
  if (!node) return null;
  if (node.type === 'group') {
    const { logicalOperator, conditions } = node;
    return { logicalOperator, conditions };
  }
  return { logicalOperator: 'and', conditions: [node] };
}

// Which of the candidate producers is this formula written against? Nothing
// stores that, so recognise it: the first source whose shapes parse wins.
// -> {tree, source} (source = the ORIGINAL candidate object, so the caller can
// read its label / table id back) or null when nobody claims it.
export function parseTreeAny(formula, sources) {
  const list = Array.isArray(sources) ? sources.filter(Boolean) : [];
  if (!list.length) return null;
  const f = String(formula ?? '').trim();
  if (!f) return { tree: { logicalOperator: 'and', conditions: [] }, source: list[0] };
  for (const s of list) {
    const tree = parseTree(f, s);
    if (tree) return { tree, source: s };
  }
  return null;
}
