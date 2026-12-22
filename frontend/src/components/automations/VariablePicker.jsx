// SPDX-License-Identifier: AGPL-3.0-or-later
// components/automations/VariablePicker.jsx — T144 S2.
// The Baserow-style insert palette for automation formulas: three tabs —
//   Data      — the node tree (Trigger → Row ID / fields, with type icons),
//   Functions — the AUTOMATION RUNTIME catalogue (T1061:
//               /api/ai/formula-functions?target=automation, one cached fetch
//               per session per dialect — NOT the field-formula list),
//   Operators — the comparison / logic / arithmetic tokens,
//
// ⚠ T1055: the Operators list below is the AUTOMATION RUNTIME vocabulary, which
// is NOT the field-formula one — `<>`, `not()`, `totext()` and `tonumber()` do
// not exist here and a node carrying them fails to SAVE (Baserow raises
// InvalidRuntimeFormula and answers 500). Measured as available: infix
// = > >= < <= and + - * /, plus not_equal(), and(), or(), if(), concat(), add().
// Negation is if(cond, false, true); text/number coercion is concat(x, '') /
// add(x, 0). The Functions tab serves the runtime catalogue (T1061).
// each searchable, each inserting AT THE CARET of the formula editor through
// FormulaEditor's insertApiRef bridge (functions land as name(│), operators as
// ` op │`, variables as their verbatim get('previous_node…') reference — the
// editor's blue highlighting and the "Uses:" legend take it from there).
//
// Pure popover: no state beyond tab + query; the caller owns open/close.
import { useEffect, useMemo, useState } from 'react';
import { Search, Database, Sigma, Percent } from 'lucide-react';
import { FieldTypeIcon } from '../../utils/fieldTypeIcon';
import { loadFunctions } from '../FormulaEditor';

const OPERATORS = [
  { group: 'Comparison', items: [
    { label: '= (equal)', ins: ' = ' },
    { label: 'not_equal(a, b)', ins: 'not_equal(', back: 0, fn: true },
    { label: '> (greater than)', ins: ' > ' },
    { label: '>= (greater or equal)', ins: ' >= ' },
    { label: '< (less than)', ins: ' < ' },
    { label: '<= (less or equal)', ins: ' <= ' },
  ] },
  { group: 'Logic', items: [
    { label: 'and(a, b)', ins: 'and(', back: 0, fn: true },
    { label: 'or(a, b)', ins: 'or(', back: 0, fn: true },
    { label: 'if(cond, then, else)', ins: 'if(', back: 0, fn: true },
  ] },
  { group: 'Arithmetic', items: [
    { label: '+ (add)', ins: ' + ' },
    { label: '- (subtract)', ins: ' - ' },
    { label: '* (multiply)', ins: ' * ' },
    { label: '/ (divide)', ins: ' / ' },
  ] },
  { group: 'Text', items: [
    { label: "concat(a, b, …)", ins: 'concat(', back: 0, fn: true },
    { label: "concat(x, '') — as text", ins: "concat(", back: 0, fn: true },
    { label: 'add(x, 0) — as number', ins: 'add(', back: 0, fn: true },
  ] },
];

const TABS = [
  { id: 'data', label: 'Data', Icon: Database },
  { id: 'fn', label: 'Functions', Icon: Sigma },
  { id: 'op', label: 'Operators', Icon: Percent },
];

const rowCls = 'flex items-center gap-2 w-full text-left text-xs px-2 py-1.5 rounded-lg hover:bg-surface-2 text-fg-2';

