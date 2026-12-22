// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/DependencyArrows.jsx -- T1319: the SVG overlay of arrows,
// predecessor end -> successor start. Above the bars (z-6), below the Today
// line (z-10); the hovered chain is drawn in the accent. `arrows` come from the
// widget's memo ({key, d, hot}); the marker ids carry the widget id so two
// timelines on one page do not share <defs>.
export default function DependencyArrows({ arrows, markerKey }) {
  if (!arrows.length) return null;
  const id = 'tl-arr-' + markerKey;
  return (
    <svg className="absolute inset-0 w-full h-full pointer-events-none z-[6]" aria-hidden="true">
      <defs>
        <marker id={id} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="var(--fg-faint)" /></marker>
        <marker id={id + '-hot'} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="var(--accent)" /></marker>
      </defs>
      {arrows.map((a) => (
        <path key={a.key} d={a.d} fill="none" stroke={a.hot ? 'var(--accent)' : 'var(--fg-faint)'} strokeWidth={a.hot ? 2 : 1.25} strokeOpacity={a.hot ? 1 : 0.55}
          markerEnd={'url(#' + id + (a.hot ? '-hot' : '') + ')'} />
      ))}
    </svg>
  );
}
