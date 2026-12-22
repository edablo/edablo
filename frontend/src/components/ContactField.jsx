// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ContactField.jsx -- T2032
// Actionable Email / Phone number / URL values in the record form.
// FieldDisplay.jsx (FieldValue / FieldEditor) renders these; the href itself
// comes from utils/contactHref.js, the same source the grid cell uses.
import { Mail, Phone, ExternalLink } from 'lucide-react';
import { contactHref, contactLabel } from '../utils/contactHref';

const KIND_ICON = { email: Mail, phone: Phone, url: ExternalLink };

// stopPropagation: a click on the link opens it and does not also turn the
// surrounding editable box (FieldWidget) into an editor or open a card.
const stop = e => e.stopPropagation();

// Read side: the value itself is the link.
export function ContactLink({ kind, value, label, textCls = 'text-xs' }) {
  const href = contactHref(kind, value);
  if (!href) return null;
  return (
    <a href={href} title={contactLabel(kind)} target={kind === 'url' ? '_blank' : undefined} rel="noopener noreferrer"
      onMouseDown={stop} onClick={stop}
      className={`${textCls} text-blue-500 hover:underline break-all`}>
      {label || value}
    </a>
  );
}

// Edit side: the input stays (typing = edit) and gets a trailing action icon
// while the value is non-empty. preventDefault on mousedown keeps focus in the
// input, so the surrounding editor does not commit-and-close on the click.
export function ContactInput({ kind, value, children }) {
  const href = contactHref(kind, value);
  const Ico = KIND_ICON[kind] ?? ExternalLink;
  return (
    <div className="flex items-center gap-1 w-full">
      <div className="flex-1 min-w-0">{children}</div>
      {href && (
        <a href={href} title={contactLabel(kind)} target={kind === 'url' ? '_blank' : undefined} rel="noopener noreferrer"
          onMouseDown={e => { e.preventDefault(); e.stopPropagation(); }} onClick={stop}
          className="flex-shrink-0 inline-flex items-center text-accent hover:text-accent-strong" style={{ lineHeight: 0 }}>
          <Ico size={14} />
        </a>
      )}
    </div>
  );
}
