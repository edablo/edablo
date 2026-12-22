// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/chartInner.jsx
// The chart TYPE dispatch: one render context -> the recharts element for that type.
//
// WHY THIS IS ITS OWN MODULE (T1527). It came out of ChartWidget, which sat at 636
// lines against a 636 cap -- closed to growth, so a new chart type could not be
// added there at all. The seam is real rather than convenient: this dispatch reads
// a fixed set of values and returns an element, touching no state and no effect, so
// it is the one part of the widget that was already a pure function of its inputs.
//
// THE TYPE LIST IS NOT KEPT HERE, ON PURPOSE. A chart type is real in three places:
// the dropdown offers it (ChartDisplayCfg.jsx), this module draws it, and
// backend/pdf_chart.py paints it. Until T1527 nothing compared the three, which is how
// `scatter` came to be offered and drawn on screen while the print painter had no arm
// for it and fell through to bars -- a chart that printed as the WRONG chart rather
// than as a blank box, so nobody reported it.
//
// check_chart_type_parity.py reads all three surfaces straight from the code that
// produces them -- the dropdown's own options array, the `chartType === '...'` arms
// below, the `ctype` arms in pdf_chart.py. A fourth list, kept here for the gate to
// read, would be one more thing to forget: it would drift from the dropdown exactly
// the way the dropdown drifted from the painter.
//
// ADDING A TYPE: an option in ChartDisplayCfg, an arm here, an arm in pdf_chart.py
// (plus a painter in pdf_svg.py if it needs one). The gate fails until all three exist.
import {
  ComposedChart, BarChart, Bar, Cell, LineChart, Line, PieChart, Pie, ScatterChart, Scatter,
  AreaChart, Area, FunnelChart, Funnel, LabelList, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
} from 'recharts';
import { SERIES_COLORS, categoricalText } from '../../utils/categoricalColors';
import { useTheme } from '../../context/ThemeContext';
import { numericX, pieLabelsThatFit, pieOuterPct, scatterDots } from './chartMath';   // T2396
import ProgressBars from './ProgressBars';   // T2169: plain blocks, no recharts element

const PALETTE = SERIES_COLORS;

// T2172: the funnel's geometry, MIRRORED by _FUNNEL_* in backend/pdf_svg.py so the
// paper draws the same chart. Margin = recharts' default, spelled out so it cannot drift.
const FUNNEL_MARGIN = { top: 5, right: 5, bottom: 5, left: 5 };
const FUNNEL_SHARE = 0.6;
const FUNNEL_LABEL_GAP = 12;

/** A number written in its slice's colour: on a dark card in the lighter text shade (T954). */
function SliceText({ fill, ...rest }) {
  return <text {...rest} fill={categoricalText(fill, useTheme().theme === 'dark')} />;
}

// T2396: the labels stand outside the ring, so a phone-wide chart needs room for them,
// and two thin neighbours must not print on top of each other.
function pieLabelProps(pieData, { numAxis, labelWidth, boxW }) {
  const textOf = (v) => (numAxis.leftLabel ? numAxis.leftLabel(v) : String(v));
  const widest = labelWidth ? pieData.reduce((m, d) => Math.max(m, labelWidth(textOf(d.value)) * 1.25), 0) : 0;
  const outerPct = pieOuterPct(boxW, widest);
  if (pieData.length > 12) return { outerPct, label: false, labelLine: false };
  const radius = ((boxW ? Math.min(boxW, 300) : 300) / 2) * (outerPct / 100) + 20;
  const shown = pieLabelsThatFit(pieData.map((d) => d.value), radius);
  return {
    outerPct,
    label: ({ x, y, textAnchor, index, fill, value }) => (shown.has(index)
      ? <SliceText x={x} y={y} textAnchor={textAnchor} dominantBaseline="central" fill={fill}>{textOf(value)}</SliceText> : null),
    labelLine: ({ index, points, stroke }) => (shown.has(index)
      ? <polyline points={points.map((p) => p.x + ',' + p.y).join(' ')} stroke={stroke} fill="none" /> : null),
  };
}

