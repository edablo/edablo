// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/conditionEval.js — ONE evaluator for a FilterControl condition tree.
// Extracted from components/table/tableHelpers.jsx (T947 S0) so that the two
// client-side readers of the same tree — table colour rules and conditional
// FORM-field visibility (utils/formVisibility.js) — share a single operator
// vocabulary instead of growing a second one. Key learning T883 -> T885: the
// compiler is never the only place a condition is EXECUTED, and every private
// copy answers differently for the operators it forgot.
//
// A node = { logicalOperator:'and'|'or', conditions:[ leaf | group ] };
// a leaf = { field:'field_XXXX', operator, value?, fieldUidt? };
// a group = { type:'group', logicalOperator, conditions:[...] }.
// Rows/drafts are keyed by field TITLE; leaves reference rename-safe field ids
// and are resolved through schemaMap (D3 field-ID keying).
//
// opts.unknownOp:
//   'false' (default) — an operator this module does not implement is FALSE.
//     Colour rules keep this: a rule nobody can evaluate must not paint.
//   'drop'            — the leaf returns null and the parent ignores it, so an
//     unknown operator cannot blank a form field written by a newer build
//     (fail-open, the contract formVisibility.js has always advertised).
// Pure except for the two date resolvers, so the headless suites can load it
// with the export-stripping loader (scripts/test_form_visibility.cjs).
import { resolveDateRange, resolveWithinRange } from '../components/FilterControl/utils';

