// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/CompareBlock.jsx — T1527: the "comparison" chapter and the
// delta it draws. Config and render in ONE file, like GoalBlock and for the same
// reason (DoD 14): a chapter whose renderer ignores it is a defect that looks
// like a half-built feature.
//
// the maintainer, 2026-09-12, on the shape of this chapter: "previous period" is a FIELD
// INSIDE `comparison`, and which direction counts as GOOD sits right next to it.
// Rejected: a separate "trend" chapter, and inferring the good direction from the
// aggregation. The rejection is the part worth keeping -- a fall in costs is good
// and a fall in revenue is not, so no amount of looking at the field can decide
// it, and a guess would be wrong SILENTLY, in colour.
//
// THE HEADLINE NUMBER DOES NOT FOLLOW THIS WINDOW, AND THAT IS A DECISION, NOT AN
// OVERSIGHT. The maintainer, in chat, 2026-09-12, asked: "Kafelek pokazuje teraz duza
// liczbe policzona z JEGO filtrow (np. 5135 = cala historia), a porownanie pod
// spodem liczy wrzesien vs sierpien (40 vs 100) ... czy duza liczba ma isc za
// oknem porownania?" He chose "Zostaw jak jest".
// REJECTED, both of them, and the rejection is the part the next reader needs:
// making the headline show the current window (the tile would read 40, not 5135),
// and adding a second switch to choose. So a tile whose big number is all-time
// above a delta comparing two months is CORRECT here. Do not "fix" that by
// rewiring the headline -- that is precisely the option that lost, and it lost
// because one toggle in this chapter would silently change what the tile above it
// says. What carries the weight instead is that CompareDelta names BOTH windows.
import { ArrowUp, ArrowDown, Minus } from 'lucide-react';
import { F, FS, Toggle } from '../../components/widgetConfig/PanelPrimitives';
import { PERIODS, compare, periodRange, previousRange, rangeLabel } from './comparePeriod';

export const DATE_UIDTS = new Set(['Date', 'DateTime', 'FormulaDate']);
const PERIOD_OPTS = PERIODS.map(p => ({ value: p, label: { month: 'Month', quarter: 'Quarter', year: 'Year' }[p] }));

// ── the chapter ──────────────────────────────────────────────────────────────
export function CompareConfig({ c, ch }) {
  const cmp = c.comparison && typeof c.comparison === 'object' ? c.comparison : {};
  const set = (patch) => ch({ comparison: { ...cmp, ...patch } });

  return (
    <div className="pt-2 border-t border-line space-y-2">
      <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">Comparison</div>
      <label className="flex items-center gap-2 text-xs text-fg-2">
        <Toggle checked={cmp.enabled === true} onChange={(v) => set({ enabled: v })} />
        Compare with the previous period
      </label>
      {cmp.enabled === true && (
        <>
          <F label="Period">
            <FS value={cmp.period || 'month'} onChange={(v) => set({ period: v })} options={PERIOD_OPTS} />
          </F>
          <F label="Good direction" hint="Which way is good news — a fall in costs is not the same as a fall in revenue.">
            <FS value={cmp.goodDirection || 'up'} onChange={(v) => set({ goodDirection: v })}
              options={[{ value: 'up', label: 'Up is good' }, { value: 'down', label: 'Down is good' }]} />
          </F>
        </>
      )}
    </div>
  );
}

// ── the render ───────────────────────────────────────────────────────────────
const TONE = { good: 'text-success', bad: 'text-danger', flat: 'text-fg-faint' };
const ARROW = { up: ArrowUp, down: ArrowDown, flat: Minus };

/** The delta line under the number, or null when there is nothing honest to say.
 *  Null covers three different situations on purpose -- chapter off, not yet
 *  fetched, and "the two windows cannot be compared" (a missing value, which is
 *  NOT zero). Showing a dash for the last one would put a reading where there is
 *  no measurement. */
export function CompareDelta({ config, pair, fmtVal }) {
  const cmp = config.comparison && typeof config.comparison === 'object' ? config.comparison : null;
  if (!cmp || cmp.enabled !== true || !pair?.ready) return null;
  const d = compare(pair.current, pair.previous, cmp.goodDirection || 'up');
  if (!d) return null;

  const period = cmp.period || 'month';
  const now = new Date();
  const Arrow = ARROW[d.dir] ?? Minus;
  // Both window names are shown, never just the previous one: the headline
  // number above may be filtered differently from either, and naming only one
  // side would invite reading the delta as a change IN THAT NUMBER.
  const label = `${rangeLabel(period, periodRange(period, now))} vs ${rangeLabel(period, previousRange(period, now))}`;

  return (
    <div className="w-full px-1 flex items-baseline gap-1.5 text-2xs" data-stat-compare="1">
      <span className={`flex items-center gap-0.5 font-medium tabular-nums ${TONE[d.tone] ?? TONE.flat}`}>
        <Arrow size={12} />
        {d.pct === null
          // No percentage against a zero baseline -- the absolute difference is
          // the only thing that happened, so it is the only thing shown.
          ? fmtVal(Math.abs(d.abs))
          : `${Math.abs(Math.round(d.pct))}%`}
      </span>
      <span className="text-fg-faint truncate">{label}</span>
    </div>
  );
}
