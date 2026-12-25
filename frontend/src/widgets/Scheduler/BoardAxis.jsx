// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scheduler/BoardAxis.jsx
// The head of the board: the name of the resource column and the ticks of the scale.
// T2593: carved out of index.jsx (which sits at its size cap) to make room for DayList.
export default function BoardAxis({ title, ticks, width }) {
  return (
    <div className="sticky top-0 z-20 flex bg-surface border-b border-line">
      {/* T1458: sticky sideways as well as down. The grid is 640px wide inside a
          390px phone, so scrolling to the afternoon left every block without the
          name of the row it belongs to -- the one thing that makes a scheduler
          readable. Matrix solved the same problem with sticky left-0 z-20 on its
          first column; this is that, on both header and body cells. z-20 on the
          corner so it stays above the sticky body column it crosses. */}
      <div className="sticky left-0 z-10 shrink-0 border-r border-line bg-surface px-2 py-1 text-2xs font-medium text-fg-muted uppercase tracking-wide" style={{ width }}>{title}</div>
      <div className="relative flex-1 h-6">
        {ticks.map(t => <span key={t.at} className="absolute top-1 text-2xs text-fg-faint tabular-nums" style={{ left: t.pct + '%' }}>{t.label}</span>)}
      </div>
    </div>
  );
}