// ─── COLOR RULE EVALUATOR ────────────────────────────────────────────────────
// Evaluate ONE leaf condition (field/operator/value) against a row. Returns a
// boolean, or null when the leaf is incomplete (no field/operator) so the parent
// node can drop it — mirrors the backend WHERE builder (_condToFilter -> null),
// where an unfinished condition row simply doesn't constrain the result.
export function evalLeaf(c, row, schemaMap, opts = {}) {
    if (!c || !c.field || !c.operator) return null;
    if (opts.leafOverride) {
      const forced = opts.leafOverride(c);
      if (forced !== undefined) return forced;
    }
    const { field, operator, value } = c;
    // Rows are keyed by field TITLE (e.g. "Tekst"), but conditions store field_XXXX IDs (D3).
    // Resolve via schemaMap[field_XXXX].title when direct lookup misses.
    let rowVal = row[field];
    if (rowVal === undefined && schemaMap?.[field]?.title) {
      rowVal = row[schemaMap[field].title];
    }
    // Extract comparable string from object-shaped values (SingleSelect: {id,value,color}).
    const _title = (v) => {
      if (v == null) return '';
      if (typeof v === 'object') return String(v.value ?? v.title ?? v.name ?? v.label ?? '');
      return String(v);
    };
    // For single object-shaped values (SingleSelect) use the extracted title as rawStr
    // so that equal/contains/empty all compare against the visible text, not JSON.
    const isObj = typeof rowVal === 'object' && rowVal !== null && !Array.isArray(rowVal);
    const raw    = rowVal == null ? '' : rowVal;
    const rawStr = isObj ? _title(rowVal) : (typeof raw === 'object' ? JSON.stringify(raw) : String(raw));
    const rawNum = parseFloat(rawStr);
    const valStr = String(value ?? '');
    const valNum = parseFloat(valStr);
    const valList = () => valStr.split(',').map(v => v.trim()).filter(Boolean);
    // T885: a LOOKUP cell is an ARRAY of wrapped values ([{id,value}], or
    // [{value:{value}}] for a select target), so every scalar comparison above
    // reads the array object rather than what is in it. _elems unwraps both
    // shapes to the plain element values; the has_* family below (the operator
    // vocabulary the picker offers for lookups) then evaluates element-wise,
    // mirroring the EXISTS / NOT EXISTS pairs in filters_sql.py. Without these
    // cases a colour rule on a lookup fell through to `default: false` and never
    // fired -- silently, since an unmatched operator looks the same as "no match".
    const _elems = () => {
      const arr = Array.isArray(rowVal) ? rowVal : (rowVal == null ? [] : [rowVal]);
      return arr.map(el => {
        if (el && typeof el === 'object') {
          const inner = el.value;
          if (inner && typeof inner === 'object') return inner.value ?? inner.title ?? inner.name ?? '';
          return inner ?? el.title ?? el.name ?? '';
        }
        return el;
      });
    };
    // T887: the DATE family. A colour rule stores the RAW date-sub token
    // (`today`, `days_ago::3`, `exact_date::2026-05-15`); resolving it to a
    // concrete span happens at request time, when the WHERE is built, so the
    // evaluator has to resolve it itself at RENDER time -- through the SAME
    // resolvers the filters use, so a second dictionary of date rules cannot
    // drift away from the first.
    // A cell's day is read by STRING SLICE, never through Date(): the backend
    // compares DATE(col) on the stored value, and parsing an ISO datetime into
    // browser-local time would shift the day near midnight and colour the
    // neighbouring row instead (fmtDateTimeCell takes the same no-parse route).
    const _ymd = (v) => {
      if (v == null || v === '') return '';
      const s = String(v).trim();
      if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
      const d = new Date(s);
      if (isNaN(d.getTime())) return '';
      const p = (n) => String(n).padStart(2, '0');
      return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
    };
    // Inclusive [startISO, endISO] for this leaf's token. "is within" is the one
    // operator whose duration tokens (X ago / X from now) reach TO/FROM today,
    // exactly as in _condToFilter.
    const _span = (within) => (within ? resolveWithinRange(valStr || 'today')
                                      : resolveDateRange(valStr || 'today'));
    // One day-vs-span comparison, mirroring the SQL each operator compiles to
    // (filters_sql.py). YYYY-MM-DD compares lexicographically = chronologically.
    // An empty day is SQL NULL: every comparison is false, negations included.
    const _dateHit = (day, base, a, b) => {
      if (!day) return false;
      switch (base) {
        case 'equal':
        case 'within':       return a === b ? day === a : (day >= a && day <= b);
        case 'before':       return day < a;
        case 'on_or_before': return day <= b;
        case 'after':        return day > b;
        case 'on_or_after':  return day >= a;
        default:             return false;
      }
    };
    const _truthy = (v) => v === true || v === 1 || String(v).toLowerCase() === 'true';
    const _someElem = (pred) => _elems().some(pred);
    // T1341: an attachment cell is an array of FILE objects ({visible_name,
    // mime_type, is_image}). _elems above unwraps a `.value` envelope, which is
    // right for lookups and wrong here -- a file has no `.value`, and the count
    // operator has to see the array as filters_sql does (jsonb_array_length over
    // COALESCE(col,'[]')), i.e. every element, unwrapped or not.
    const _fileArr = () => (Array.isArray(rowVal) ? rowVal : (rowVal == null ? [] : [rowVal]));
    switch (operator) {
      case 'equal':               return rawStr === valStr || rawNum === valNum;
      case 'not_equal':           return rawStr !== valStr && rawNum !== valNum;
      case 'contains':            return rawStr.toLowerCase().includes(valStr.toLowerCase());
      case 'contains_not':        return !rawStr.toLowerCase().includes(valStr.toLowerCase());
      case 'contains_word':       return rawStr.toLowerCase().split(/\W+/).includes(valStr.toLowerCase());
      case 'doesnt_contain_word': return !rawStr.toLowerCase().split(/\W+/).includes(valStr.toLowerCase());
      case 'higher_than':         return !isNaN(rawNum) && rawNum > valNum;
      case 'higher_than_or_equal':return !isNaN(rawNum) && rawNum >= valNum;
      case 'lower_than':          return !isNaN(rawNum) && rawNum < valNum;
      case 'lower_than_or_equal': return !isNaN(rawNum) && rawNum <= valNum;
      case 'empty': {
        if (Array.isArray(rowVal)) return rowVal.length === 0;
        return rawStr === '' || rawStr === 'null' || rawStr === 'undefined';
      }
      case 'not_empty': {
        if (Array.isArray(rowVal)) return rowVal.length > 0;
        return rawStr !== '' && rawStr !== 'null' && rawStr !== 'undefined';
      }
      case 'boolean': {
        // A native checkbox is a scalar; a LOOKUP of a checkbox is an array of
        // booleans, and Boolean([{...}]) is true for EVERY row -- which made the
        // rule fire everywhere. Read the array as "some element is true", the
        // same semantics filters_sql compiles for this operator (T883/T885).
        const on = Array.isArray(rowVal) ? _someElem(_truthy) : _truthy(raw);
        return (valStr === 'true') === on;
      }
      // ── Lookup (array) operators ────────────────────────────────────────────
      case 'has_empty_value':
      case 'has_not_empty_value': {
        const hit = _someElem(v => v == null || String(v) === '');
        return operator === 'has_empty_value' ? hit : !hit;
      }
      case 'has_value_equal':
      case 'has_not_value_equal': {
        const hit = _someElem(v => String(v) === valStr);
        return operator === 'has_value_equal' ? hit : !hit;
      }
      case 'has_value_contains':
      case 'has_not_value_contains': {
        const needle = valStr.toLowerCase();
        const hit = needle !== '' && _someElem(v => String(v).toLowerCase().includes(needle));
        return operator === 'has_value_contains' ? hit : !hit;
      }
      case 'has_value_contains_word':
      case 'has_not_value_contains_word': {
        const word = valStr.toLowerCase();
        const hit = word !== '' && _someElem(v => String(v).toLowerCase().split(/\W+/).includes(word));
        return operator === 'has_value_contains_word' ? hit : !hit;
      }
      case 'has_value_length_is_lower_than':
        return !isNaN(valNum) && _someElem(v => String(v ?? '').length < valNum);
      case 'has_value_higher':
      case 'has_value_higher_or_equal':
      case 'has_value_lower':
      case 'has_value_lower_or_equal':
      case 'has_not_value_higher':
      case 'has_not_value_higher_or_equal':
      case 'has_not_value_lower':
      case 'has_not_value_lower_or_equal': {
        if (isNaN(valNum)) return false;
        const neg  = operator.startsWith('has_not_');
        const base = neg ? operator.slice(8) : operator.slice(4);
        const cmp  = {
          value_higher:          (n) => n > valNum,
          value_higher_or_equal: (n) => n >= valNum,
          value_lower:           (n) => n < valNum,
          value_lower_or_equal:  (n) => n <= valNum,
        }[base];
        const hit = !!cmp && _someElem(v => {
          const n = parseFloat(v);
          return !isNaN(n) && cmp(n);
        });
        return neg ? !hit : hit;
      }
      case 'has_any_select_option_equal':
      case 'has_not_select_option_equal': {
        const opts = valList().map(o => o.toLowerCase());
        const hit = opts.length > 0 && _someElem(v => opts.includes(String(v).toLowerCase()));
        return operator === 'has_any_select_option_equal' ? hit : !hit;
      }
      // ── SingleSelect operators ──────────────────────────────────────────────
      case 'single_select_is_any_of': {
        const opts = valList();
        return rawStr !== '' && opts.some(o => o.toLowerCase() === rawStr.toLowerCase());
      }
      case 'single_select_is_none_of': {
        const opts = valList();
        return rawStr !== '' && !opts.some(o => o.toLowerCase() === rawStr.toLowerCase());
      }
      // ── MultiSelect operators ───────────────────────────────────────────────
      case 'multiple_select_has': {
        const opts = valList();
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const titles = rowArr.map(_title).filter(Boolean);
        return opts.length > 0 && titles.some(t => opts.some(o => o.toLowerCase() === t.toLowerCase()));
      }
      case 'multiple_select_has_not': {
        const opts = valList();
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const titles = rowArr.map(_title).filter(Boolean);
        return !opts.some(o => titles.some(t => o.toLowerCase() === t.toLowerCase()));
      }
      case 'multiselect_has_all_of': {
        const opts = valList();
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const titles = rowArr.map(_title).map(t => t.toLowerCase());
        return opts.length > 0 && opts.every(o => titles.includes(o.toLowerCase()));
      }
      case 'multiselect_is_exactly': {
        const opts = valList().map(o => o.toLowerCase()).sort();
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const titles = rowArr.map(_title).map(t => t.toLowerCase()).sort();
        return opts.length === titles.length && opts.every((o, i) => o === titles[i]);
      }
      case 'multiselect_is_not_exactly': {
        const opts = valList().map(o => o.toLowerCase()).sort();
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const titles = rowArr.map(_title).map(t => t.toLowerCase()).sort();
        const exact = opts.length === titles.length && opts.every((o, i) => o === titles[i]);
        return !exact;
      }
      case 'multiselect_has_only': {
        const opts = valList().map(o => o.toLowerCase());
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const titles = rowArr.map(_title).map(t => t.toLowerCase());
        return titles.every(t => opts.includes(t));
      }
      case 'multiselect_count_eq':
      case 'multiselect_count_gt':
      case 'multiselect_count_lt':
      case 'multiselect_count_gte':
      case 'multiselect_count_lte': {
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const cnt = rowArr.length;
        if (isNaN(valNum)) return false;
        if (operator === 'multiselect_count_eq')  return cnt === valNum;
        if (operator === 'multiselect_count_gt')  return cnt > valNum;
        if (operator === 'multiselect_count_lt')  return cnt < valNum;
        if (operator === 'multiselect_count_gte') return cnt >= valNum;
        return cnt <= valNum;
      }
      // ── LinkRow operators ───────────────────────────────────────────────────
      // condition.value = JSON string of [{id, label}] from FilterControl/LinkedRecordPicker
      // rowVal = array of {id, value} objects from Baserow row data
      case 'link_row_has': {
        let condIds = [];
        try { condIds = JSON.parse(valStr).map(x => String(x.id)); } catch {}
        if (!condIds.length) return false;
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        return condIds.some(cid => rowArr.some(r => String(r.id) === cid));
      }
      case 'link_row_has_not': {
        let condIds = [];
        try { condIds = JSON.parse(valStr).map(x => String(x.id)); } catch {}
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        return !condIds.some(cid => rowArr.some(r => String(r.id) === cid));
      }
      case 'link_row_is_exactly': {
        let condIds = [];
        try { condIds = JSON.parse(valStr).map(x => String(x.id)).sort(); } catch {}
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const rowIds = rowArr.map(r => String(r.id)).sort();
        return condIds.length > 0 && condIds.length === rowIds.length && condIds.every((id, i) => id === rowIds[i]);
      }
      case 'link_row_contains': {
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        return rowArr.some(r => _title(r).toLowerCase().includes(valStr.toLowerCase()));
      }
      case 'link_row_not_contains': {
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        return !rowArr.some(r => _title(r).toLowerCase().includes(valStr.toLowerCase()));
      }
      case 'link_row_has_all_of': {
        let condIds = [];
        try { condIds = JSON.parse(valStr).map(x => String(x.id)); } catch {}
        if (!condIds.length) return false;
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const rowIds = rowArr.map(r => String(r.id));
        return condIds.every(cid => rowIds.includes(cid));
      }
      case 'link_row_is_not_exactly': {
        let condIds = [];
        try { condIds = JSON.parse(valStr).map(x => String(x.id)).sort(); } catch {}
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const rowIds = rowArr.map(r => String(r.id)).sort();
        const exact = condIds.length === rowIds.length && condIds.every((id, i) => id === rowIds[i]);
        return !exact;
      }
      case 'link_row_has_only': {
        let condIds = [];
        try { condIds = JSON.parse(valStr).map(x => String(x.id)); } catch {}
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        return rowArr.every(r => condIds.includes(String(r.id)));
      }
      case 'link_count_eq':
      case 'link_count_gt':
      case 'link_count_lt':
      case 'link_count_gte':
      case 'link_count_lte': {
        const rowArr = Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []);
        const cnt = rowArr.length;
        if (isNaN(valNum)) return false;
        if (operator === 'link_count_eq')  return cnt === valNum;
        if (operator === 'link_count_gt')  return cnt > valNum;
        if (operator === 'link_count_lt')  return cnt < valNum;
        if (operator === 'link_count_gte') return cnt >= valNum;
        return cnt <= valNum;
      }
      // ── Date operators (T887) ───────────────────────────────────────────────
      // Without these every date condition fell into `default: return false`, so
      // a date colour rule never fired -- on plain Date / DateTime / CreatedTime /
      // LastModifiedTime fields as much as on lookups, and silently, because an
      // unmatched operator looks exactly like "no row matched".
      case 'date_is':
      case 'date_is_not':
      case 'date_is_before':
      case 'date_is_on_or_before':
      case 'date_is_after':
      case 'date_is_on_or_after':
      case 'date_is_within': {
        const _BASE = {
          date_is: 'equal', date_is_not: 'equal', date_is_within: 'within',
          date_is_before: 'before', date_is_on_or_before: 'on_or_before',
          date_is_after: 'after',   date_is_on_or_after:  'on_or_after',
        };
        const [a, b] = _span(operator === 'date_is_within');
        if (!a || !b) return false;
        const day = _ymd(rowVal);
        const hit = _dateHit(day, _BASE[operator], a, b);
        return operator === 'date_is_not' ? (day ? !hit : false) : hit;
      }
      case 'day_of_month_is': {
        const day = _ymd(rowVal);
        if (!day || isNaN(valNum)) return false;
        return parseInt(day.slice(8, 10), 10) === valNum;
      }
      // Element-wise variant for date LOOKUPS: "any element matches", the same
      // EXISTS / NOT EXISTS pair filters_sql.py compiles (T883/T885 semantics).
      case 'has_date_equal':
      case 'has_not_date_equal':
      case 'has_date_before':
      case 'has_not_date_before':
      case 'has_date_on_or_before':
      case 'has_not_date_on_or_before':
      case 'has_date_after':
      case 'has_not_date_after':
      case 'has_date_on_or_after':
      case 'has_not_date_on_or_after':
      case 'has_date_within':
      case 'has_not_date_within': {
        const neg  = operator.startsWith('has_not_');
        const base = (neg ? operator.slice(8) : operator.slice(4)).slice(5);
        const [a, b] = _span(base === 'within');
        if (!a || !b) return false;
        const hit = _someElem(v => _dateHit(_ymd(v), base, a, b));
        return neg ? !hit : hit;
      }
      // ── T1341: nine operators the editor offers and this file never had ─────
      // `TableColorRulesEditor` renders a BARE <FilterControl>, so a designer can
      // pick any of these on a colour rule; every one fell through to
      // `default: false` and the rule simply never fired -- silently, because an
      // unmatched operator looks exactly like "no row matched". The twin that
      // prints the same rules computes them through filters_sql.py, where all
      // nine exist, so paper coloured rows the screen left plain.
      //
      // `null`, not `false`, wherever the SQL builder returns None: there the
      // condition is DROPPED from the WHERE (warn_dropped + continue), so it
      // restricts nothing -- and evalNode skips a null leaf for the same reason,
      // in an AND group and an OR group alike. Answering `false` instead is the
      // KL-652 shape: a confident, wrong "no" in place of "does not apply".
      case 'starts_with':
        // ILIKE 'val%' -- and an empty operand matches everything, exactly as a
        // dropped condition would, so it needs no special case.
        return rawStr.toLowerCase().startsWith(valStr.toLowerCase());
      case 'length_is_lower_than':
        // _txt_length: a non-numeric operand returns None -> dropped.
        return isNaN(valNum) ? null : rawStr.length < valNum;
      case 'is_even_and_whole':
        return !isNaN(rawNum) && rawNum % 2 === 0 && rawNum === Math.floor(rawNum);
      case 'filename_contains': {
        if (valStr === '') return null;              // _file_name: no operand -> dropped
        const needle = valStr.toLowerCase();
        return _fileArr().some(f => String(f?.visible_name ?? f?.name ?? '')
          .toLowerCase().includes(needle));
      }
      case 'has_file_type': {
        if (valStr === 'image') return _fileArr().some(f => f?.is_image === true);
        // _MIME_PREFIX in filters_sql.py. An empty or unrecognised type returns
        // None there, i.e. the condition is dropped -- not "nothing matches".
        const prefix = { document: 'application/', video: 'video/', audio: 'audio/' }[valStr];
        if (!prefix) return null;
        return _fileArr().some(f => String(f?.mime_type ?? '').toLowerCase().startsWith(prefix));
      }
      case 'files_lower_than': {
        const n = parseInt(valStr, 10);             // _file_count uses an int cast
        return isNaN(n) ? null : _fileArr().length < n;
      }
      case 'user_is':
      case 'user_is_not':
      case 'user_is_exactly': {
        // The saved operand is a comma-separated list of NAMES or EMAILS, not
        // ids: _user_ids in filters_sql.py resolves each one against auth_user
        // with `TRIM(first_name || ' ' || last_name) ILIKE %s OR email ILIKE %s`
        // -- no wildcards, so case-insensitive equality. The browser has no such
        // lookup, and does not need one: the cell already carries the names.
        const wanted = valList().map(s => s.toLowerCase());
        const rows = (Array.isArray(rowVal) ? rowVal : (rowVal ? [rowVal] : []));
        const idents = rows.map(u => (u && typeof u === 'object')
          ? [u.name, u.email, u.value, u.title].filter(Boolean).map(s => String(s).toLowerCase())
          : [String(u ?? '').toLowerCase()]);
        if (operator === 'user_is_exactly') {
          // _user_exactly on a collaborators field: with no operand it asks for a
          // row with NO collaborators; otherwise the counts must match and every
          // one of them must be named.
          if (wanted.length === 0) return idents.length === 0;
          return idents.length === wanted.length
            && idents.every(ids => ids.some(i => wanted.includes(i)));
        }
        const neg = operator === 'user_is_not';
        // _user_is with nothing resolvable: the positive form matches no row
        // ("false"), the negative one is dropped (None) -- it would match every
        // row, so it restricts nothing.
        if (wanted.length === 0) return neg ? null : false;
        const hit = idents.some(ids => ids.some(i => wanted.includes(i)));
        return neg ? !hit : hit;
      }
      default: return opts.unknownOp === 'drop' ? null : false;
    }
}

