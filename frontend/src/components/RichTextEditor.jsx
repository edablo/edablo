// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RichTextEditor.jsx
// WYSIWYG rich text editor — edit IN PLACE (no editor box / no permanent
// toolbar chrome). The content sits inline exactly where it is displayed; on
// focus a single FLOATING toolbar appears above the field (formatting on the
// left + the AI assist button on the right) and disappears on click-away or
// Escape. This keeps the field looking like plain in-place text until you
// click into it, matching the section/record-detail display.
//
// Reuse, no new mechanics: SmartPortal anchors the floating toolbar (and the
// nested AI popover) to the field with proper click-away; useEscapeKey closes
// it; mdToHtml/DOMPurify is the single sanitise path for both display and the
// accepted AI proposal.

import { useRef, useEffect, useCallback, useState } from 'react';
import { ACCENT } from '../constants';
import { Bold, Italic, Underline, Strikethrough, Pilcrow, List, ListOrdered, AlignLeft, AlignCenter, AlignRight, Link2, Sparkles } from 'lucide-react';
import { mdToHtml, sanitizePastedHtml } from './RichTextCell';
import './RichTextCell.css';   // T1222: the shared .rte-view/.rte-edit geometry
import RichTextAiAssist from './RichTextAiAssist';
import SmartPortal from './SmartPortal';
import { askAndInsertLink } from '../utils/editorLink';   // T2491
import useEscapeKey from '../hooks/useEscapeKey';

// Exported (T269): InlineMdInput builds the description toolbar from the same
// two primitives, so both floating toolbars stay one button style, not two.
export function Btn({ title, icon: Icon, label, labelStyle, active, onMouseDown }) {
  const [hov, setHov] = useState(false);
  return (
    <button
      title={title}
      onMouseDown={onMouseDown}
      onMouseEnter={() => setHov(true)}
      onMouseLeave={() => setHov(false)}
      className="text-2xs" style={{
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        minWidth: 26, height: 24, padding: '0 5px',
        border: 'none', borderRadius: 'calc(8px * var(--radius-factor, 1))',
        background: active ? ACCENT : hov ? 'rgb(var(--accent-tint-rgb) / 0.14)' : 'transparent',
        color: active ? 'var(--accent-fg)' : 'var(--fg-muted)',
        fontWeight: 600, cursor: 'pointer',
        fontFamily: 'inherit', transition: 'background 0.1s',
        userSelect: 'none',
      }}
    >
      {Icon ? <Icon size={14} /> : <span style={labelStyle}>{label}</span>}
    </button>
  );
}

export function Sep() {
  return <span style={{ width: 1, height: 18, background: 'var(--line)', margin: '0 3px', display: 'inline-block', flexShrink: 0 }} />;
}


const CMDS = [
  [
    { cmd: 'bold',         icon: Bold,          title: 'Bold' },
    { cmd: 'italic',       icon: Italic,        title: 'Italic' },
    { cmd: 'underline',    icon: Underline,     title: 'Underline' },
    { cmd: 'strikeThrough',icon: Strikethrough, title: 'Strikethrough' },
  ],
  [
    { cmd: 'formatBlock', value: 'H1', label: 'H1', labelStyle: { fontWeight: 700 }, title: 'Heading 1' },
    { cmd: 'formatBlock', value: 'H2', label: 'H2', labelStyle: { fontWeight: 700 }, title: 'Heading 2' },
    { cmd: 'formatBlock', value: 'P',  icon: Pilcrow, title: 'Paragraph' },
  ],
  [
    { cmd: 'insertUnorderedList', icon: List,         title: 'Bullet list' },
    { cmd: 'insertOrderedList',   icon: ListOrdered,  title: 'Numbered list' },
  ],
  [
    { cmd: 'justifyLeft',   icon: AlignLeft,   title: 'Align left' },
    { cmd: 'justifyCenter', icon: AlignCenter, title: 'Align centre' },
    { cmd: 'justifyRight',  icon: AlignRight,  title: 'Align right' },
  ],
];

