// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/useReportChartHeight.js -- T2169 S2: a chart on a RECORD CARD
// says how tall it wants to be.
//
// LinkedViewWidget sizes its grid cell from what the embedded view reports through
// onHeightChange(rows, px), and seeds 56 px until it hears anything (the Pivot's
// S19 note says the same). The chart never reported, because on a page the canvas
// owns its height -- so as a linked view it sat in a 56 px slot: the progress bar
// a few pixels thick, a bar chart collapsed to its axis labels (first beta render).
//
// The number is the chart's NATURAL height, not a measurement: a progress bar knows
// its rows (label + bar + legend), an axis chart takes a readable default. The host
// clamps it to a Fixed cap on its own (min(contentRows, capRows)), the contract
// Table and Pivot already honour. On a page nothing passes onHeightChange, so this
// does nothing there.
import { useEffect, useRef } from 'react';
import { ROW_HEIGHT, MARGIN } from '../../constants';
import { progressBarPx, progressLegendLayout } from './progressModel';
import { useReportEmpty } from '../recordWidgets/useWidgetGate';   // T2169 S4: "hide when empty" on a record card

const AXIS_CHART_PX = 260;
const HEADER_PX = 28;
const LEGEND_ROW_PX = 16;     // two columns, text-2xs
const LABEL_ROW_PX = 24;      // the "A of B" line (min-h-6, same with and without the jump icon)
const LIST_ROW_GAP_PX = 26;   // name + label line and the gap of a list row, without its bar

// T2211: how many text lines the legend takes -- a row holds about three items before it
// wraps on a card, a column one each, the old grid two per line.
function legendLines(items, layout) {
  if (layout === 'column') return items;
  if (layout === 'grid') return Math.ceil(items / 2);
  return Math.ceil(items / 3);
}

export function naturalChartPx(chartType, data, legend, hasHeader, thickness, legendLayout) {
  const head = hasHeader ? HEADER_PX : 0;
  if (chartType !== 'progress') return head + AXIS_CHART_PX;
  const grouped = !!(data && data.meta && data.meta.grouped);
  const n = grouped ? ((data && data.categories) || []).length : 1;
  const items = grouped ? ((data && data.series) || []).length : ((data && data.categories) || []).length;
  const legendPx = legend === 'hidden' ? 0 : legendLines(items, progressLegendLayout(legendLayout)) * LEGEND_ROW_PX + 6;
  const bar = progressBarPx(thickness);   // T2169 S5
  return head + 16 + legendPx + (grouped ? Math.max(1, n) * (LIST_ROW_GAP_PX + bar) : LABEL_ROW_PX + bar);
}

export default function useReportChartHeight(onHeightChange, chartType, data, legend, hasHeader, emptyWid = null, thickness = null, legendLayout = null) {
  // T2169 S4: once the data is in, tell the record layout whether there is anything
  // to draw (null = not known yet, or a failed load -- never a reason to hide).
  useReportEmpty(emptyWid, data ? !((data.categories || []).length) : null);
  const ref = useRef(onHeightChange);
  useEffect(() => { ref.current = onHeightChange; }, [onHeightChange]);
  useEffect(() => {
    const cb = ref.current;
    if (!cb) return;
    const px = naturalChartPx(chartType, data, legend, hasHeader, thickness, legendLayout);
    cb(Math.max(4, Math.ceil((px + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))), px);
  }, [chartType, data, legend, hasHeader, thickness, legendLayout]);
}
