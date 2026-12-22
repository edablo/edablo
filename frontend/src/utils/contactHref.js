// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/contactHref.js -- T2032
// One source for the href of an actionable contact value (Email / Phone number /
// URL). The grid cell (table/EditableCell.jsx) and the record form
// (FieldDisplay.jsx: FieldValue + FieldEditor) both build it here, so the two
// surfaces cannot drift apart again (before T2032 only the grid had a link).
//
// Detection is by field TYPE, never by content: a plain text field holding an
// address stays text.

// Baserow uidt -> link kind; null = not a contact field.
export function contactKindOfUidt(uidt) {
  if (uidt === 'Email') return 'email';
  if (uidt === 'PhoneNumber') return 'phone';
  if (uidt === 'URL') return 'url';
  return null;
}

// kind: 'email' | 'phone' | 'url'. Returns null for an empty value.
// URL: anything that is not already http(s) gets an https:// prefix -- so a
// stored "javascript:..." can never become an executable href.
export function contactHref(kind, raw) {
  const v = String(raw ?? '').trim();
  if (!v) return null;
  if (kind === 'email') return `mailto:${v}`;
  if (kind === 'phone') {
    const digits = v.replace(/[^\d+]/g, '');
    return digits ? `tel:${digits}` : null;
  }
  return /^https?:\/\//i.test(v) ? v : `https://${v}`;
}

export function contactLabel(kind) {
  return kind === 'email' ? 'Send email' : kind === 'phone' ? 'Call' : 'Open link';
}
