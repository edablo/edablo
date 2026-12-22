// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/SparkBlock.jsx — T1527: the "sparkline" chapter and the line
// it draws. Both halves in one file, like GoalBlock and CompareBlock (DoD 14).
//
// the maintainer chose (chat, 2026-09-12) a LINE, 12 periods, bucketed by whatever the
// comparison chapter compares. Rejected: a filled area (at the ~28px a tile can
// spare, the fill becomes a block) and bars (good for single periods, poor for a
// trend). See sparkline.js for the range and field answers alongside these.
//
// Drawn as an inline SVG polyline rather than through recharts. Not a style
// preference: recharts is already a lazy chunk the tile does not otherwise load
// (widgets/Chart/LazyChart.jsx), and pulling it in would make every stat tile on
// a dashboard pay for a 28px decoration. There is no axis, no legend, no tooltip
// and no interaction here -- nothing recharts exists to provide.
import { useMemo } from 'react';
import { F, Toggle } from '../../components/widgetConfig/PanelPrimitives';
import { sparkAggFor } from './sparkline';
import { resolveTimeField } from './timeField';

// ── the chapter ──────────────────────────────────────────────────────────────
export function SparkConfig({ c, ch }) {
  const sp = c.sparkline && typeof c.sparkline === 'object' ? c.sparkline : {};
  const set = (patch) => ch({ sparkline: { ...sp, ...patch } });
  const agg = sparkAggFor(c.aggregation);
  const tf  = resolveTimeField(c);
  // Present and explained, never absent (T1123). Both refusals below are states
  // the designer can FIX -- one by choosing a date field, one by choosing a
  // different summary -- so hiding the chapter would hide the instructions.
  const why = !agg
    ? 'This summary type cannot be drawn over time. Sum, average, median, min, max, unique and record count can.'
    : !tf.id
      ? 'Pick the date field above first — the line needs to know what to spread across time.'
      : null;
  return (
    <div className="pt-2 border-t border-line space-y-2">
      <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">Sparkline</div>
      <label className="flex items-center gap-2 text-xs text-fg-2">
        <Toggle checked={sp.enabled === true} onChange={(v) => set({ enabled: v })} disabled={!!why} />
        Show the last 12 periods
      </label>
      {why && <F label="" hint={why}>{null}</F>}
      {/* Stated rather than measured. The panel cannot see the tile's height
          from here, and the maintainer rejected measuring at runtime -- so the chapter
          names the requirement instead of waiting for the designer to work out
          why switching it on appeared to do nothing. */}
      {!why && sp.enabled === true && (
        <F label="" hint="Needs a tile about 8 units tall to show the line, the change and the caption together. A shorter tile keeps the number and trims from the bottom.">{null}</F>
      )}
    </div>
  );
}

// ── the render ───────────────────────────────────────────────────────────────
const VB_W = 100, VB_H = 28;

/** Build the polyline points, or null when there is not enough to draw a line.
 *  Exported for the harness: the null cases are the interesting ones and they
 *  are invisible from the outside, because "no line" looks the same whichever
 *  reason produced it. */
export function sparkPoints(series, w = VB_W, h = VB_H) {
  if (!Array.isArray(series)) return null;
  const known = series.filter(v => v !== null && Number.isFinite(v));
  // One point is not a trend. Drawing it would put a dot on a tile and imply a
  // history that does not exist yet.
  if (known.length < 2) return null;
  const min = Math.min(...known), max = Math.max(...known);
  const span = max - min;
  const n = series.length;
  const pts = [];
  for (let i = 0; i < n; i++) {
    const v = series[i];
    // A gap is SKIPPED, not interpolated. Joining across an empty period would
    // draw a slope through months nobody measured (see alignSeries).
    if (v === null || !Number.isFinite(v)) { pts.push(null); continue; }
    const x = n === 1 ? w / 2 : (i / (n - 1)) * w;
    // A flat series sits in the MIDDLE, not on the floor: span 0 would divide by
    // zero, and pinning it to the bottom would read as "zero everywhere".
    const y = span === 0 ? h / 2 : h - ((v - min) / span) * h;
    pts.push([x, y]);
  }
  return pts;
}

/** The line under the number, or null when the chapter is off / has nothing to
 *  say. Same contract as GoalBar and CompareDelta. */
export function Sparkline({ config, series }) {
  const sp = config.sparkline && typeof config.sparkline === 'object' ? config.sparkline : null;
  const pts = useMemo(() => sparkPoints(series), [series]);
  if (!sp || sp.enabled !== true || !pts) return null;
  // Contiguous runs, so a gap breaks the line instead of bridging it.
  const runs = [];
  let run = [];
  for (const p of pts) {
    if (p) { run.push(p); } else if (run.length) { runs.push(run); run = []; }
  }
  if (run.length) runs.push(run);
  return (
    // `min-h-0 shrink` so the LINE is what gives way when the tile is too short
    // for everything in it. The number keeps its space (shrink-0 in index.jsx);
    // a decoration squashed to 10px still reads as a trend, a headline figure
    // with its top clipped reads as broken. preserveAspectRatio="none" means
    // this squashes rather than crops.
    // min-h keeps it LEGIBLE or absent, never a ghost: a zero-height svg still
    // reports polyline coordinates to anything reading the DOM, so the failure
    // would be invisible to the eye AND to the probe.
    <div className="w-full px-1 h-7 min-h-[14px] shrink" data-stat-spark="1">
      <svg viewBox={`0 0 ${VB_W} ${VB_H}`} className="w-full h-full" preserveAspectRatio="none" aria-hidden="true">
        {runs.map((r, i) => (
          r.length === 1
            // A single surviving point between two gaps still deserves to exist;
            // a polyline of one point draws nothing at all.
            ? <circle key={i} cx={r[0][0]} cy={r[0][1]} r="1.2" fill="var(--accent)" />
            : <polyline key={i} points={r.map(([x, y]) => `${x},${y}`).join(' ')}
                fill="none" stroke="var(--accent)" strokeWidth="1.5"
                vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" />
        ))}
      </svg>
    </div>
  );
}
