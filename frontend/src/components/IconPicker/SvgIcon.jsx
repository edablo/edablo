// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/SvgIcon.jsx
// Renders a Lucide icon by ID string.
// Supports:
//   - PascalCase Lucide IDs: 'Home', 'Settings', 'CheckSquare'
//   - Old compat IDs: 'home', 'wrench', 'check_sq'
//   - Raw SVG strings: '<svg>...</svg>' (backward compat)
// An icon outside iconCore.js waits for the async library (AUD-06, T2647): until
// then a correctly sized placeholder is rendered (no layout shift).

import DOMPurify from 'dompurify';
import { useIcon } from './icons';

// T2514: a drawing only. Out: what loads something (image, feImage, use), what changes it
// afterwards (animate*, set), page-wide CSS (style), links, and the filters (no stored icon has one).
const SVG_ONLY = {
  USE_PROFILES: { svg: true },
  FORBID_TAGS: ['image', 'feImage', 'use', 'animate', 'animateColor', 'animateMotion', 'animateTransform', 'set', 'style', 'a'],
};

export default function SvgIcon({ id, size = 16, strokeWidth = 1.8, className, style, ...props }) {
  const { Icon, pending } = useIcon(id);
  if (!id) return null;
  if (id.startsWith('<')) {
    // Audit 2026-07-17 S-11: the raw-SVG compat branch renders designer-provided
    // markup -- sanitize (svg profile) so a pasted icon can never smuggle scripts.
    const safe = DOMPurify.sanitize(id, SVG_ONLY);
    return <span className={className} style={style} dangerouslySetInnerHTML={{ __html: safe }} />;
  }
  if (pending) {
    return (
      <span
        className={className}
        style={{ display: 'inline-block', width: size, height: size, flexShrink: 0, ...style }}
        aria-hidden="true"
        {...props}
      />
    );
  }
  if (!Icon) return null;
  return (
    <span className={className} style={style} {...props}>
      <Icon size={size} strokeWidth={strokeWidth} />
    </span>
  );
}
