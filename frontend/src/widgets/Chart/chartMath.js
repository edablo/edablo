// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/chartMath.js -- T2396: the arithmetic of "do these labels fit", kept
// out of React so frontend/scripts/test_chart_math.cjs can assert it without a browser.

/** The value axis of 100 % stacking: shares of 100, not raw numbers up to 120. */
export const PERCENT_AXIS = { domain: [0, 100], ticks: [0, 25, 50, 75, 100], tickFormatter: (v) => v + '%' };

/**
 * The angle of the category labels when the designer left it on Auto.
 *
 * Two parallel lines of text at angle a, one step apart, are step * sin(a) from each
 * other. Under a line height they run into one another -- which is what twelve months
 * did on a phone at the old fixed -25. So: flat when everything fits, else the first
 * angle whose lines clear each other, else vertical.
 */
export function autoLabelAngle({ count, crowded, plotW, lineH }) {
  if (count <= 6 && !crowded) return 0;
  if (!plotW || count < 2) return -25;   // not measured yet: the historic angle
  const step = plotW / count;
  for (const a of [25, 45]) if (step * Math.sin((a * Math.PI) / 180) >= lineH) return -a;
  return -90;
}

/** The value to measure the axis width with. The top tick is rounded UP from the data,
 *  so 99,000 gets a tick of 100,000 -- one digit wider than anything in the data. */
export function axisTopFor(max) {
  return max > 10 ? Math.round(max * 1.25) : max;
}

/** The largest value the axis has to reach. A stack is as tall as its SUM, not as its
 *  largest part, so stacked bars need a wider axis than any one value in them. */
export function axisPeak(rows, names, stacked) {
  let max = 0;
  (rows || []).forEach((d) => {
    const vals = names.map((n) => Math.abs(Number(d[n]))).filter((v) => Number.isFinite(v));
    max = Math.max(max, stacked ? vals.reduce((a, b) => a + b, 0) : 0, ...vals);
  });
  return max;
}

/** The dots of one scatter series: only the categories that hold a record. A gap drawn
 *  at 0 reads as "a machine that earned nothing". */
export function scatterDots(rows, data, nums) {
  return (rows || []).map((d, i) => ({ x: nums ? nums[i] : d.x, y: data && data[i] != null ? Number(data[i]) : NaN, _key: d._key }))
    .filter((p) => Number.isFinite(p.y));
}

/** The X values as numbers when EVERY category is one, else null. A scatter of two
 *  measures needs a scale, not a row of evenly spaced categories.
 *  Mirrored by _numeric_cats in backend/pdf_svg.py. */
export function numericX(values) {
  if (!values || values.length < 2) return null;
  const out = [];
  for (const v of values) {
    if (v == null || String(v).trim() === '' || !Number.isFinite(Number(v))) return null;
    out.push(Number(v));
  }
  return out;
}

/**
 * Which pie slices keep their value label. Labels of neighbouring thin slices land on
 * each other; the larger slice keeps its label and the smaller one gives way -- its
 * value is still in the tooltip.
 * @param radius px from the centre to the label
 * @returns Set of slice indexes to label
 */
export function pieLabelsThatFit(values, radius, lineH = 13) {
  const nums = values.map((v) => Math.max(0, Number(v) || 0));
  const total = nums.reduce((a, b) => a + b, 0);
  if (!total) return new Set();
  let acc = 0;
  const pos = nums.map((v, i) => {
    const mid = ((acc + v / 2) / total) * 2 * Math.PI;
    acc += v;
    return { i, v, y: Math.sin(mid) * radius, right: Math.cos(mid) >= 0 };
  });
  const kept = [];
  pos.filter((p) => p.v > 0).sort((a, b) => b.v - a.v).forEach((p) => {
    if (!kept.some((k) => k.right === p.right && Math.abs(k.y - p.y) < lineH)) kept.push(p);
  });
  return new Set(kept.map((p) => p.i));
}

/** Outer radius in % of a pie whose value labels stand outside it: a narrow box gives
 *  room to the labels, a wide one keeps the usual 78 %. */
export function pieOuterPct(boxW, labelW) {
  if (!boxW || boxW >= 480) return 78;
  return Math.max(45, Math.min(78, Math.floor(((boxW / 2 - labelW - 24) / (boxW / 2)) * 100)));
}

// T2494: a sum without its value field cannot be asked for (the server answers 400, and the designer
// saw a red error between the two choices). Until the field is chosen the chart keeps counting, and
// an unfinished second measure is not drawn.
const measureReady = (m) => !m || !m.agg || m.agg === 'count' || !!m.fieldId;
export const yBody = (y) => (measureReady(y) ? { fieldId: (y && y.fieldId) || undefined, agg: (y && y.agg) || 'count', label: (y && y.label) || undefined } : { agg: 'count' });
// T2601: a measure without a label of its own is named in the language of the
// interface ("Count" -> "Liczba"). The server echoes the label as the series
// name, so legend, tooltip and data keys all agree. `name(agg)` returns the word.
export const namedMeasure = (body, name) => (body && !body.label && typeof name === 'function'
  ? { ...body, label: name(body.agg || 'count') || undefined } : body);
export const y2Body = (y2) => (y2 && y2.agg && measureReady(y2) ? { fieldId: y2.fieldId || undefined, agg: y2.agg, label: y2.label || undefined } : undefined);
