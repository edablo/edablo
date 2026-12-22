// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiInstructionEditor.jsx — T24: instruction editor for AI fill.
// Field references are PERSISTED by id ({field_XXXX}, rename-safe — the server's
// _fill_resolve_prompt resolves them from the live row) but DISPLAYED by the
// field's current name in blue, the same way FormulaEditor highlights field('…').
// The id<->name translation lives here; the parent keeps the canonical id-form
// flowing through value / onChange and never sees a name (so save/change-detection
// stay byte-identical).
//
// Insertion is caret-aware: typing "{" opens a field autocomplete (arrows/Enter/
// Tab to pick, Esc to dismiss) and the insert chips call the imperative
// insertField(id) at the current cursor. Both insert the DISPLAY (name) token and
// restore the caret after the change; the outgoing onChange is always id-form.
//
// Highlight technique (same as FormulaEditor): an aria-hidden backdrop <div>
// with IDENTICAL text metrics sits in flow and sizes the box (auto-grows); the
// textarea overlays it absolutely with transparent text + a visible caret. The
// textarea string holds the DISPLAY (name) form, so the two layers share the
// exact same characters and the colour stays aligned under the caret. Plain
// typing never transforms the textarea string, so the caret never jumps; the
// id-form is derived only for the outgoing onChange. DESKTOP ONLY.
import { forwardRef, useImperativeHandle, useMemo, useState, useRef, useEffect, useLayoutEffect } from 'react';

const BLUE = '#2563eb';
const AMBER = '#b45309';          // orphan ref ({field_XXXX} whose field is gone)
const MAX_SUGGEST = 8;
const MAX_USED = 4000;            // backend/router_ai_fill.py _FILL_MAX_PROMPT: the rest is not sent (T2491)

// Shared text metrics — backdrop and textarea MUST match exactly or the
// highlight drifts from the caret. fontFamily 'inherit' is identical for both
// siblings, so they stay in sync without naming a stack.
const METRICS = {
  fontFamily: 'inherit',
  fontSize: 13, /* edablo-lint-allow-font (textarea/overlay metric constant) */
  lineHeight: 1.55,
  letterSpacing: 'normal',
  padding: '8px 10px',
  whiteSpace: 'pre-wrap',
  wordBreak: 'break-word',
  margin: 0,
  border: 0,
  boxSizing: 'border-box',
};
const MIN_H = 76;

