// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/TreeToggle.jsx -- T2085: the expand/collapse chevron of a
// hierarchy row, drawn in the LEAD column (fixed width), so collapsing never
// moves a column. A leaf gets the same 16px of empty space, so the labels beside
// it stay aligned down the whole table.
//
// T2085 B (the maintainer 2026-10-29, "mało czytelne" -> "przesunięte względem siebie"):
// a row below the roots carries one thin coloured RAIL per level it sits under,
// side by side -- level 1 at the left edge, level 2 next to it, and so on -- so a
// branch reads as continuous coloured tracks and the depth is the number of
// tracks. The chevron starts after the rails. Roots carry none: they are told
// apart by weight and tint instead (TableBody). Colours come from the shared
// series palette (active tone, no literals), red skipped so a level never reads
// as an error.
import { ChevronRight } from 'lucide-react';
import { SERIES_COLORS } from '../../utils/categoricalColors';

const LEVEL_COLORS = SERIES_COLORS.filter((_, i) => i !== 0 && i !== 4);   // drop brand orange + red
const levelColor = (level) => (level > 0 ? LEVEL_COLORS[(level - 1) % LEVEL_COLORS.length] : null);
const RAIL = 5;   // px per level: a 3px rail + 2px gap

export default function TreeToggle({ node, onToggle }) {
  const level = node?.level ?? 0;
  const rails = [];
  for (let k = 1; k <= level; k++) {
    rails.push(<span key={k} aria-hidden="true" style={{ position: 'absolute', left: (k - 1) * RAIL, top: 0, bottom: 0, width: 3, background: levelColor(k) }} />);
  }
  const lead = <>{rails}<span aria-hidden="true" style={{ width: Math.max(0, level * RAIL - 4), flexShrink: 0 }} /></>;
  if (!node?.hasKids) return <>{lead}<span aria-hidden="true" style={{ width: 16, flexShrink: 0 }} /></>;
  const label = (node.open ? 'Collapse' : 'Expand') + ` (${node.count})`;
  return (
    <>
      {lead}
      <button type="button" data-tap title={label} aria-label={label} aria-expanded={!!node.open}
        onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); onToggle(node.id); }}
        className="inline-flex items-center justify-center shrink-0 hover:text-accent"
        style={{ width: 16, lineHeight: 0, color: 'var(--fg-muted)', cursor: 'pointer', background: 'none', border: 'none', padding: 0 }}>
        <ChevronRight size={14} style={{ transform: node.open ? 'rotate(90deg)' : 'none', transition: 'transform 0.15s' }} />
      </button>
    </>
  );
}
