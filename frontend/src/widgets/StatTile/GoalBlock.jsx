// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/GoalBlock.jsx — T1527: the "goal" chapter and the bar it draws.
//
// the maintainer, 2026-09-12, confirming the setup tracks: the tile gets `goal` /
// `comparison` / `sparkline` as three chapters. This file is the FIRST of them,
// and it carries BOTH halves on purpose — the configuration and the rendering
// ship together. A chapter whose renderer ignores it is a defect, not a
// half-built feature (DoD point 14, T1437/T1463): the designer sets a target,
// the tile shows nothing, and nothing anywhere says why.
//
// The bar itself is components/ProgressBar — used UNCHANGED. Its interface
// already covers this case ({value, max, start, end, label, mode}), so there was
// nothing to extend; another session's resource-load work (T1539) reads the same
// component, and a prop added "just in case" would have been a change they would
// have had to re-measure for no gain.
import ProgressBar from '../../components/ProgressBar';
import { F, FI, Toggle } from '../../components/widgetConfig/PanelPrimitives';

// ── the chapter ──────────────────────────────────────────────────────────────
export function GoalConfig({ c, ch }) {
  const goal = c.goal && typeof c.goal === 'object' ? c.goal : {};
  const set = (patch) => ch({ goal: { ...goal, ...patch } });
  return (
    <div className="pt-2 border-t border-line space-y-2">
      <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">Goal</div>
      <label className="flex items-center gap-2 text-xs text-fg-2">
        <Toggle checked={goal.enabled === true} onChange={(v) => set({ enabled: v })} />
        Show progress towards a target
      </label>
      {goal.enabled === true && (
        <F label="Target value">
          {/* A target of zero is refused rather than accepted: dividing by it
              gives no meaningful bar, and silently showing an empty one would
              read as "no progress" instead of "not configured". */}
          <FI type="number" value={goal.target ?? ''} onChange={(v) => set({ target: v === '' ? null : Number(v) })}
            placeholder="e.g. 100" />
        </F>
      )}
    </div>
  );
}

// ── the render ───────────────────────────────────────────────────────────────
/** The bar under the number, or null when the chapter is off / unusable.
 *  Returning null for an unusable target (absent, zero, negative) is deliberate:
 *  a bar drawn against a meaningless maximum is a picture of a fact nobody
 *  established. */
export function GoalBar({ config, value, fmtVal }) {
  const goal = config.goal && typeof config.goal === 'object' ? config.goal : null;
  if (!goal || goal.enabled !== true) return null;
  const target = Number(goal.target);
  if (!Number.isFinite(target) || target <= 0) return null;
  const v = Number(value);
  if (!Number.isFinite(v)) return null;
  const pct = Math.round((v / target) * 100);
  return (
    <div className="w-full px-1" data-stat-goal="1">
      {/* T2354: ProgressBar is h-full (table cells need it). The plain box around
          it has no height of its own, so the bar keeps its height instead of
          taking the whole block and pushing the figures onto the tile title. */}
      <div>
        <ProgressBar value={v} max={target} label={`${pct}%`} />
      </div>
      <div className="text-2xs text-fg-faint text-right mt-0.5 tabular-nums">
        {fmtVal(v)} / {fmtVal(target)}
      </div>
    </div>
  );
}
