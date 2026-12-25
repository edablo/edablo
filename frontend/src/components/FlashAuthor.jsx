// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FlashAuthor.jsx
// Tiny initials avatar shown next to a freshly-changed cell/field as the
// change-flash "who did it" cue. `lmb` = { id, name } (row/record _lmb from the
// backend data response). Renders nothing without a name. Fades out with the
// flash via the edabloBadge keyframe (index.css).
import { ACCENT } from '../constants';
export default function FlashAuthor({ lmb, size = 15 }) {
  const name = (lmb?.name || '').trim();
  if (!name) return null;
  const initials = name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
  return (
    <span
      data-flash-author   /* T2596: index.css keeps it visible while the pointer is on its [data-flash-key] host */
      title={'Changed by ' + name}
      style={{
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        width: size, height: size, borderRadius: '50%',
        background: ACCENT, color: 'var(--accent-fg)', flexShrink: 0,
        fontSize: Math.max(8, Math.round(size * 0.46)), /* edablo-lint-allow-font (dynamic scale) */ fontWeight: 700,
        lineHeight: 1, userSelect: 'none', animation: 'edabloBadge 1.45s ease-out',
      }}
    >
      {initials}
    </span>
  );
}