export default function VariablePicker({ variables, onInsert, onClose }) {
  const [tab, setTab] = useState('data');
  const [q, setQ] = useState('');
  const [fns, setFns] = useState(null);          // null = loading

  useEffect(() => { loadFunctions('automation').then(setFns); }, []);

  const query = q.trim().toLowerCase();
  const vars = useMemo(() => {
    const list = Array.isArray(variables) ? variables : [];
    return query ? list.filter(v => v.name.toLowerCase().includes(query)) : list;
  }, [variables, query]);
  const groups = useMemo(() => {
    const m = new Map();
    for (const v of vars) {
      const g = v.group || 'Variables';
      if (!m.has(g)) m.set(g, []);
      m.get(g).push(v);
    }
    return [...m.entries()];
  }, [vars]);

  const fnGroups = useMemo(() => {
    if (!Array.isArray(fns)) return [];
    // catalogue entries: {name, signature, group, note} (baserow_formula_reference)
    const list = query
      ? fns.filter(f => String(f.name || '').toLowerCase().includes(query)
          || String(f.note || '').toLowerCase().includes(query))
      : fns;
    const m = new Map();
    for (const f of list) {
      const g = f.group || 'other';
      if (!m.has(g)) m.set(g, []);
      m.get(g).push(f);
    }
    return [...m.entries()];
  }, [fns, query]);

  const opGroups = useMemo(() => {
    if (!query) return OPERATORS;
    return OPERATORS
      .map(g => ({ ...g, items: g.items.filter(i => i.label.toLowerCase().includes(query)) }))
      .filter(g => g.items.length);
  }, [query]);

  // insert(text, caretBack): fn-style inserts get a closing paren with the
  // caret parked inside — same feel as the editor's own autocomplete.
  const ins = (text, fnStyle) => {
    onInsert(fnStyle ? text + ')' : text, fnStyle ? 1 : 0);
  };

  return (
    <div className="rounded-lg border border-line bg-surface shadow-menu w-[300px]">
      <div className="flex border-b border-line">
        {TABS.map(t => {
          const I = t.Icon;
          return (
            <button key={t.id} type="button" onClick={() => setTab(t.id)}
              className={'flex-1 inline-flex items-center justify-center gap-1 text-xs py-2 ' +
                (tab === t.id ? 'text-accent border-b-2 border-accent -mb-px font-medium' : 'text-fg-muted hover:text-fg-2')}>
              <I size={12} /> {t.label}
            </button>
          );
        })}
      </div>
      <div className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line">
        <Search size={12} className="text-fg-faint shrink-0" />
        <input autoFocus value={q} onChange={e => setQ(e.target.value)}
          onKeyDown={e => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }}
          placeholder="Search" className="flex-1 min-w-0 bg-transparent text-xs text-fg outline-none placeholder:text-fg-faint" />
      </div>

      <div className="max-h-64 overflow-y-auto p-1">
        {tab === 'data' && (groups.length === 0
          ? <p className="text-2xs text-fg-faint px-2 py-2">No variables{query ? ' match' : ' — pick the trigger’s table first'}.</p>
          : groups.map(([g, list]) => (
            <div key={g}>
              <div className="text-2xs uppercase tracking-wide text-fg-faint px-2 pt-2 pb-1">{g}</div>
              {list.map(v => (
                <button key={v.expr} type="button" className={rowCls} onClick={() => ins(v.expr, false)}>
                  <FieldTypeIcon uidt={v.type} size={12} className="shrink-0 text-accent" />
                  <span className="truncate">{v.name}</span>
                </button>
              ))}
            </div>
          )))}

        {tab === 'fn' && (fns == null
          ? <p className="text-2xs text-fg-faint px-2 py-2">Loading…</p>
          : fnGroups.length === 0
            ? <p className="text-2xs text-fg-faint px-2 py-2">No functions match.</p>
            : fnGroups.map(([g, list]) => (
              <div key={g}>
                <div className="text-2xs uppercase tracking-wide text-fg-faint px-2 pt-2 pb-1">{g}</div>
                {list.map(f => (
                  <button key={f.name} type="button" title={f.note || ''}
                    className={rowCls} onClick={() => ins(f.name + '(', true)}>
                    <Sigma size={12} className="shrink-0 text-accent" />
                    <span className="truncate font-mono">{f.signature || f.name}</span>
                  </button>
                ))}
              </div>
            )))}

        {tab === 'op' && opGroups.map(g => (
          <div key={g.group}>
            <div className="text-2xs uppercase tracking-wide text-fg-faint px-2 pt-2 pb-1">{g.group}</div>
            {g.items.map(i => (
              <button key={i.label} type="button" className={rowCls} onClick={() => ins(i.ins, !!i.fn)}>
                <span className="truncate font-mono">{i.label}</span>
              </button>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