function escapeHtml(s) {
  return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

// {id-token} <-> {Name} translation. Only EXACT field names round-trip; any
// other {…} is left as plain text (a person may write braces for the model),
// and an unresolvable {field_XXXX} is kept literal so the broken ref is visible.
function toDisplay(idText, id2name) {
  return (idText || '').replace(/\{(field_\d+)\}/g,
    (m, id) => (id2name.has(id) ? '{' + id2name.get(id) + '}' : m));
}
function toCanonical(dispText, name2id) {
  return (dispText || '').replace(/\{([^{}]+)\}/g, (m, inner) => {
    const name = inner.trim();
    if (name2id.has(name)) return '{' + name2id.get(name) + '}';   // {Name} -> {field_X}
    if (/^field_\d+$/.test(name)) return '{' + name + '}';          // keep orphan id token
    return m;                                                       // free text, untouched
  });
}

// Is the caret sitting inside an open "{…" with no closing brace yet? Returns
// the brace index + the partial query, or null. Scanning back from the caret we
// stop at the nearest "{" (open token) or bail on "}" / newline (not a token).
function caretToken(text, caret) {
  let b = -1;
  for (let i = caret - 1; i >= 0; i--) {
    const ch = text[i];
    if (ch === '{') { b = i; break; }
    if (ch === '}' || ch === '\n') return null;
  }
  if (b < 0) return null;
  return { start: b, query: text.slice(b + 1, caret) };
}

const AiInstructionEditor = forwardRef(function AiInstructionEditor({
  value, onChange, fields, placeholder = '', disabled = false, excludeId = null,
}, ref) {
  const taRef = useRef(null);
  const backdropRef = useRef(null);
  const lastCanonRef = useRef(value);    // last id-form we emitted — echo guard
  const pendingCaretRef = useRef(null);  // caret to restore after a programmatic edit
  const prevQueryRef = useRef(null);     // last autocomplete query — keep active idx if unchanged

  const { id2name, name2id } = useMemo(() => {
    const i2n = new Map(), n2i = new Map();
    for (const f of (fields || [])) {
      if (f && f.id && typeof f.title === 'string') {
        i2n.set(f.id, f.title);
        if (!n2i.has(f.title)) n2i.set(f.title, f.id);   // names are unique per Baserow table
      }
    }
    return { id2name: i2n, name2id: n2i };
  }, [fields]);
  const fieldsSig = useMemo(() => JSON.stringify([...id2name.entries()]), [id2name]);

  // suggestion pool for the autocomplete — every field except the one being edited
  const suggestList = useMemo(
    () => [...id2name.entries()]
      .filter(([id]) => id !== excludeId)
      .map(([id, name]) => ({ id, name })),
    [id2name, excludeId],
  );

  // textarea holds the DISPLAY (name) form
  const [disp, setDisp] = useState(() => toDisplay(value, id2name));
  const [ac, setAc] = useState({ open: false, start: -1, query: '', items: [], active: 0 });

  // external value change (chip insert from elsewhere / prefill — not our echo) → resync
  useEffect(() => {
    if (value !== lastCanonRef.current) {
      lastCanonRef.current = value;
      setDisp(toDisplay(value, id2name));
    }
  }, [value]); // eslint-disable-line react-hooks/exhaustive-deps

  // fields arrived / changed → re-render names from the canonical we already hold
  useEffect(() => {
    setDisp(toDisplay(lastCanonRef.current, id2name));
  }, [fieldsSig]); // eslint-disable-line react-hooks/exhaustive-deps

  // restore caret + focus after any programmatic edit (chip / autocomplete insert)
  useLayoutEffect(() => {
    const p = pendingCaretRef.current;
    if (p != null && taRef.current) {
      taRef.current.focus();
      taRef.current.setSelectionRange(p, p);
      pendingCaretRef.current = null;
    }
  }, [disp]);

  function closeAc() { setAc(a => (a.open ? { ...a, open: false } : a)); }

  // commit a programmatically-built display string: update both layers, emit the
  // id-form, and queue the caret so it lands right after the inserted text.
  function commitDisp(newDisp, newCaret) {
    setDisp(newDisp);
    const canon = toCanonical(newDisp, name2id);
    lastCanonRef.current = canon;
    onChange(canon);
    pendingCaretRef.current = newCaret;
  }

  // recompute the autocomplete from the live textarea (DOM is the caret truth)
  function refreshTrigger(text, caret) {
    const tok = caretToken(text, caret);
    if (!tok) { prevQueryRef.current = null; closeAc(); return; }
    const ql = tok.query.toLowerCase();
    const items = suggestList.filter(s => s.name.toLowerCase().includes(ql)).slice(0, MAX_SUGGEST);
    if (items.length === 0) { prevQueryRef.current = tok.query; closeAc(); return; }
    const sameQ = prevQueryRef.current === tok.query;
    prevQueryRef.current = tok.query;
    setAc(prev => ({
      open: true, start: tok.start, query: tok.query, items,
      active: sameQ ? Math.min(prev.active, items.length - 1) : 0,
    }));
  }

  // accept an autocomplete item: replace "{partial" (+ a stray trailing "}") with {Name}
  function accept(item) {
    const el = taRef.current; if (!el) return;
    const text = el.value;
    const caret = el.selectionStart ?? text.length;
    const start = ac.start >= 0 ? ac.start : caret;
    const end = text[caret] === '}' ? caret + 1 : caret;
    const token = '{' + item.name + '}';
    commitDisp(text.slice(0, start) + token + text.slice(end), start + token.length);
    prevQueryRef.current = null;
    closeAc();
  }

  // imperative insert at the cursor (used by the parent's field chips); inserts the
  // DISPLAY token so it shows by name, persists by id via commitDisp's onChange.
  useImperativeHandle(ref, () => ({
    insertField(fieldId) {
      const el = taRef.current;
      const text = el ? el.value : disp;
      const selStart = el && el.selectionStart != null ? el.selectionStart : text.length;
      const selEnd = el && el.selectionEnd != null ? el.selectionEnd : selStart;
      const token = '{' + (id2name.get(fieldId) || fieldId) + '}';
      commitDisp(text.slice(0, selStart) + token + text.slice(selEnd), selStart + token.length);
      prevQueryRef.current = null;
      closeAc();
    },
  }));

  // plain typing: the textarea string IS what the user typed (no transform → caret
  // is never moved); derive the id-form for the parent and refresh the autocomplete.
  function onChangeTa(e) {
    const d = e.target.value;
    setDisp(d);
    const canon = toCanonical(d, name2id);
    lastCanonRef.current = canon;
    onChange(canon);
    refreshTrigger(d, e.target.selectionStart ?? d.length);
  }

  function onKeyDown(e) {
    if (!ac.open) return;   // closed → let keys through (Esc bubbles to close the modal)
    if (e.key === 'ArrowDown') { e.preventDefault(); setAc(a => ({ ...a, active: (a.active + 1) % a.items.length })); return; }
    if (e.key === 'ArrowUp') { e.preventDefault(); setAc(a => ({ ...a, active: (a.active - 1 + a.items.length) % a.items.length })); return; }
    if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); const it = ac.items[ac.active]; if (it) accept(it); return; }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); prevQueryRef.current = null; closeAc(); return; }
  }

  // caret moves that aren't list navigation can enter/leave a brace token → refresh
  function onCaretMaybeMoved(e) {
    if (ac.open && ['ArrowDown', 'ArrowUp', 'Enter', 'Tab', 'Escape'].includes(e.key)) return;
    const el = taRef.current; if (!el) return;
    refreshTrigger(el.value, el.selectionStart ?? 0);
  }

  const html = useMemo(() => {
    if (!disp) return '<span style="color:var(--fg-faint)">' + escapeHtml(placeholder) + '</span>\u200b';
    let out = '', last = 0, m;
    const re = /\{([^{}]+)\}/g;
    while ((m = re.exec(disp))) {
      out += escapeHtml(disp.slice(last, m.index));
      const name = m[1].trim();
      if (name2id.has(name))
        out += '<span style="color:' + BLUE + ';font-weight:500">' + escapeHtml(m[0]) + '</span>';
      else if (/^field_\d+$/.test(name))
        out += '<span style="color:' + AMBER + '">' + escapeHtml(m[0]) + '</span>';
      else
        out += escapeHtml(m[0]);
      last = m.index + m[0].length;
    }
    out += escapeHtml(disp.slice(last));
    return out + '\u200b';   // trailing zwsp keeps a final newline's line box
  }, [disp, name2id, placeholder]);

  return (
    // outer wrapper is relative (NOT clipped) so the autocomplete can escape the box
    <div style={{ position: 'relative' }}>
      {/* in-flow backdrop sizes the box; transparent textarea overlays it */}
      <div style={{ position: 'relative', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                    background: 'var(--canvas)', minHeight: MIN_H, overflow: 'hidden',
                    opacity: disabled ? 0.6 : 1 }}>
        <div ref={backdropRef} aria-hidden
          style={{ ...METRICS, position: 'relative', minHeight: MIN_H, overflow: 'hidden',
                   pointerEvents: 'none', color: 'var(--fg)' }}
          dangerouslySetInnerHTML={{ __html: html }} />
        <textarea ref={taRef} value={disp} disabled={disabled} spellCheck={false}
          onChange={onChangeTa}
          onKeyDown={onKeyDown}
          onKeyUp={onCaretMaybeMoved}
          onClick={onCaretMaybeMoved}
          onBlur={() => setTimeout(closeAc, 100)}
          onScroll={() => { if (backdropRef.current && taRef.current) { backdropRef.current.scrollTop = taRef.current.scrollTop; backdropRef.current.scrollLeft = taRef.current.scrollLeft; } }}
          style={{ ...METRICS, position: 'absolute', inset: 0, zIndex: 1, width: '100%', height: '100%',
                   resize: 'none', outline: 'none', background: 'transparent',
                   color: 'transparent', caretColor: 'var(--fg)', overflow: 'hidden' }} />
      </div>

      {(value || '').length > MAX_USED && (
        <div className="text-2xs" style={{ marginTop: 4, color: AMBER }} data-ai-too-long="1">
          The AI reads the first {MAX_USED} characters. This instruction has {value.length}.
        </div>
      )}

      {ac.open && ac.items.length > 0 && (
        <div role="listbox"
          style={{ position: 'absolute', top: '100%', left: 0, marginTop: 4, zIndex: 30,
                   minWidth: 180, maxWidth: '100%', maxHeight: 200, overflowY: 'auto',
                   background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                   boxShadow: 'var(--shadow-menu)' }}>
          {ac.items.map((it, i) => (
            <div key={it.id} role="option" aria-selected={i === ac.active}
              onMouseDown={e => { e.preventDefault(); accept(it); }}
              onMouseEnter={() => setAc(a => ({ ...a, active: i }))}
              className="text-sm" style={{ padding: '5px 10px', cursor: 'pointer', whiteSpace: 'nowrap',
                       color: i === ac.active ? '#fff' /* edablo-lint-allow-literal (white on BLUE, not accent -- T1494 checked) */ : 'var(--fg)',
                       background: i === ac.active ? BLUE : 'transparent' }}>
              {it.name}
            </div>
          ))}
        </div>
      )}
    </div>
  );
});

export default AiInstructionEditor;
