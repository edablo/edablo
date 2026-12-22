// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetFrame.jsx
// Shared optional frame (None / Border / Card) + subtle background tint for page
// widgets (Stat, Text, Image). Single source of truth for the frame look so a
// bordered tile matches a bordered section (SectionedCanvas uses the same class
// strings + sidebarColorSection tint). Frame style + bgColor live on the flat
// widget config (config.frameStyle / config.bgColor), edited via FrameControl.
import { sidebarColorSection, sidebarColorSectionDark } from './sidebarColors';
import { useTheme } from '../context/ThemeContext';

// Tailwind class per frame style — SectionedCanvas reads the same map.
// T2304: Border = a 1px line, nothing else. Card = a lifted SURFACE with no line
// (bg-surface + shadow-raised). Before, Card was Border plus a 3px hairline shadow,
// and a tester could not tell the two apart. The transparent border keeps the box
// the same size in all three styles, so switching never shifts the content by 1px.
export const FRAME_BORDER_CLS = {
  none:   '',
  border: 'border border-line',
  card:   'border border-transparent bg-surface shadow-raised',
};

// Card draws a drop-shadow OUTSIDE its box and stays the SAME size as Border/None
// (no inset). The shadow is allowed to bleed into the grid gap because
// InterfaceCanvas + WidgetWrapper set overflow:visible for card-framed widgets.

// Resolve a subtle frame background tint. null = none.
// isDark: pass true when the app is in dark mode to get the dark-mode variant.
export function frameBg(bgColor, isDark = false) {
  if (!bgColor || bgColor === 'none') return null;
  return (isDark ? sidebarColorSectionDark(bgColor) : sidebarColorSection(bgColor)) ?? null;
}

// T2182: page widgets that own their surface and get ONLY the border/card from
// the canvas (InterfaceCanvas wraps them; the panel offers Frame without the
// background swatches). Stat/Text/Image frame themselves; data widgets use
// shared.frameStyle; section headers and master-detail have their own chrome.
export const FRAMED_BY_CANVAS = new Set([
  'chart', 'pivot', 'map', 'scanner', 'timer', 'calculator', 'wizard',
  'scheduler', 'tree', 'matrix', 'activity', 'alerts',
]);

export function isFramed(frameStyle, bgColor) {
  return (!!frameStyle && frameStyle !== 'none') || (!!bgColor && bgColor !== 'none');
}

// Wrapper for widgets that DON'T manage their own background (Text, Image).
// StatTile instead applies FRAME_BORDER_CLS / frameBg inline, because it already
// owns its surface / color-rule background. When unframed this renders zero extra
// DOM (returns children) so existing widgets are untouched. The box keeps its own
// rounded-lg overflow-hidden (clips content); only the OUTER shadow escapes the cell.
export default function WidgetFrame({ frameStyle = 'none', bgColor = 'none', className = '', children }) {
  const { theme } = useTheme();
  if (!isFramed(frameStyle, bgColor)) return children;
  const bg = frameBg(bgColor, theme === 'dark');
  return (
    <div
      className={`h-full w-full rounded-xl overflow-hidden ${FRAME_BORDER_CLS[frameStyle] ?? ''} ${className}`}
      style={bg ? { backgroundColor: bg } : undefined}
    >
      {children}
    </div>
  );
}