// Recursively evaluate a filter node — the root rule.conditions OR a nested
// group. A node = { logicalOperator, conditions:[ leaf | group ] }. Nested
// groups are now evaluated with THEIR OWN logicalOperator (real groups, not
// skipped as always-true). Empty/incomplete children are dropped (backend
// parity via _condToFilter/_buildGroup), and a node with no evaluable content
// returns null so an empty group is ignored rather than forcing the parent
// true/false.
export function evalNode(node, row, schemaMap, opts = {}) {
  const conds = node?.conditions;
  if (!Array.isArray(conds) || conds.length === 0) return null;
  const results = [];
  for (const c of conds) {
    const r = (c && c.type === 'group')
      ? evalNode(c, row, schemaMap, opts)
      : evalLeaf(c, row, schemaMap, opts);
    if (r === null || r === undefined) continue;
    results.push(!!r);
  }
  if (results.length === 0) return null;
  const logic = (node.logicalOperator || 'and').toLowerCase();
  return logic === 'or' ? results.some(Boolean) : results.every(Boolean);
}


// Every field id a condition tree READS (leaves + nested groups), in the shape
// the caller persisted (`field_XXXX`). Tolerates the legacy visibility leaf
// (`fieldId` instead of `field`) so a rule saved before T947 still reports its
// controllers to the reverse index and to the colour-rule ride-along fetch.
export function conditionFieldIds(node, out = []) {
  const conds = node?.conditions;
  if (!Array.isArray(conds)) return out;
  for (const c of conds) {
    if (!c) continue;
    if (c.type === 'group') conditionFieldIds(c, out);
    else {
      const fid = c.field != null ? c.field : c.fieldId;
      if (fid != null) out.push(fid);
    }
  }
  return out;
}
