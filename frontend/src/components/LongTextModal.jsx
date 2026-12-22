// SPDX-License-Identifier: AGPL-3.0-or-later
// components/LongTextModal.jsx
// T95: full-window read-only view of a long-text field value. Opened from the
// Expand affordance on a Fixed-height long-text box in the record-detail layout
// (FieldWidget) once the text overflows its box. The body scrolls; Escape or a
// backdrop click closes. Read-only in this slice -- editing still happens inline
// in the box. Reuses FieldValue so rich-text renders exactly like in the box.

import portal from '../utils/portal';
import { X } from 'lucide-react';
import { FieldValue } from './FieldDisplay';
import useEscapeKey from '../hooks/useEscapeKey';

export default function LongTextModal({ title, field, value, onClose }) {
  useEscapeKey(onClose);
  return portal(
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center bg-backdrop p-4"
      onMouseDown={onClose}
    >
      <div
        className="w-full max-w-2xl max-h-[80vh] flex flex-col bg-surface rounded-xl shadow-modal border border-line overflow-hidden"
        onMouseDown={e => e.stopPropagation()}
      >
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line shrink-0">
          <span className="text-sm font-semibold text-fg flex-1 min-w-0 truncate">{title || 'Text'}</span>
          <button
            onClick={onClose}
            title="Close"
            className="shrink-0 p-1 rounded-lg text-fg-faint hover:text-fg hover:bg-canvas transition-colors"
          >
            <X size={16} />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto px-4 py-3 text-sm text-fg whitespace-pre-wrap break-words leading-relaxed">
          <FieldValue field={field} value={value} textCls="text-sm" />
        </div>
      </div>
    </div>,
    document.body
  );
}
