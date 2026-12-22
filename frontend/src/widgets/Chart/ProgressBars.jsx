// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/ProgressBars.jsx -- the "Progress bar" chart type (T2169).
//
// A sibling of components/ProgressBar.jsx, not a new style: the same neutral track
// (bg-surface-2) and the same pill ends (rounded-full) the progress bars in table
// cells and record fields already use -- the maintainer's list of projects shows one of
// those right next to where this one will stand. What differs is that this one is
// SEGMENTED (one block per status) and that its THICKNESS is not a setting: it is
// whatever height the widget has on the grid (the maintainer, 2026-11-10), so the bar is a
// flex child that takes the room the title, label and legend leave.
//
// No recharts here -- the bar is plain blocks, and it is NOT wrapped in recharts'
// ResponsiveContainer (Chart/index.jsx skips it for this type): recharts 3 sizes
// its child through a context and gives it a 0x0 div, so every segment measured
// 6x6 px -- its own minimum -- on the first beta render. It is drawn through chartInner's
// type dispatch all the same, because that is where every chart type is real for
// check_chart_type_parity.py, and because the data, filters, drill and print state
// are the chart's own (one engine, not a copy).
//
// Arithmetic lives in ./progressModel.js; this file only lays it out.
import { buildProgress, progressLabel, progressBarPx, progressLegendLayout } from './progressModel';
import { SERIES_COLORS, categoricalTone } from '../../utils/categoricalColors';
import { SquareArrowOutUpRight } from 'lucide-react';
import { useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../../context/AuthContext';
import { canSeeByPerms } from '../../utils/roles';
import { performPageJump } from '../../utils/pageJump';   // T2169: the stat tile's go-to-page, shared

// A status with 1 record out of 50 still has to be seen and clicked.
const MIN_SEG_PX = 6;
// Below this a list row stops shrinking and the list scrolls instead.
const MIN_ROW_PX = 30;
// T2169 S5: the bar's thickness is progress.thickness (progressModel.PROGRESS_THICKNESS),
// a fixed height -- no longer whatever room the widget leaves. The label row keeps one
// height with and without the go-to-page icon, so two bars side by side match.

function Track({ bar, onSegment, clickable, highlightKey }) {
  return (
    <div className="flex w-full h-full min-h-[6px] gap-0.5 rounded-full bg-surface-2 overflow-hidden">
      {bar.segments.map((s, i) => (
        <div key={(s.key != null ? s.key : s.name) + ':' + i} title={s.name + ': ' + s.value}
          className={'h-full' + (clickable ? ' cursor-pointer hover:opacity-80' : '')}
          style={{ flex: s.value + ' 1 0', minWidth: MIN_SEG_PX, background: s.color,
            opacity: highlightKey != null && s.key !== highlightKey ? 0.35 : undefined }}
          onClick={clickable ? () => onSegment(bar, s) : undefined} />
      ))}
    </div>
  );
}

// T2211: row = one line that wraps only when the card is too narrow, column = one under
// another, grid = the old two columns (progress.legendLayout, default row).
const LEGEND_BOX = {
  row: 'flex flex-wrap items-center gap-x-4 gap-y-0.5',
  column: 'flex flex-col gap-y-0.5',
  grid: 'grid grid-cols-2 gap-x-3 gap-y-0.5',
};

function Legend({ items, onItem, clickable, fmt, layout }) {
  return (
    <div className={LEGEND_BOX[layout] + ' text-2xs text-fg-muted shrink-0'} data-legend-layout={layout}>
      {items.map((it) => (
        <button type="button" key={it.key != null ? it.key : it.name} disabled={!clickable}
          onClick={clickable ? () => onItem(it) : undefined}
          className={'flex items-center gap-1.5 min-w-0 text-left' + (clickable ? ' hover:text-fg-2' : ' cursor-default')}>
          <span className="w-2 h-2 rounded-full shrink-0" style={{ background: it.color }} />
          <span className="truncate">{it.name}</span>
          <span className="tabular-nums text-fg-2 shrink-0">{fmt(it.value)}</span>
        </button>
      ))}
    </div>
  );
}

/**
 * ctx (from renderChartInner): data, progress {roles,label,sort}, legend
 * ('top'|'bottom'|'hidden'; left/right read as bottom), colors, numAxis
 * (leftLabel = the field's own number format, T1183), clickToRecords,
 * handleDrill, highlightKey.
 */
export default function ProgressBars({ ctx }) {
  const { data, progress = null, legend = 'bottom', colors, numAxis, handleDrill, highlightKey, config = {} } = ctx;
  // T2169 (the maintainer 2026-11-11, "jak w stat tile"): two click actions, each gated by
  // role -- the record list (the chart's own clickToRecords) and go-to-page (the
  // stat tile's statJump + statJumpPerms, the same target picker). The list keeps
  // the segment click; go-to-page takes the arrow icon, or the whole bar when the
  // list is off. The gate is presentation-only, as on the tile: the target page
  // and the list keep their own server-side boundaries.
  const { user } = useAuth() ?? {};
  const navigate = useNavigate();
  const { t } = useTranslation('common');
  const clickToRecords = ctx.clickToRecords;
  const jump = config.statJump;
  const jumpVisible = !!(jump?.enabled && (jump.pageId || jump.cardSectionId)) && canSeeByPerms(config.statJumpPerms, user);
  const rootRef = useRef(null);   // T2196 #3: which card the click came from
  const goJump = () => performPageJump(jump, navigate, rootRef.current);
  const p = progress || {};
  const barPx = progressBarPx(p.thickness);
  const model = buildProgress(data, { roles: p.roles, sort: p.sort, colors, palette: SERIES_COLORS, tone: categoricalTone, doneValue: p.doneValue, doneColor: p.doneColor, otherColor: p.otherColor });
  const labelMode = p.label || 'count';
  const legendPos = legend === 'hidden' ? 'hidden' : (legend === 'top' ? 'top' : 'bottom');
  const f = (numAxis && typeof numAxis.leftLabel === 'function') ? numAxis.leftLabel : String;

  // Single bar: a segment IS a category, so the drill is the category drill.
  // List: a segment is a series inside a category -- the chart's own segment drill
  // (T1172: whole bar + a chip for the clicked status).
  const onSegment = (bar, s) => {
    if (!clickToRecords) { if (jumpVisible) goJump(); return; }
    if (!model.grouped) { handleDrill({ _key: s.key, x: s.name }, null); return; }
    handleDrill({ _key: bar.key, x: bar.label }, { name: s.name, key: s.key }, s.color);
  };
  const onLegend = (it) => handleDrill({ _key: it.key, x: it.name }, null);
  const segClickable = clickToRecords || jumpVisible;
  const jumpBtn = jumpVisible ? (
    <button type="button" data-tap onClick={goJump} title={t('statTile.goToPage')} aria-label={t('statTile.goToPage')}
      className="inline-flex items-center justify-center w-6 h-6 shrink-0 text-fg-muted hover:text-accent transition-colors">
      <SquareArrowOutUpRight size={16} className="block shrink-0" />
    </button>
  ) : null;
  const legendEl = legendPos !== 'hidden' && model.legend.length > 0
    ? <Legend items={model.legend} fmt={f} layout={progressLegendLayout(p.legendLayout)} clickable={clickToRecords && !model.grouped} onItem={onLegend} /> : null;

  if (!model.grouped) {
    const bar = model.bars[0];
    const lbl = progressLabel(bar.done, bar.total, labelMode, f);
    return (
      <div ref={rootRef} className="h-full w-full flex flex-col gap-1.5 min-h-0" data-progress="single">
        {legendPos === 'top' && legendEl}
        {(lbl || jumpBtn) && (
          <div className="flex items-center justify-end gap-1 shrink-0 min-h-6">
            {lbl && <span className="text-sm font-medium text-fg tabular-nums" data-progress-label>{lbl}</span>}
            {jumpBtn}
          </div>
        )}
        <div className="flex-1 min-h-[6px] flex flex-col justify-center">
          <div className="w-full shrink-0" style={{ height: barPx }}>
            <Track bar={bar} onSegment={onSegment} clickable={segClickable} highlightKey={highlightKey} />
          </div>
        </div>
        {legendPos === 'bottom' && legendEl}
      </div>
    );
  }

  return (
    <div ref={rootRef} className="h-full w-full flex flex-col gap-1.5 min-h-0" data-progress="list">
      {jumpBtn && <div className="flex justify-end shrink-0 -mb-1">{jumpBtn}</div>}
      {legendPos === 'top' && legendEl}
      <div className="flex-1 min-h-0 overflow-y-auto flex flex-col gap-1">
        {model.bars.map((bar, i) => {
          const lbl = progressLabel(bar.done, bar.total, labelMode, f);
          return (
            <div key={(bar.key != null ? bar.key : bar.label) + ':' + i} className="flex flex-col gap-0.5" style={{ flex: '1 0 ' + MIN_ROW_PX + 'px' }}>
              <div className="flex items-baseline gap-2 text-xs shrink-0">
                <span className="truncate text-fg-2">{bar.label}</span>
                {lbl && <span className="ml-auto tabular-nums font-medium text-fg shrink-0" data-progress-label>{lbl}</span>}
              </div>
              <div className="shrink-0" style={{ height: barPx }}>
                <Track bar={bar} onSegment={onSegment} clickable={segClickable} highlightKey={null} />
              </div>
            </div>
          );
        })}
      </div>
      {legendPos === 'bottom' && legendEl}
    </div>
  );
}
