// SPDX-License-Identifier: AGPL-3.0-or-later
// components/HoverCopyButton.jsx
// T1962: the hover "Copy to clipboard" affordance, shared by the record
// FieldWidget and the Text widget (one look, one place). The PARENT must carry
// `relative group/copy`; the button floats top-right, stays invisible until the
// parent is hovered, and shows a Check for 1.5 s after a successful copy.
// `onCopy` performs the write and returns a Promise (or a plain value); a
// rejected copy leaves the icon as it was.
import { useEffect, useRef, useState } from 'react';
import { Copy, Check } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function HoverCopyButton({ onCopy }) {
  const { t } = useTranslation('common');
  const [copied, setCopied] = useState(false);
  const timerRef = useRef(null);
  useEffect(() => () => clearTimeout(timerRef.current), []);

  const handleCopy = () => {
    Promise.resolve()
      .then(() => onCopy())
      .then(() => {
        setCopied(true);
        clearTimeout(timerRef.current);
        timerRef.current = setTimeout(() => setCopied(false), 1500);
      })
      .catch(() => {});
  };

  return (
    <button
      type="button"
      onPointerDown={e => e.stopPropagation()}
      onMouseDown={e => e.stopPropagation()}
      onClick={e => { e.stopPropagation(); handleCopy(); }}
      title={t('recordField.copyToClipboard')}
      className={'absolute top-1 right-1 z-10 transition-opacity p-0.5 rounded-lg text-fg-faint hover:text-accent bg-surface '
        + (copied ? 'opacity-100 text-accent'
          : 'opacity-0 pointer-events-none group-hover/copy:opacity-100 group-hover/copy:pointer-events-auto '
            + '[@media(hover:none)]:opacity-100 [@media(hover:none)]:pointer-events-auto')}
    >
      {copied ? <Check size={12} /> : <Copy size={12} />}
    </button>
  );
}