export default function RichTextEditor({ value, onChange, minHeight = 140, placeholder = '', textClass = '', naked = false, fillHeight = false, color = 'var(--fg)', onEscape = undefined }) {
  const editorRef = useRef(null);
  const wrapRef   = useRef(null);
  const savedSel  = useRef(null);
  const aiBtnRef  = useRef(null);
  const [activeF, setActiveF] = useState({});
  const [focused, setFocused] = useState(false);
  const [aiOpen, setAiOpen]   = useState(false);
// Set innerHTML only on mount (value is treated as initial)
  useEffect(() => {
    if (editorRef.current) {
      editorRef.current.innerHTML = mdToHtml(value || '');
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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

  const checkActive = useCallback(() => {
    const s = {};
    CMDS.flat().forEach(c => {
      if (!c.value) try { s[c.cmd] = document.queryCommandState(c.cmd); } catch {}
    });
    setActiveF(s);
  }, []);

  const exec = useCallback((cmd, val = null) => {
    restoreSel();
    editorRef.current?.focus();
    document.execCommand(cmd, false, val);
    checkActive();
    onChange?.(editorRef.current?.innerHTML ?? '');
  }, [onChange, checkActive]);

  const handleInput = useCallback(() => {
    onChange?.(editorRef.current?.innerHTML ?? '');
    checkActive();
  }, [onChange, checkActive]);

  // T159: paste HTML *source* as real HTML. When the clipboard carries only
  // plain text that is actually HTML markup (an email's source pasted in), the
  // browser escapes < > into entities and stores the tags as text -- so the
  // field shows raw code instead of rendering. Detect that case and insert the
  // markup as HTML through sanitizePastedHtml (the display allow-list), so
  // it renders (and stores) as HTML. Ordinary text keeps the browser's default
  // paste.
  // T2313: a RICH clipboard (text/html) no longer goes to the browser's default
  // paste either -- that inserted third-party <img> tags into the live editor
  // (fetched, CSP-blocked, broken) and stored markup the display then drops.
  // It goes through sanitizePastedHtml: inert parse, external images become
  // "External image -- open" links, then the display allow-list.
  const handlePaste = useCallback((e) => {
    const cd = e.clipboardData;
    if (!cd) return;
    const html = cd.getData('text/html');
    const text = cd.getData('text/plain');
    if (html) {
      e.preventDefault();
      document.execCommand('insertHTML', false, sanitizePastedHtml(html));
      onChange?.(editorRef.current?.innerHTML ?? '');
      checkActive();
      return;
    }
    if (text && /<(!doctype|html|body|head|div|table|tr|td|th|p|span|h[1-6]|ul|ol|li|br|a|strong|b|em|i|u|blockquote|font|hr)\b/i.test(text)) {
      e.preventDefault();
      document.execCommand('insertHTML', false, sanitizePastedHtml(text));   // T2491: one path for every paste
      onChange?.(editorRef.current?.innerHTML ?? '');
      checkActive();
    }
  }, [onChange, checkActive]);

  // T2313: a drag-and-drop of HTML (an image or a selection dragged from another
  // page) is the same entry point as a rich paste; route it the same way. Files
  // and plain text keep the browser default.
  const handleDrop = useCallback((e) => {
    const html = e.dataTransfer?.getData('text/html');
    if (!html) return;
    e.preventDefault();
    const pos = document.caretRangeFromPoint?.(e.clientX, e.clientY);
    if (pos) { const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(pos); }
    editorRef.current?.focus();
    document.execCommand('insertHTML', false, sanitizePastedHtml(html));
    onChange?.(editorRef.current?.innerHTML ?? '');
    checkActive();
  }, [onChange, checkActive]);

  // AI assist: read the live editor HTML, and apply an accepted proposal.
  // innerHTML is set only on mount (value is an initial), so accept writes the
  // DOM directly (through the same mdToHtml/DOMPurify allow-list as display)
  // and then pushes the result up via onChange.
  const getContent = useCallback(() => editorRef.current?.innerHTML ?? '', []);
  const acceptAi = useCallback((html) => {
    if (editorRef.current) {
      editorRef.current.innerHTML = mdToHtml(html || '');
      onChange?.(editorRef.current.innerHTML);
      checkActive();
    }
    setAiOpen(false);
  }, [onChange, checkActive]);

  // Close the floating toolbar on click-away (SmartPortal) — but keep it up
  // while the AI popover is open (the popover's anchor lives inside the
  // toolbar portal). Escape closes it too (unless the AI popover owns Escape).
  const closeToolbar = useCallback(() => { if (!aiOpen) setFocused(false); }, [aiOpen]);
  // T2595: `onEscape` -- a host that is a box of its own closes on the first Escape, as it did when
  // it opened without the caret; without it Escape leaves the field.
  useEscapeKey(() => { if (onEscape) return onEscape(); setFocused(false); editorRef.current?.blur(); }, focused && !aiOpen);

  const showRing = focused || aiOpen;

  return (
    <div ref={wrapRef}
      style={{ position: 'relative', borderRadius: 'calc(8px * var(--radius-factor, 1))', ...(fillHeight ? { display: 'flex', flexDirection: 'column', flex: 1, minHeight: 0 } : {}) }}>

      {/* Floating toolbar — appears on focus, anchored above the field */}
      {showRing && (
        <SmartPortal anchor={wrapRef.current} placement="top-start" zIndex={9400} onClose={closeToolbar}>
          <div data-dropdown-keep
            style={{
              display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 1,
              padding: '4px 6px', background: 'var(--surface)',
              border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
              boxShadow: 'var(--shadow-menu)',
            }}>
            {CMDS.map((group, gi) => (
              <span key={gi} style={{ display: 'inline-flex', alignItems: 'center', gap: 1 }}>
                {group.map(c => (
                  <Btn key={c.cmd + (c.value || '')}
                    title={c.title} icon={c.icon} label={c.label} labelStyle={c.labelStyle}
                    active={!c.value && !!activeF[c.cmd]}
                    onMouseDown={(e) => { e.preventDefault(); saveSel(); exec(c.cmd, c.value || null); }}
                  />
                ))}
                <Sep />
              </span>
            ))}
            <Btn title="Insert link" icon={Link2} active={false}
              onMouseDown={(e) => {
                e.preventDefault(); saveSel();
                askAndInsertLink(editorRef.current, exec, handleInput);
              }}
            />
            <Sep />
            {/* AI assist — one entry point (presets + free prompt) */}
            <button
              ref={aiBtnRef}
              type="button"
              title="AI assist — improve or write"
              onMouseDown={(e) => { e.preventDefault(); saveSel(); setAiOpen(o => !o); }}
              className="text-2xs" style={{
                display: 'inline-flex', alignItems: 'center', gap: 4,
                height: 24, padding: '0 9px',
                border: '1px solid ' + (aiOpen ? ACCENT : 'rgb(var(--accent-rgb) / 0.5)'),
                borderRadius: 'calc(8px * var(--radius-factor, 1))',
                background: aiOpen ? ACCENT : '#fff7ed',
                color: aiOpen ? '#fff' : '#9a3412', // edablo-lint-allow-literal (white on accent when open; amber ink on the tint)
                fontWeight: 700, cursor: 'pointer',
                fontFamily: 'inherit', userSelect: 'none', transition: 'background 0.1s',
              }}
            >
              <Sparkles size={14} /> AI
            </button>
          </div>
        </SmartPortal>
      )}

      {aiOpen && (
        <RichTextAiAssist
          anchorRef={aiBtnRef}
          getContent={getContent}
          onAccept={acceptAi}
          onClose={() => setAiOpen(false)}
        />
      )}

      {/* Editable — in place, no border; subtle accent ring on focus */}
      <div
        ref={editorRef}
        contentEditable
        suppressContentEditableWarning
        /* T1222: geometry (p/h1/h2/ul/ol/li/a/table) comes from the SHARED
           .rte-view/.rte-edit block in RichTextCell.css, so read mode and
           write mode cannot drift apart again. */
        className={'rte-edit' + (textClass ? ' ' + textClass : '')}
        data-placeholder={placeholder || ''}
        onInput={handleInput}
        onPaste={handlePaste}
        onDrop={handleDrop}
        onKeyUp={checkActive}
        onMouseUp={checkActive}
        onFocus={() => setFocused(true)}
        style={{
          outline: 'none',
          padding: naked ? 0 : '8px 10px',
          ...(fillHeight ? { flex: 1 } : { minHeight }),
          fontSize: textClass ? undefined : 13, /* edablo-lint-allow-font (config-driven fallback) */
          lineHeight: 1.65,
          // T1228: the HOST decides the ink, because read mode and write mode must
          // match and only the host knows which it paints. Default keeps every
          // existing caller (expanded cell, comment composer) exactly as it was;
          // FieldDisplay passes --fg-2, the token its .rte-view already uses.
          // NOT `inherit`: those other hosts declare no colour at all, so they
          // would pick up whatever ancestor happens to be nearest.
          color,
          wordBreak: 'break-word',
          borderRadius: 'calc(8px * var(--radius-factor, 1))',
          background: 'transparent',
          boxShadow: (!naked && showRing) ? '0 0 0 1.5px rgb(var(--accent-rgb) / 0.5)' : 'none',
          transition: 'box-shadow 0.1s', /* edablo-lint-allow-shadow (transition property name, not a class) */
        }}
      />

    </div>
  );
}
