// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RichTextSourceEditor.jsx
// Raw-source editor for LongText fields with an explicit render_mode
// (markdown | html). T159 renders these fields by an explicit mode; the WYSIWYG
// (contentEditable) editor would rewrite the markup and drop hand-authored
// HTML / Markdown, so the editable surface here is a plain monospace textarea
// over the RAW stored string -- edit the source, render on display. The WYSIWYG
// editor (RichTextEditor) stays for render_mode 'auto' / unset.
import { useState } from 'react';

export default function RichTextSourceEditor({
  value, onChange, minHeight = 140, placeholder = '',
  naked = false, fillHeight = false, mode = 'markdown',
}) {
  // Baserow rich-text values sometimes arrive shaped {value, mentions}; edit the
  // underlying string, never the wrapper object.
  const raw = value && typeof value === 'object' && 'value' in value ? value.value : value;
  const [focused, setFocused] = useState(false);
  return (
    <textarea
      value={raw ?? ''}
      spellCheck={false}
      autoComplete="off"
      onChange={e => onChange?.(e.target.value)}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      placeholder={placeholder || (mode === 'html' ? '<p>HTML source...</p>' : 'Markdown source...')}
      style={{
        width: '100%',
        boxSizing: 'border-box',
        ...(fillHeight ? { flex: 1, minHeight: 0 } : { minHeight }),
        padding: naked ? '0' : '8px 10px',
        fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
        fontSize: 12.5, /* edablo-lint-allow-font (mono optical size, T971 ruling) */
        lineHeight: 1.55,
        color: 'var(--fg)',
        background: naked ? 'transparent' : 'var(--surface)',
        border: naked ? 'none' : '1px solid var(--line)',
        borderRadius: 'calc(8px * var(--radius-factor, 1))',
        outline: 'none',
        resize: naked ? 'none' : 'vertical',
        whiteSpace: 'pre-wrap',
        wordBreak: 'break-word',
        tabSize: 2,
        boxShadow: focused ? '0 0 0 1.5px rgb(var(--accent-rgb) / 0.5)' : 'none',
        transition: 'box-shadow 0.1s', /* edablo-lint-allow-shadow (transition property name, not a class) */
      }}
    />
  );
}
