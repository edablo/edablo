// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FormulaEditor.jsx — T10 S2: controlled Baserow-formula editor.
// Drop-in replacement for the plain <textarea> in FieldEditorModal's Formula
// section. With NO external library it adds:
//   • field('Name') highlighting — column names in blue, via a mirror backdrop
//   • a combined autocomplete: while typing a bare word it suggests matching
//     FIELDS (top) then FUNCTIONS (below); inside field('…') it suggests fields.
//     Picking a field inserts field('Name'); picking a function inserts name().
//   • an explicit "Insert field" button / Ctrl+Space (browse all fields)
//   • a "Show formulas" panel: the full, filterable S0 function catalogue
//     (signature + description per function) — click to insert
//   • bracket / quote auto-close with type-over + empty-pair backspace
//
// Controlled: holds only local UI state; all formula text flows through
// value / onChange. Self-contained: fetches its own field list (table schema)
// and function catalogue, so the parent's only change is swapping the textarea.
//
// Highlight technique: an aria-hidden backdrop <div> with IDENTICAL text metrics
// sits in flow and SIZES the box (auto-grows with content); the textarea overlays
// it absolutely with transparent text + a visible caret. Because both share the
// exact same metrics and text, the coloured backdrop stays aligned under the
// caret. DESKTOP ONLY.
//
// T141 — TWO DIALECTS of the same Baserow formula language:
//   • FIELD dialect (default): references are field('Title'); the parent passes
//     tableId (schema fetch + live single-row preview).
//   • VARS dialect: the parent passes `variables` = [{name,type,expr,group}] and
//     references are whatever `expr` says — used by Automations, where a value
//     reads a previous node, e.g. get('previous_node.5.field_123'). No table, so
//     no live preview; everything else (autocomplete, function catalogue,
//     bracket handling, highlighting) is shared verbatim.
// The dialect is derived from the props: `variables` present -> VARS.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import useEscapeKey from '../hooks/useEscapeKey';
import SmartPortal from './SmartPortal';
import { apiGet, apiPost } from '../api/client';
import RowPickerPopover from './RowPickerPopover';
import { FieldTypeIcon, modelTypeToUidt } from '../utils/fieldTypeIcon';
import { ACCENT } from '../constants';
import { Braces, SquareFunction, BookOpen, AlertTriangle } from 'lucide-react';

const BLUE = '#2563eb';
const PLACEHOLDER = "concat(field('First'), ' ', field('Last'))";
const GROUP_ORDER = ['reference', 'text', 'number', 'logic', 'date', 'array', 'button'];
const GROUP_LABEL = {
  reference: 'Fields & references', text: 'Text', number: 'Number', logic: 'Logic',
  date: 'Date & time', array: 'Lookups & arrays', button: 'Buttons & links',
};

// Shared text metrics — the backdrop and textarea MUST match exactly or the
// highlight drifts from the caret.
const METRICS = {
  fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
  fontSize: 12.5, /* edablo-lint-allow-font (mono optical size, T971 ruling) */
  lineHeight: 1.5,
  letterSpacing: 'normal',
  padding: '8px 10px',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-word',
  margin: 0,
  border: 0,
  boxSizing: 'border-box',
};

// ── module-level function-catalogue cache (one fetch per session, PER TARGET) ─
// T1061: the automation editor runs a DIFFERENT formula language than a field
// formula, so the catalogue is keyed — one cache entry per target. Handing the
// field list to an automation is not a cosmetic slip: every field-only function
// it offers makes the node unsavable (Baserow validates on write -> HTTP 500).
const _funcCaches = {};      // target -> array
const _funcPromises = {};    // target -> promise
export function loadFunctions(target = 'field') {
  const t = target === 'automation' ? 'automation' : 'field';
  if (_funcCaches[t]) return Promise.resolve(_funcCaches[t]);
  if (!_funcPromises[t]) {
    _funcPromises[t] = apiGet('/api/ai/formula-functions?target=' + t)
      .then(r => { _funcCaches[t] = Array.isArray(r?.functions) ? r.functions : []; return _funcCaches[t]; })
      .catch(() => { _funcPromises[t] = null; return []; });
  }
  return _funcPromises[t];
}