export function renderChartInner(ctx) {
  const {
    chartType, chartData, series, y2Type, axisGeom, numAxis, tooltipProps, legendProps,
    showLegend, colorFor, handleDrill, handleChartBg, handleCatOrAll, clickToRecords,
    stackId, barLayout, highlightKey, boxW = null, labelWidth = null,
  } = ctx;
    // T2169: the progress bar has no axes, no second axis and no recharts element
    // -- it answers before anything below looks at the series.
    if (chartType === 'progress') return <ProgressBars ctx={ctx} />;
    const rightSeries = series.filter((s) => s.axis === 'right');
    const leftSeries = series.filter((s) => s.axis !== 'right');
    // T1362: the chart TYPE decides first, the second axis only after it. A pie
    // has no axes at all, so a configured second axis has nothing to attach to
    // -- and while the combo branch was tested first, picking Pie or Donut on a
    // combo chart changed nothing on screen. The PDF path has dispatched in this
    // order all along (pdf_render._render_chart: pie/donut, then line, then
    // bar+orientation); the browser was the outlier, same as in T1171.
    if (chartType !== 'pie' && chartType !== 'donut' && rightSeries.length > 0) {
      const secType = y2Type || 'line';
      const primIsLine = chartType === 'line';
      const primIsScatter = chartType === 'scatter';
      // T1362: and the same setting reached the same dead end -- "Bar
      // orientation" wrote 'horizontal' into the config and nothing moved,
      // because this branch drew a <ComposedChart> with no `layout` at all
      // while barLayout was read only by the single-axis <BarChart> below.
      // Sideways means exactly what it means there: the categories move to the
      // Y axis and BOTH value axes become X axes -- the second one on top,
      // since "right" stops meaning anything once the chart is on its side.
      const sideways = !primIsLine && !primIsScatter && barLayout === 'vertical';
      const leftAxis = sideways ? { xAxisId: 'left' } : { yAxisId: 'left' };
      const rightAxis = sideways ? { xAxisId: 'right' } : { yAxisId: 'right' };
      return (
        <ComposedChart data={chartData} layout={sideways ? 'vertical' : 'horizontal'}
          margin={{ top: 8, right: 12, left: sideways ? 0 : axisGeom.marginLeft, bottom: 4 }} onClick={clickToRecords ? handleChartBg : undefined}>
          <CartesianGrid strokeDasharray="3 3" horizontal={!sideways} vertical={sideways} />
          {sideways ? (
            <>
              <XAxis xAxisId="left" type="number" tick={{ fontSize: 11 }} {...numAxis.leftX} />
              <XAxis xAxisId="right" orientation="top" type="number" tick={{ fontSize: 11 }} {...numAxis.rightX} />
              <YAxis type="category" dataKey="x" tick={{ fontSize: 11 }} {...axisGeom.yCat} />
            </>
          ) : (
            <>
              <XAxis type="category" dataKey="x" tick={{ fontSize: 11 }} interval={0} {...axisGeom.xAxis} />
              <YAxis yAxisId="left" type="number" tick={{ fontSize: 11 }} {...numAxis.left} />
              <YAxis yAxisId="right" orientation="right" type="number" tick={{ fontSize: 11 }} {...numAxis.right} />
            </>
          )}
          <Tooltip {...tooltipProps} />
          {showLegend && <Legend {...legendProps} wrapperStyle={{ fontSize: 11 }} />}
          {leftSeries.map((s, idx) => {
            const key = 'l' + (s.key != null ? s.key : s.name);
            const color = colorFor(s, idx, idx === 0);
            if (primIsLine) return <Line key={key} {...leftAxis} type="monotone" dataKey={s.name} stroke={color} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />;
            // T1362: Scatter as the PRIMARY type used to fall through to bars
            // here -- the third type this branch quietly overrode.
            if (primIsScatter) return <Scatter key={key} {...leftAxis} name={s.name} dataKey={s.name} fill={color} isAnimationActive={false} />;
            return (
              <Bar key={key} {...leftAxis} dataKey={s.name} stackId={stackId} fill={color} maxBarSize={52} radius={stackId ? 0 : 2} isAnimationActive={false}
                cursor={clickToRecords ? 'pointer' : undefined} onClick={clickToRecords ? (entry) => handleDrill(entry, s, color) : undefined} />
            );
          })}
          {rightSeries.map((s, idx) => {
            const color = colorFor(s, leftSeries.length + idx);
            if (secType === 'bar') return <Bar key={'r' + s.name} {...rightAxis} dataKey={s.name} fill={color} maxBarSize={52} radius={2} isAnimationActive={false} />;
            if (secType === 'scatter') return <Scatter key={'r' + s.name} {...rightAxis} dataKey={s.name} fill={color} isAnimationActive={false} />;
            return <Line key={'r' + s.name} {...rightAxis} type="monotone" dataKey={s.name} stroke={color} strokeWidth={2} dot={{ r: 2 }} isAnimationActive={false} />;
          })}
        </ComposedChart>
      );
    }
    if (chartType === 'pie' || chartType === 'donut') {
      const firstName = series[0] && series[0].name;
      const pieData = chartData.map((d) => ({ name: d.x, x: d.x, _key: d._key, value: firstName ? (Number(d[firstName]) || 0) : 0 }));
      const { outerPct, label, labelLine } = pieLabelProps(pieData, { numAxis, labelWidth, boxW });
      return (
        <PieChart>
          <Tooltip {...tooltipProps} />
          {showLegend && <Legend {...legendProps} wrapperStyle={{ fontSize: 11 }} />}
          <Pie data={pieData} dataKey="value" nameKey="name" cx="50%" cy="50%" outerRadius={outerPct + '%'} innerRadius={chartType === 'donut' ? '52%' : 0} isAnimationActive={false} label={label} labelLine={labelLine}
            onClick={clickToRecords ? (entry) => handleDrill(entry, null) : undefined}>
            {pieData.map((d, i) => (
              <Cell key={i} fill={PALETTE[i % PALETTE.length]} cursor={clickToRecords ? 'pointer' : undefined}
                fillOpacity={highlightKey != null ? (d._key === highlightKey ? 1 : 0.25) : 1} />
            ))}
          </Pie>
        </PieChart>
      );
    }
    if (chartType === 'area') {
    // Area is the line chart with a filled band, and it is deliberately the SAME
    // axes, grid and click handling -- the paper side shares its painter with the
    // line for exactly this reason (pdf_svg._svg_area).
    //
    // STACKING IS NOT PASSED HERE, on purpose. Recharts would stack these bands
    // happily, but pdf_svg._svg_area draws each series from the same baseline, so a
    // stacked area would show one set of totals on screen and a different set on
    // paper. That is the exact defect this ticket exists to remove -- offering a
    // setting whose two renderers disagree is worse than not offering it -- so
    // stacked area waits for a stacked area PAINTER rather than shipping half of
    // itself. Bars stack on both sides already (_svg_bar takes `stacked`).
    return (
      <AreaChart data={chartData} margin={{ top: 8, right: 12, left: axisGeom.marginLeft, bottom: 4 }} onClick={clickToRecords ? handleCatOrAll : undefined}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis type="category" dataKey="x" tick={{ fontSize: 11 }} interval={0} {...axisGeom.xAxis} />
        <YAxis type="number" tick={{ fontSize: 11 }} {...numAxis.left} />
        <Tooltip {...tooltipProps} />
        {showLegend && <Legend {...legendProps} wrapperStyle={{ fontSize: 11 }} />}
        {series.map((s, idx) => {
          const color = colorFor(s, idx, idx === 0);
          return (
            <Area key={(s.key != null ? s.key : s.name)} type="monotone" dataKey={s.name}
              stroke={color} fill={color} fillOpacity={0.25} strokeWidth={2} isAnimationActive={false} />
          );
        })}
      </AreaChart>
    );
  }
  if (chartType === 'funnel') {
    // One stage per category from the FIRST series, like the pie -- a funnel compares
    // stages of one measure. Order is the order the data arrives in: sorting by value
    // would quietly turn a funnel that widens (a real result worth seeing) into one
    // that always narrows. Mirrors pdf_svg._svg_funnel.
    //
    // T2172: and the paper draws THIS geometry (tester #40, "PDF differs from the
    // widget"). The funnel takes FUNNEL_SHARE of the width, the last stage is a
    // rectangle (recharts' default triangle has no paper twin and hides the last
    // stage's size), and every label stands in ONE column right of the funnel as
    // "name  value" -- position="right" put each label beside its own stage, so the
    // widest one was drawn past the chart's edge and never seen.
    const firstName = series[0] && series[0].name;
    const funnelData = chartData.map((d, i) => ({
      name: d.x, x: d.x, _key: d._key,
      value: firstName ? (Number(d[firstName]) || 0) : 0,
      fill: PALETTE[i % PALETTE.length],
    }));
    const fmt = numAxis.leftLabel || String;
    const funnelLabel = ({ parentViewBox, viewBox, index }) => {
      const d = funnelData[index];
      if (!d || !parentViewBox || !viewBox) return null;
      return (
        <text x={parentViewBox.x + parentViewBox.width * FUNNEL_SHARE + FUNNEL_LABEL_GAP} y={viewBox.y + viewBox.height / 2}
          dominantBaseline="middle" fontSize={11} fill="var(--fg-2)">
          {String(d.name).slice(0, 18) + '  ' + fmt(d.value)}
        </text>
      );
    };
    // The funnel is narrowed by its SHAPE, not by <Funnel width="60%">: that prop is
    // spread onto every trapezoid as well and overrides its numeric width, so recharts
    // drew four empty <g> (measured on beta, 4ea12f3ca). Same centre and widths as
    // computeFunnelTrapezoids, scaled into the left FUNNEL_SHARE of the plot.
    const funnelShape = ({ y, upperWidth, lowerWidth, height, fill, parentViewBox }) => {
      if (!parentViewBox || !(height > 0)) return null;
      const cx = parentViewBox.x + parentViewBox.width * FUNNEL_SHARE / 2;
      const t = (upperWidth || 0) * FUNNEL_SHARE / 2, b = (lowerWidth || 0) * FUNNEL_SHARE / 2;
      return <polygon points={`${cx - t},${y} ${cx + t},${y} ${cx + b},${y + height} ${cx - b},${y + height}`} fill={fill} />;
    };
    return (
      <FunnelChart margin={FUNNEL_MARGIN}>
        <Tooltip {...tooltipProps} />
        <Funnel data={funnelData} dataKey="value" nameKey="name" isAnimationActive={false}
          lastShapeType="rectangle" shape={funnelShape} activeShape={funnelShape}
          onClick={clickToRecords ? (entry) => handleDrill(entry, null) : undefined}>
          <LabelList dataKey="name" content={funnelLabel} />
        </Funnel>
      </FunnelChart>
    );
  }
  if (chartType === 'line') {
      return (
        <LineChart data={chartData} margin={{ top: 8, right: 12, left: axisGeom.marginLeft, bottom: 4 }} onClick={clickToRecords ? handleCatOrAll : undefined}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis type="category" dataKey="x" tick={{ fontSize: 11 }} interval={0} {...axisGeom.xAxis} />
          <YAxis type="number" tick={{ fontSize: 11 }} {...numAxis.left} />
          <Tooltip {...tooltipProps} />
          {showLegend && <Legend {...legendProps} wrapperStyle={{ fontSize: 11 }} />}
          {series.map((s, idx) => (
            <Line key={(s.key != null ? s.key : s.name)} type="monotone" dataKey={s.name} stroke={colorFor(s, idx, idx === 0)} strokeWidth={2} dot={{ r: 2 }} activeDot={{ r: 4 }} isAnimationActive={false} />
          ))}
        </LineChart>
      );
    }
    if (chartType === 'scatter') {
      const nums = numericX(chartData.map((d) => d.x));   // T2396: two measures = two scales
      return (
        <ScatterChart margin={{ top: 8, right: 12, left: axisGeom.marginLeft, bottom: 4 }} onClick={clickToRecords ? handleCatOrAll : undefined}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis type="category" dataKey="x" tick={{ fontSize: 11 }} interval={0} {...axisGeom.xAxis} allowDuplicatedCategory={false} {...(nums ? { type: 'number', domain: ['auto', 'auto'], interval: 'preserveStartEnd', angle: 0, textAnchor: 'middle', height: 24 } : {})} />
          <YAxis type="number" dataKey="y" tick={{ fontSize: 11 }} {...numAxis.left} />
          <Tooltip {...tooltipProps} cursor={{ strokeDasharray: '3 3' }} />
          {showLegend && <Legend {...legendProps} wrapperStyle={{ fontSize: 11 }} />}
          {series.map((s, idx) => (
            <Scatter key={(s.key != null ? s.key : s.name)} name={s.name} fill={colorFor(s, idx, idx === 0)} isAnimationActive={false}
              data={scatterDots(chartData, s.data, nums)} />
          ))}
        </ScatterChart>
      );
    }
    return (
      <BarChart data={chartData} layout={barLayout} margin={{ top: 8, right: 12, left: barLayout === 'vertical' ? 0 : axisGeom.marginLeft, bottom: 4 }} onClick={clickToRecords ? handleChartBg : undefined}>
        <CartesianGrid strokeDasharray="3 3" horizontal={barLayout === 'horizontal'} vertical={barLayout === 'vertical'} />
        {barLayout === 'vertical' ? (
          <>
            <XAxis type="number" tick={{ fontSize: 11 }} {...numAxis.leftX} />
            <YAxis type="category" dataKey="x" tick={{ fontSize: 11 }} {...axisGeom.yCat} />
          </>
        ) : (
          <>
            <XAxis type="category" dataKey="x" tick={{ fontSize: 11 }} interval={0} {...axisGeom.xAxis} />
            <YAxis type="number" tick={{ fontSize: 11 }} {...numAxis.left} />
          </>
        )}
        <Tooltip {...tooltipProps} cursor={{ fill: 'rgba(127,127,127,0.10)' }} />
        {showLegend && <Legend {...legendProps} wrapperStyle={{ fontSize: 11 }} />}
        {series.map((s, idx) => (
          <Bar key={(s.key != null ? s.key : s.name)} isAnimationActive={false} dataKey={s.name} stackId={stackId} fill={colorFor(s, idx, idx === 0)} maxBarSize={52} radius={stackId ? 0 : 2}
            cursor={clickToRecords ? 'pointer' : undefined}
            onClick={clickToRecords ? (entry) => handleDrill(entry, s, colorFor(s, idx, idx === 0)) : undefined}>
            {highlightKey != null && chartData.map((d, i) => (
              <Cell key={i} fillOpacity={d._key === highlightKey ? 1 : 0.2} />
            ))}
          </Bar>
        ))}
      </BarChart>
    );
}
