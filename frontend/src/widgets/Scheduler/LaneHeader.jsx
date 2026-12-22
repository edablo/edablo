// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/LaneHeader.jsx -- T1539
 *
 * The left-hand cell of a resource row: its name, and -- when the designer has
 * given the board a capacity -- how booked it is in the window on screen.
 *
 * Carved out of SchedulerWidget rather than added to it. That function stands at
 * its size cap with zero headroom, so a feature had to arrive as a SEAM or not
 * at all; the widget is SHORTER after this change than before it, which is the
 * sign the seam was real and not bookkeeping.
 *
 * The bar is `components/ProgressBar` and the colours come from
 * `utils/progressColor` -- both already exist and the maintainer's decision named reuse
 * explicitly. ProgressBar clamps only the WIDTH, never the number, so 118 %
 * still reads 118 % while the bar sits full. That is the honest pair: the figure
 * tells the truth, the bar cannot exceed its own track.
 *
 * Overload is a CONSTANT colour (start === end), not a point on the green->red
 * ramp. A ramp says "getting worse"; the planner needs "over the line", and a
 * threshold that only shifts a hue by a few degrees is a threshold nobody sees.
 */
import ProgressBar from '../../components/ProgressBar';

const OK_START = '#22c55e';    // green all the way: under capacity is not a gradient of worry
const OK_END = '#eab308';      // ...until it approaches the line, where amber is earned
// The literal is forced by the colour maths, not chosen: progressFillColor does
// `isHexColor(start) ? start : PROGRESS_DEFAULT.start`, so `var(--danger)` here
// would fall back to the DEFAULT colour silently -- the bar would turn the wrong
// colour with no error at all, which is a worse failure than the one the gate
// guards against. Keep it in step with --danger by hand if the palette moves.
const OVER = '#ef4444';   // edablo-lint-allow-literal: interpolation endpoint, not a surface (see above)

export default function LaneHeader({ row, load = null, overloadPct = 100 }) {
  const base = 'px-2 border-b border-line text-xs '
    + (row.unassigned ? 'text-fg-faint italic' : 'text-fg');
  // No capacity configured -> no bar at all. An unconfigured board keeps exactly
  // the row it had before this ticket, down to the class list.
  if (!load || load.pct == null) {
    return <div className={base + ' flex items-center truncate'} style={{ height: row.height }} title={row.label}>{row.label}</div>;
  }
  const over = load.pct >= overloadPct;
  const hours = Math.round(load.hours * 10) / 10;
  // T1539: blocks whose hours field is empty are EXCLUDED from the sum (the maintainer's
  // decision of 2026-09-11) -- so the bar has to say how many, or it is short by
  // an amount nobody can see and the viewer reads a quiet week instead of an
  // unfilled field. A marked percentage is cheap; a silently wrong one is not.
  const skipped = load.uncounted || 0;
  const title = row.label + ' -- ' + hours + ' h of ' + load.capacity + ' h in this window'
    + (over ? ' (over capacity)' : '')
    + (skipped ? ' -- ' + skipped + ' block' + (skipped === 1 ? '' : 's') + ' not counted (no hours set)' : '');
  return (
    <div className={base + ' flex flex-col justify-center gap-1 min-w-0'} style={{ height: row.height }} title={title}>
      <span className="truncate leading-tight">{row.label}</span>
      <div className="flex items-center gap-1.5 min-w-0">
        <ProgressBar value={load.pct} max={100} mode="bar"
                     start={over ? OVER : OK_START} end={over ? OVER : OK_END} />
        <span className={'tabular-nums shrink-0 text-2xs ' + (over ? 'text-danger font-semibold' : 'text-fg-faint')}>
          {Math.round(load.pct)}%{skipped ? '*' : ''}
        </span>
      </div>
    </div>
  );
}
