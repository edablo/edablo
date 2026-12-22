// SPDX-License-Identifier: AGPL-3.0-or-later
// components/InlineMdInput.jsx
// WYSIWYG editor for short descriptions: you see BOLD, never `**bold**`.
// Same feel as RichTextEditor (edit in place, floating toolbar on focus,
// Escape / click-away to dismiss) and it borrows that file's Btn/Sep so there
// is one button style, not two -- but the mechanics differ in one decisive
// way: RichTextEditor emits innerHTML, this one emits MARKDOWN.
//
// Why the round-trip instead of just storing HTML like the long-text field:
// `config.description` is read as plain text elsewhere (search in
// RecordFieldPicker, presence check in sectionHeaderState, `title=` tooltips),
// so HTML in that slot would break those quietly. See utils/inlineMd.js.
//
// Toolbar is bold / italic / link only. A description is a caption -- headings,
// lists and alignment belong to the long-text editor, not here.
import { useRef, useEffect, useCallback, useState, forwardRef, useImperativeHandle } from 'react';
import { Bold, Italic, Link2 } from 'lucide-react';
import SmartPortal from './SmartPortal';
import { askAndInsertLink } from '../utils/editorLink';   // T2491
import useEscapeKey from '../hooks/useEscapeKey';
import { Btn, Sep } from './RichTextEditor';
import { inlineMdToHtml, htmlToInlineMd } from '../utils/inlineMd';