function escapeHtml(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// Wrap the NAME inside field('…') / field("…") in a blue span. Operates on the
// HTML-escaped text (quotes are not escaped, so the regex still matches).
function highlightHtml(text) {
  const esc = escapeHtml(text);
  return esc.replace(
    /(field\(\s*)(['"])(.*?)\2(\s*\))/g,
    (_m, pre, q, name, post) => pre + q + '<span style="color:' + BLUE + '">' + name + '</span>' + q + post
  );
}

// VARS dialect: colour the whole node reference — get('previous_node.5.field_9')
// — in blue. Metrics-safe by construction: only <span> wrappers are added, never
// a character (swapping the raw ref for a human label would desync the caret).
function highlightVarsHtml(text) {
  const esc = escapeHtml(text);
  return esc.replace(
    /(get\(\s*)(['"])(.*?)\2(\s*\))/g,
    (_m, pre, q, ref, post) => '<span style="color:' + BLUE + '">' + pre + q + ref + q + post + '</span>'
  );
}

// Quote a field title for insertion into field('…'). Prefer the quote that does
// not appear in the title; if both do, backslash-escape the single quote.
function quoteTitle(title) {
  if (!title.includes("'")) return "'" + title + "'";
  if (!title.includes('"')) return '"' + title + '"';
  return "'" + title.replace(/'/g, "\\'") + "'";
}

// Is the caret (end of `before`) inside an unterminated string literal?
function inString(before) {
  let q = null;
  for (let i = 0; i < before.length; i++) {
    const c = before[i];
    if (q) { if (c === q && before[i - 1] !== '\\') q = null; }
    else if (c === "'" || c === '"') q = c;
  }
  return q !== null;
}

// T2205 — text inserted AT THE CARET (Variables palette, Ctrl+Space, the
// formula reference) must never glue onto a name already typed there. Measured
// on trial2: typing `equal` and then inserting a variable produced
// `equalget('previous_node…')` — one unknown function, which Baserow answers
// with a bare 500 on save. When the caret sits right after an identifier and
// the insert starts with one, the typed word is either a function the user
// meant to call (open its bracket) or something else (keep the two apart).
// Returns the text to insert. Exported for scripts/test_formula_insert_glue.cjs.
export function separateFromTypedName(before, text, funcNames) {
  const t = String(text ?? '');
  if (!/^[A-Za-z_]/.test(t) || inString(before)) return t;
  const m = String(before ?? '').match(/[A-Za-z_][A-Za-z0-9_]*$/);
  if (!m) return t;
  const known = funcNames instanceof Set ? funcNames : new Set(funcNames || []);
  return (known.has(m[0].toLowerCase()) ? '(' : ' ') + t;
}

// The insert for span [s, e) of `text`: only an EMPTY span (a caret, not a
// selection or a typed token being replaced) can glue onto a typed name.
function glueAt(text, s, e, ins, funcList) {
  if (s !== e) return ins;
  return separateFromTypedName(text.slice(0, s), ins, (funcList || []).map(fn => String(fn.name || '').toLowerCase()));
}

// T2494: is the open list still the one for this caret? React reports a select on the first mouse release
// after the box got its focus, although the caret did not move. Over the list of "Insert variable" that
// closed the list before the click, and nothing was inserted.
function caretStands(dd, s, e) { return !!dd && dd.context === 'insert' && dd.start === s && dd.end === e; }

export default function FormulaEditor({ value, onChange, tableId, fields, disabled, excludeFieldId,
                                        variables, placeholder, minHeight, insertApiRef }) {
  const varsMode = Array.isArray(variables);          // T141 — VARS dialect (Automations)
  const previewOn = !varsMode && tableId != null;     // live preview needs a table + a row
  const taRef = useRef(null);
  const backdropRef = useRef(null);
  const wrapRef = useRef(null);
  const pendingSelRef = useRef(null);   // [start, end] to restore after a controlled edit

  const [fieldList, setFieldList] = useState(() => (Array.isArray(fields) ? fields : null));
  // T1061 — the catalogue follows the dialect: VARS mode (automations) gets the
  // runtime functions, everything else the field ones.
  const funcTarget = varsMode ? 'automation' : 'field';
  const [funcList, setFuncList] = useState(() => _funcCaches[funcTarget] || []);
  // dropdown: null | { context:'inquote'|'insert', items:[{kind,name,type?,signature?}], active, start, end }
  const [dd, setDd] = useState(null);
  const [refOpen, setRefOpen] = useState(false);
  const [refQuery, setRefQuery] = useState('');
  // live single-row preview
  const [previewRowId, setPreviewRowId] = useState(null);
  const [previewLabel, setPreviewLabel] = useState(null);  // primary-field label of the explicitly picked row (null = auto)
  const [pickerOpen, setPickerOpen] = useState(false);
  const pickerBtnRef = useRef(null);
  const [preview, setPreview] = useState(null);           // {value, error, unsupported, rowId, rowLabel}
  const [previewBusy, setPreviewBusy] = useState(false);

  // ── load the function catalogue once (per dialect) ──
  useEffect(() => {
    let on = true;
    loadFunctions(funcTarget).then(f => { if (on) setFuncList(f); });
    return () => { on = false; };
  }, [funcTarget]);

  // ── load the field list from the schema if the parent didn't supply one ──
  useEffect(() => {
    if (Array.isArray(fields)) { setFieldList(fields); return; }
    if (tableId == null) return;
    let on = true;
    apiGet('/api/raw/tables/' + encodeURIComponent(tableId) + '/schema')
      .then(r => { if (on) setFieldList(Array.isArray(r?.fields) ? r.fields : []); })
      .catch(() => { if (on) setFieldList([]); });
    return () => { on = false; };
  }, [tableId, fields]);

  // ── live single-row preview (debounced; FIELD dialect only) ──
  useEffect(() => {
    if (!previewOn) return;
    let on = true; const ctrl = new AbortController();   // T2491: a newer text cancels the request, not only its answer
    setPreviewBusy(true);
    const h = setTimeout(() => {
      apiPost('/api/raw/tables/' + encodeURIComponent(tableId) + '/formula-preview', { formula: value, rowId: previewRowId }, { signal: ctrl.signal })
        .then(r => { if (!on) return; setPreview(r); if (previewRowId == null && r?.rowId != null) setPreviewRowId(r.rowId); })
        .catch(() => { if (on) setPreview({ value: null, error: 'Preview failed', unsupported: false }); })
        .finally(() => { if (on) setPreviewBusy(false); });
    }, 350);
    return () => { on = false; clearTimeout(h); ctrl.abort(); };
  }, [value, previewRowId, tableId, previewOn]);

  // Insertable references. FIELD dialect = the table's fields (exclude the field
  // being edited — a formula can't reference itself, and Baserow would reject it
  // on save anyway). VARS dialect = whatever the parent hands us; `expr` is what
  // gets inserted, `name` is what the user searches for.
  const fieldNames = useMemo(() => {
    if (varsMode) {
      return (variables || [])
        .filter(v => v && v.name && v.expr)
        .map(v => ({ name: v.name, type: v.type, expr: v.expr, group: v.group }));
    }
    return (fieldList || [])
      .filter(f => f && f.name && f.id !== excludeFieldId)
      .map(f => ({ name: f.name, type: f.type }));
  }, [varsMode, variables, fieldList, excludeFieldId]);

  // ── functions grouped (S0 order) for the reference panel ──
  const funcGroups = useMemo(() => {
    const by = {};
    for (const fn of funcList) (by[fn.group] = by[fn.group] || []).push(fn);
    const out = [];
    for (const g of GROUP_ORDER) if (by[g]) out.push([g, by[g]]);
    for (const g of Object.keys(by)) if (!GROUP_ORDER.includes(g)) out.push([g, by[g]]);
    return out;
  }, [funcList]);

  const refResults = useMemo(() => {
    const q = refQuery.trim().toLowerCase();
    if (!q) return funcGroups;
    const out = [];
    for (const [g, fns] of funcGroups) {
      const m = fns.filter(fn =>
        fn.name.toLowerCase().includes(q) ||
        (fn.signature || '').toLowerCase().includes(q) ||
        (fn.note || '').toLowerCase().includes(q));
      if (m.length) out.push([g, m]);
    }
    return out;
  }, [funcGroups, refQuery]);

  // ── restore the caret after a programmatic (controlled) edit ──
  useLayoutEffect(() => {
    if (pendingSelRef.current && taRef.current) {
      const [s, e] = pendingSelRef.current;
      try { taRef.current.setSelectionRange(s, e); } catch { /* noop */ }
      pendingSelRef.current = null;
    }
  });

  const closeDd = () => setDd(null);
  useEscapeKey(() => { if (dd) setDd(null); else if (refOpen) setRefOpen(false); }, !!dd || refOpen);

  // ── decide which (if any) autocomplete should be open for (text, caret) ──
  function recompute(text, caret) {
    if (disabled) { setDd(null); return; }
    const before = text.slice(0, caret);
    // 1) caret inside an open field('… / field("… → fields only (name goes in).
    //    VARS dialect has no field('…') references, so this branch is skipped.
    const fm = varsMode ? null : before.match(/field\(\s*(['"])([^'")]*)$/);
    if (fm) {
      const partial = fm[2];
      const q = partial.trim().toLowerCase();
      const items = fieldNames
        .filter(f => !q || f.name.toLowerCase().includes(q))
        .slice(0, 50)
        .map(f => ({ kind: 'field', name: f.name, type: f.type }));
      setDd(items.length
        ? { context: 'inquote', items, active: 0, start: caret - partial.length, end: caret }
        : null);
      return;
    }
    // 2) typing a bare identifier, not inside a string → fields (top) + functions
    const tokenM = before.match(/[A-Za-z_][A-Za-z0-9_]*$/);
    if (tokenM && !inString(before)) {
      const token = tokenM[0];
      const q = token.toLowerCase();
      const fItems = fieldNames
        .filter(f => f.name.toLowerCase().includes(q))
        .slice(0, 8)
        .map(f => ({ kind: 'field', name: f.name, type: f.type, expr: f.expr }));
      const cItems = funcList
        .filter(fn => fn.name.toLowerCase().startsWith(q))
        .slice(0, 50)
        .map(fn => ({ kind: 'func', name: fn.name, signature: fn.signature }));
      const items = fItems.concat(cItems);
      if (items.length) {
        setDd({ context: 'insert', items, active: 0, start: caret - token.length, end: caret });
        return;
      }
    }
    setDd(null);
  }

  // ── controlled-edit helper: set value, remember caret, refresh dropdown ──
  function applyEdit(newText, selStart, selEnd) {
    pendingSelRef.current = [selStart, selEnd == null ? selStart : selEnd];
    onChange(newText);
    recompute(newText, selStart);
  }

  // ── external insert bridge (T144 S2) ──
  // A parent (e.g. the automations VariablePicker) can splice text at the live
  // caret without reimplementing the caret/selection bookkeeping. Reads the
  // textarea directly (ta.value/selection), so it never closes over stale state.
  if (insertApiRef) {
    insertApiRef.current = {
      insert(text, caretBack = 0) {
        const ta = taRef.current; if (!ta || disabled) return;
        const cur = ta.value;
        const s = ta.selectionStart ?? cur.length;
        const e = ta.selectionEnd ?? s;
        const ins = glueAt(cur, s, e, text, funcList); applyEdit(cur.slice(0, s) + ins + cur.slice(e), s + ins.length - caretBack);   // T2205
        try { ta.focus(); } catch { /* noop */ }
      },
    };
  }

  // ── insert a chosen item (field or function) over the captured span ──
  function chooseItem(item, ctx) {
    const ta = taRef.current; if (!ta || !item) return;
    const { start, end } = ctx;
    if (item.kind === 'func') {
      const ins = glueAt(value, start, end, item.name + '(', funcList);   // Ctrl+Space = empty span (T2205)
      applyEdit(value.slice(0, start) + ins + ')' + value.slice(end), start + ins.length);
    } else if (item.expr) {                             // VARS dialect: insert the node reference verbatim
      const ins = glueAt(value, start, end, item.expr, funcList); applyEdit(value.slice(0, start) + ins + value.slice(end), start + ins.length);
    } else if (ctx.context === 'inquote') {            // replace partial inside field('…')
      let nv = value.slice(0, start) + item.name + value.slice(end);
      let caret = start + item.name.length;
      const quoteChar = value[start - 1];               // the opening quote
      if (nv[caret] !== quoteChar) nv = nv.slice(0, caret) + quoteChar + nv.slice(caret);
      caret += 1;                                        // past closing quote
      if (nv[caret] !== ')') nv = nv.slice(0, caret) + ')' + nv.slice(caret);
      caret += 1;                                        // past )
      applyEdit(nv, caret);
    } else {                                            // insert a full field('Name')
      const ins = glueAt(value, start, end, 'field(' + quoteTitle(item.name) + ')', funcList);
      applyEdit(value.slice(0, start) + ins + value.slice(end), start + ins.length);
    }
    setDd(null);
    ta.focus();
  }

  function acceptActive() {
    if (!dd) return;
    chooseItem(dd.items[dd.active] || dd.items[0], dd);
  }

  // ── open the field list in insert mode (button / Ctrl+Space) ──
  function openInsertField() {
    const ta = taRef.current; if (!ta || disabled) return;
    const items = fieldNames.slice(0, 200).map(f => ({ kind: 'field', name: f.name, type: f.type, expr: f.expr }));
    if (!items.length) return;
    ta.focus();
    setDd({ context: 'insert', items, active: 0, start: ta.selectionStart, end: ta.selectionEnd });
  }

  // ── insert a function from the reference panel at the caret ──
  function insertFunction(fn) {
    const ta = taRef.current; if (!ta || disabled) return;
    ta.focus();
    const s = ta.selectionStart == null ? value.length : ta.selectionStart;
    const e = ta.selectionEnd == null ? s : ta.selectionEnd;
    const ins = glueAt(value, s, e, fn.name + '(', funcList);
    applyEdit(value.slice(0, s) + ins + ')' + value.slice(e), s + ins.length);
    setRefOpen(false);
  }

  // ── key handling ──
  function onKeyDown(e) {
    if (dd) {                                            // dropdown navigation wins
      if (e.key === 'ArrowDown') { e.preventDefault(); setDd(d => d && ({ ...d, active: (d.active + 1) % d.items.length })); return; }
      if (e.key === 'ArrowUp')   { e.preventDefault(); setDd(d => d && ({ ...d, active: (d.active - 1 + d.items.length) % d.items.length })); return; }
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); acceptActive(); return; }
      // Escape is handled by useEscapeKey (closes the dropdown, not the modal)
    }
    if (disabled) return;
    if ((e.ctrlKey || e.metaKey) && (e.code === 'Space' || e.key === ' ')) { e.preventDefault(); openInsertField(); return; }

    const ta = e.target;
    const s = ta.selectionStart, en = ta.selectionEnd;
    const ch = e.key;

    // type-over: typing a closer that already sits under a collapsed caret
    if ((ch === ')' || ch === ']' || ch === '}' || ch === "'" || ch === '"') && s === en && value[s] === ch) {
      e.preventDefault();
      ta.setSelectionRange(s + 1, s + 1);
      recompute(value, s + 1);
      return;
    }
    // auto-close brackets / quotes (wrap any selection)
    const closers = { '(': ')', '[': ']', '{': '}', "'": "'", '"': '"' };
    if (closers[ch]) {
      e.preventDefault();
      const sel = value.slice(s, en);
      applyEdit(value.slice(0, s) + ch + sel + closers[ch] + value.slice(en), s + 1, s + 1 + sel.length);
      return;
    }
    // backspace on an empty auto-pair → delete both sides
    if (ch === 'Backspace' && s === en && s > 0) {
      const left = value[s - 1], right = value[s];
      if (closers[left] && closers[left] === right) {
        e.preventDefault();
        applyEdit(value.slice(0, s - 1) + value.slice(s + 1), s - 1);
        return;
      }
    }
  }

  function onChangeTa(e) {
    const text = e.target.value;
    onChange(text);
    recompute(text, e.target.selectionStart);
  }

  function onSelectTa(e) {
    if (pendingSelRef.current || caretStands(dd, e.target.selectionStart, e.target.selectionEnd)) return;   // programmatic restore; T2494
    recompute(e.target.value, e.target.selectionStart);
  }

  const html = useMemo(() => {
    const ph = placeholder || PLACEHOLDER;
    if (!value) return '<span style="color:var(--fg-faint)">' + escapeHtml(ph) + '</span>\u200b';
    // trailing zwsp keeps a final newline's line box
    return (varsMode ? highlightVarsHtml(value) : highlightHtml(value)) + '\u200b';
  }, [value, varsMode, placeholder]);

  // grouped-dropdown header logic (only when both kinds are present)
  const ddHasFields = !!(dd && dd.items.some(i => i.kind === 'field'));
  const ddHasFuncs = !!(dd && dd.items.some(i => i.kind === 'func'));
  const ddHeaders = ddHasFields && ddHasFuncs;

  const tbBtn = (off, on) => ({
    display: 'flex', alignItems: 'center', gap: 5,
    background: on ? 'rgb(var(--accent-tint-rgb) / 0.10)' : 'none',
    border: '1px solid ' + (on ? ACCENT : 'var(--line)'), borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '3px 8px',
    cursor: off ? 'not-allowed' : 'pointer', color: on ? ACCENT : 'var(--fg-muted)',
    opacity: off ? 0.5 : 1,
  });

  // ── render the live preview result (value / error / unsupported) ──
  const renderPreview = () => {
    if (!value.trim()) return <span style={{ color: 'var(--fg-faint)' }}>—</span>;
    if (!preview) return <span style={{ color: 'var(--fg-faint)' }}>…</span>;
    if (preview.unsupported)
      return <span title={preview.error || ''} style={{ color: '#b45309' }}>preview unavailable</span>;
    if (preview.error)
      return (
        <span title={preview.error} style={{ display: 'inline-flex', alignItems: 'flex-start', gap: 4, color: '#dc2626' }}>
          <AlertTriangle size={12} style={{ flexShrink: 0, marginTop: 2 }} />
          <span style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{preview.error}</span>
        </span>
      );
    const v = preview.value;
    // the bare value exactly as it lands in the field — no leading '=' (that
    // belongs to the formula, not the result), wraps/grows for long values
    return (
      <span style={{ fontFamily: METRICS.fontFamily, fontSize: 12.5, /* edablo-lint-allow-font (mono optical size, T971 ruling) */ color: 'var(--fg)',
                     whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
        {v === '' ? <span style={{ color: 'var(--fg-faint)' }}>(blank)</span> : v}
      </span>
    );
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {/* editor: in-flow backdrop sizes the box; transparent textarea overlays it */}
      <div ref={wrapRef}
        style={{ position: 'relative', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                 background: 'var(--canvas)', minHeight: minHeight || 64, overflow: 'hidden',
                 opacity: disabled ? 0.6 : 1 }}>
        <div ref={backdropRef} aria-hidden
          style={{ ...METRICS, position: 'relative', minHeight: minHeight || 64, overflow: 'hidden',
                   pointerEvents: 'none', color: 'var(--fg)' }}
          dangerouslySetInnerHTML={{ __html: html }} />
        <textarea ref={taRef} value={value} disabled={disabled} spellCheck={false}
          onChange={onChangeTa} onKeyDown={onKeyDown}
          onScroll={() => { if (backdropRef.current && taRef.current) { backdropRef.current.scrollTop = taRef.current.scrollTop; backdropRef.current.scrollLeft = taRef.current.scrollLeft; } }}
          onSelect={onSelectTa}
          style={{ ...METRICS, position: 'absolute', inset: 0, zIndex: 1, width: '100%', height: '100%',
                   resize: 'none', outline: 'none', background: 'transparent',
                   color: 'transparent', caretColor: 'var(--fg)', overflow: 'hidden' }} />
      </div>

      {/* toolbar */}
      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        <button type="button" onMouseDown={e => e.preventDefault()} onClick={openInsertField}
          disabled={disabled || !fieldNames.length}
          title={varsMode ? 'Insert a variable (Ctrl+Space)' : 'Insert a field reference (Ctrl+Space)'}
          className="text-2xs" style={tbBtn(disabled || !fieldNames.length, false)}>
          <Braces size={12} /> {varsMode ? 'Insert variable' : 'Insert field'}
        </button>
        <button type="button" onClick={() => setRefOpen(o => !o)}
          title="Browse every Baserow formula function" className="text-2xs" style={tbBtn(false, refOpen)}>
          <BookOpen size={12} /> Show formulas{funcList.length ? ' (' + funcList.length + ')' : ''}
        </button>
      </div>

      {/* live single-row preview — always shown; the picked row + value fill in
          once loaded so the panel never pops in from nowhere. Row picker =
          shared RowPickerPopover — searches EVERY row in the table
          (not a capped sample) and shows the primary field as Baserow returns
          it (no float() round-trip), same picker the webhook test-call uses. */}
      {previewOn && (
      <div className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', 
                    background: 'var(--canvas)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: '5px 8px' }}>
        <span className="text-2xs" style={{ color: 'var(--fg-faint)', fontWeight: 700, textTransform: 'uppercase',
                       letterSpacing: '0.04em', flexShrink: 0 }}>Preview</span>
        <button type="button" ref={pickerBtnRef} onClick={() => setPickerOpen(o => !o)} className="text-xs"
          disabled={tableId == null}
          style={{ display: 'flex', alignItems: 'center', maxWidth: '55%', padding: '3px 8px',
                   border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--surface)',
                   color: previewLabel ? 'var(--fg)' : 'var(--fg-faint)',
                   cursor: tableId == null ? 'not-allowed' : 'pointer', overflow: 'hidden' }}>
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {previewLabel || 'example row (auto)'}
          </span>
        </button>
        {pickerOpen && (
          <RowPickerPopover anchorRef={pickerBtnRef} tableId={tableId} noRowLabel="Auto (first row)"
            onClose={() => setPickerOpen(false)}
            onPick={(row, lbl) => { setPickerOpen(false); setPreviewRowId(row ? (row.Id ?? row.id) : null); setPreviewLabel(row ? (lbl || null) : null); }} />
        )}
        <div style={{ flex: '1 1 100%', minWidth: 0, paddingLeft: 2,
                      opacity: previewBusy ? 0.5 : 1, transition: 'opacity 0.1s' }}>
          {renderPreview()}
        </div>
      </div>
      )}

      {/* full formula reference — filterable, scrollable, click to insert */}
      {refOpen && (
        <div style={{ border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--surface)', overflow: 'hidden' }}>
          <div style={{ padding: '7px 8px', borderBottom: '1px solid var(--line)' }}>
            <input autoFocus value={refQuery} onChange={e => setRefQuery(e.target.value)}
              placeholder="Filter functions… (e.g. date, if, concat)"
              onKeyDown={e => { if (e.key === 'Escape') { e.stopPropagation(); if (refQuery) setRefQuery(''); else setRefOpen(false); } }}
              className="text-xs" style={{ width: '100%', padding: '5px 8px', border: '1px solid var(--line)',
                       borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)', color: 'var(--fg)', outline: 'none' }} />
          </div>
          <div style={{ maxHeight: 260, overflowY: 'auto', padding: '4px 0' }}>
            {refResults.length === 0 && (
              <div className="text-xs" style={{ padding: '8px 10px', color: 'var(--fg-faint)' }}>
                {funcList.length ? 'No matching functions.' : 'Loading…'}
              </div>
            )}
            {refResults.map(([g, fns]) => (
              <div key={g}>
                <div className="text-2xs" style={{ padding: '6px 10px 2px', fontWeight: 700, color: 'var(--fg-faint)',
                              textTransform: 'uppercase', letterSpacing: '0.04em' }}>{GROUP_LABEL[g] || g}</div>
                {fns.map(fn => (
                  <button key={fn.name} type="button" onMouseDown={e => e.preventDefault()} onClick={() => insertFunction(fn)}
                    style={{ display: 'block', width: '100%', textAlign: 'left', border: 'none',
                             background: 'transparent', cursor: 'pointer', padding: '5px 10px' }}
                    onMouseEnter={e => { e.currentTarget.style.background = 'var(--canvas)'; }}
                    onMouseLeave={e => { e.currentTarget.style.background = 'transparent'; }}>
                    <span style={{ fontFamily: METRICS.fontFamily, fontSize: 12.5, /* edablo-lint-allow-font (mono optical size, T971 ruling) */ color: 'var(--fg)' }}>{fn.signature || fn.name}</span>
                    {fn.note && <div className="text-2xs" style={{ color: 'var(--fg-muted)', marginTop: 1, lineHeight: 1.4 }}>{fn.note}</div>}
                  </button>
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* combined autocomplete dropdown */}
      {dd && (
        <SmartPortal anchor={wrapRef} placement="bottom-start" zIndex={9500} onClose={closeDd}>
          <div data-dropdown-keep
            style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                     boxShadow: 'var(--shadow-menu)', width: 320, maxHeight: 280,
                     overflowY: 'auto', padding: '4px 0' }}>
            {dd.items.map((it, i) => {
              const prev = dd.items[i - 1];
              const showHeader = ddHeaders && (i === 0 || (prev && prev.kind !== it.kind));
              const active = i === dd.active;
              return (
                <div key={it.kind + it.name + i}>
                  {showHeader && (
                    <div className="text-2xs" style={{ padding: '6px 10px 2px', fontWeight: 700, color: 'var(--fg-faint)',
                                  textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                      {it.kind === 'field' ? (varsMode ? 'Variables' : 'Fields') : 'Functions'}
                    </div>
                  )}
                  <button type="button" onMouseDown={e => e.preventDefault()} onClick={() => chooseItem(it, dd)}
                    onMouseEnter={() => setDd(d => d && ({ ...d, active: i }))}
                    style={{ display: 'flex', alignItems: 'center', gap: 8, width: '100%', padding: '5px 10px',
                             border: 'none', textAlign: 'left',
                             background: active ? 'rgba(251,146,60,0.10)' : 'transparent',
                             cursor: 'pointer', color: 'var(--fg)' }}>
                    {it.kind === 'func' ? (
                      <>
                        <SquareFunction size={14} style={{ color: 'var(--fg-faint)', flexShrink: 0 }} />
                        <span style={{ fontFamily: METRICS.fontFamily, fontSize: 12.5 /* edablo-lint-allow-font (mono optical size, T971 ruling) */ }}>{it.name}</span>
                        {it.signature && (
                          <span className="text-2xs" style={{ marginLeft: 'auto', paddingLeft: 8, fontFamily: METRICS.fontFamily,
                                         color: 'var(--fg-faint)', whiteSpace: 'nowrap',
                                         overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: 168 }}>
                            {it.signature}
                          </span>
                        )}
                      </>
                    ) : (
                      <>
                        <FieldTypeIcon uidt={varsMode ? it.type : modelTypeToUidt(it.type)} size={14}
                          style={{ color: BLUE, flexShrink: 0 }} />
                        <span style={{ fontFamily: METRICS.fontFamily, fontSize: 12.5, /* edablo-lint-allow-font (mono optical size, T971 ruling) */ color: BLUE, overflow: 'hidden',
                                       textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{it.name}</span>
                      </>
                    )}
                  </button>
                </div>
              );
            })}
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
