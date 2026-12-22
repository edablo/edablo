// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/SvgIcon.jsx
// Renders a Lucide icon by ID string.
// Supports:
//   - PascalCase Lucide IDs: 'Home', 'Settings', 'CheckSquare'
//   - Old compat IDs: 'home', 'wrench', 'check_sq'
//   - Raw SVG strings: '<svg>...</svg>' (backward compat)
// AUD-06: the icon map is loaded async via iconStore; until the one-time
// load at app start completes, a correctly sized placeholder is rendered
// (no layout shift), then the component re-renders with the real icon.

import { useSyncExternalStore } from 'react';
import DOMPurify from 'dompurify';
import { getIconComponent } from './icons';
import { getIconLib, subscribeIconLib, loadIconLib } from './iconStore';

// T2514: a drawing only. Out: what loads something (image, feImage, use), what changes it
// afterwards (animate*, set), page-wide CSS (style), links, and the filters (no stored icon has one).
const SVG_ONLY = {
  USE_PROFILES: { svg: true },
  FORBID_TAGS: ['image', 'feImage', 'use', 'animate', 'animateColor', 'animateMotion', 'animateTransform', 'set', 'style', 'a'],
};

export default function SvgIcon({ id, size = 16, strokeWidth = 1.8, className, style, ...props }) {
  const lib = useSyncExternalStore(subscribeIconLib, getIconLib);
  if (!id) return null;
  if (id.startsWith('<')) {
    // Audit 2026-07-17 S-11: the raw-SVG compat branch renders designer-provided
    // markup -- sanitize (svg profile) so a pasted icon can never smuggle scripts.
    const safe = DOMPurify.sanitize(id, SVG_ONLY);
    return <span className={className} style={style} dangerouslySetInnerHTML={{ __html: safe }} />;
  }
  if (!lib) {
    loadIconLib();
    return (
      <span
        className={className}
        style={{ display: 'inline-block', width: size, height: size, flexShrink: 0, ...style }}
        aria-hidden="true"
        {...props}
      />
    );
  }
  const Icon = getIconComponent(id);
  if (!Icon) return null;
  return (
    <span className={className} style={style} {...props}>
      <Icon size={size} strokeWidth={strokeWidth} />
    </span>
  );
}
