// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/widgets/Chart/stackRows.js -- the chart's row arithmetic, kept
// import-free so the headless guard (frontend/scripts/test_chart_stack.cjs) can
// load the REAL function instead of a copy of it.
//
// T1190: 100% stacking normalises the STACK. The second-axis series is not part
// of the stack -- it is drawn without a stackId, against its own scale -- so it
// belongs neither in the denominator nor under the division. Counting it in did
// both kinds of damage at once: every real segment's share was computed against
// an inflated total (a bar whose parts should read 100% no longer did), and the
// second-axis series itself was plotted as its share of that total, which on a
// right axis with an independent scale means nothing at all.

/** True when `s` rides the secondary axis and is therefore outside the stack. */
export function isSecondAxis(s) {
  return !!s && s.axis === 'right';
}

/**
 * Recharts rows for `categories`.
 *
 * @param {object} data    aggregate response ({categories, categoryKeys})
 * @param {Array}  series  [{name, axis, data:[]}]
 * @param {boolean} is100  100% stacking on
 * @returns {Array} one row per category: {x, _key, [seriesName]: value}
 */
export function buildChartRows(data, series, is100) {
  if (!data || !Array.isArray(data.categories)) return [];
  const list = Array.isArray(series) ? series : [];
  return data.categories.map((c, i) => {
    const o = {
      x: String(c),
      _key: (data.categoryKeys && data.categoryKeys[i] != null) ? data.categoryKeys[i] : null,
    };
    // Denominator = the stacked series only (T1190).
    let total = 0;
    if (is100) list.forEach((s) => { if (!isSecondAxis(s)) total += Number(s.data && s.data[i]) || 0; });
    list.forEach((s) => {
      const raw = (s.data && s.data[i]) != null ? s.data[i] : 0;
      // Outside the stack -> the value travels untouched, in its own scale.
      if (!is100 || isSecondAxis(s)) { o[s.name] = raw; return; }
      const v = Number(s.data && s.data[i]) || 0;
      o[s.name] = total ? +((v / total) * 100).toFixed(1) : 0;
    });
    return o;
  });
}