// T1317: forwardRef so a sibling control (the field-token picker in
// CommonFields) can insert text AT THE CARET through `ref.current.insertText`.
// The caret is remembered on every keyup / mouseup / blur, because the picker
// is a <select> outside this element: choosing from it blurs the editor first,
// and without the saved range the insert would land at position 0.
const InlineMdInput = forwardRef(function InlineMdInput({
  value = '',
  onChange,
  placeholder = '',
  minHeight = 52,
  className = '',
}, ref) {
  const wrapRef = useRef(null);
  const edRef   = useRef(null);
  const savedSel = useRef(null);
  // What we last pushed UP. Starts null (not '') so the mount pass always
  // paints, including for an empty description.
  const lastMd  = useRef(null);
  const [focused, setFocused] = useState(false);
  const [activeF, setActiveF] = useState({});

  // Mount + EXTERNAL value changes only. Without the `lastMd` guard every
  // keystroke would come back down as a prop and rewrite innerHTML, which
  // collapses the caret to position 0 mid-word. A value we did NOT produce --
  // the designer selecting a different widget while the config panel stays
  // mounted -- is a real change and does repaint.
  useEffect(() => {
    const v = value ?? '';
    if (v === lastMd.current) return;
    lastMd.current = v;
    if (edRef.current) edRef.current.innerHTML = inlineMdToHtml(v);
  }, [value]);

  const checkActive = useCallback(() => {
    const s = {};
    try { s.bold = document.queryCommandState('bold'); } catch { /* unsupported */ }
    try { s.italic = document.queryCommandState('italic'); } catch { /* unsupported */ }
    setActiveF(s);
  }, []);

  const emit = useCallback(() => {
    const md = htmlToInlineMd(edRef.current?.innerHTML ?? '');
    lastMd.current = md;
    onChange?.(md);
  }, [onChange]);

  const saveSel = () => {
    const sel = window.getSelection();
    if (sel?.rangeCount) savedSel.current = sel.getRangeAt(0).cloneRange();
  };
  const restoreSel = () => {
    if (!savedSel.current) return;
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(savedSel.current);
  };

  const exec = useCallback((cmd, val = null) => {
    restoreSel();
    edRef.current?.focus();
    document.execCommand(cmd, false, val);
    checkActive();
    emit();
  }, [checkActive, emit]);

  const handleInput = useCallback(() => { emit(); checkActive(); }, [emit, checkActive]);

  useImperativeHandle(ref, () => ({
    insertText(text) {
      const ed = edRef.current;
      if (!ed) return;
      const saved = savedSel.current;
      const inside = saved && ed.contains(saved.commonAncestorContainer);
      ed.focus();
      if (inside) {
        restoreSel();
      } else {
        // Never focused (or the range is stale): append at the end.
        const sel = window.getSelection();
        const r = document.createRange();
        r.selectNodeContents(ed); r.collapse(false);
        sel.removeAllRanges(); sel.addRange(r);
      }
      document.execCommand('insertText', false, text);
      saveSel();
      emit();
    },
  }), [emit]);

  // Paste is forced to PLAIN TEXT. Anything else would drop foreign markup
  // (spans, styles, whole tables) into a caption field, and the serialiser
  // would then have to decide what to do with it -- cheaper to never let it in.
  const handlePaste = useCallback((e) => {
    e.preventDefault();
    const text = e.clipboardData?.getData('text/plain') ?? '';
    document.execCommand('insertText', false, text);
    emit();
  }, [emit]);

  // Enter inserts a <br>, not a new <div>: one flat line-break mechanism that
  // serialises straight to \n and matches the whitespace-pre-wrap the display
  // side uses. Ctrl/Cmd+B / +I are handled explicitly so the toolbar highlight
  // stays in sync with the shortcut (the browser would apply the format either
  // way, but silently).
  const handleKeyDown = useCallback((e) => {
    if (e.key === 'Enter') { e.preventDefault(); exec('insertLineBreak'); return; }
    const mod = e.metaKey || e.ctrlKey;
    if (!mod) return;
    const k = e.key.toLowerCase();
    if (k === 'b') { e.preventDefault(); exec('bold'); }
    else if (k === 'i') { e.preventDefault(); exec('italic'); }
  }, [exec]);

  useEscapeKey(() => { setFocused(false); edRef.current?.blur(); }, focused);

  return (
    <div ref={wrapRef} style={{ position: 'relative' }}>
      {/* T1222: the link rule is explicit here on purpose. Until T1222 this control
          got blue underlined links from RichTextEditor's UNSCOPED [contenteditable]
          <style> block -- i.e. only while a rich-text editor happened to be mounted
          somewhere on the page. Scoping that block to .rte-edit removed the accident;
          this keeps the appearance, now as a decision. */}
      <style>{'.edablo-inlinemd[contenteditable]:empty::before{content:attr(data-placeholder);color:var(--fg-faint);pointer-events:none;}'
            + '.edablo-inlinemd a{color:#3b82f6;text-decoration:underline;}'}</style>

      {focused && (
        <SmartPortal anchor={wrapRef.current} placement="top-start" zIndex={9400} onClose={() => setFocused(false)}>
          <div data-dropdown-keep
            style={{
              display: 'flex', alignItems: 'center', gap: 1,
              padding: '4px 6px', background: 'var(--surface)',
              border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
              boxShadow: 'var(--shadow-menu)',
            }}>
            <Btn title="Bold (Ctrl+B)" icon={Bold} active={!!activeF.bold}
              onMouseDown={(e) => { e.preventDefault(); saveSel(); exec('bold'); }} />
            <Btn title="Italic (Ctrl+I)" icon={Italic} active={!!activeF.italic}
              onMouseDown={(e) => { e.preventDefault(); saveSel(); exec('italic'); }} />
            <Sep />
            <Btn title="Insert link" icon={Link2} active={false}
              onMouseDown={(e) => {
                e.preventDefault(); saveSel();
                askAndInsertLink(edRef.current, exec, emit);
              }} />
          </div>
        </SmartPortal>
      )}

      <div
        ref={edRef}
        contentEditable
        suppressContentEditableWarning
        role="textbox"
        aria-multiline="true"
        data-placeholder={placeholder || ''}
        // T1051: bg-surface. This is an editable surface and had none, so it was
        // invisible while the panel behind it was white and read as "not a field"
        // the moment the panel became canvas -- Title (FTA) went white and its
        // twin Description did not. Same surface for both, as the maintainer asked.
        className={'edablo-inlinemd w-full text-xs px-3 py-2 border border-line rounded-lg bg-surface focus:outline-none focus:border-accent whitespace-pre-wrap break-words ' + className}
        style={{ minHeight, color: 'var(--fg)' }}
        onInput={handleInput}
        onPaste={handlePaste}
        onKeyDown={handleKeyDown}
        onKeyUp={() => { checkActive(); saveSel(); }}
        onMouseUp={() => { checkActive(); saveSel(); }}
        onBlur={saveSel}
        onFocus={() => setFocused(true)}
      />
    </div>
  );
});

export default InlineMdInput;
