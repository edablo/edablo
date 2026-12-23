// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/widgets/Chart/progressModel.js -- the progress bar's arithmetic
// (T2169), kept import-free so the headless guard
// (frontend/scripts/test_chart_progress.cjs) loads the REAL functions, and so the
// paper painter (backend/pdf_progress.py) has one written source to mirror.
//
// WHAT IS MEASURED. Every status value (a category in single-bar mode, a series in
// list mode) has a ROLE:
//   done  -- counted in A and in B
//   total -- counted in B only (the default: an unassigned status is "still to do")
//   skip  -- not drawn, not in the legend, not in B (e.g. Cancelled)
// The label reads "A of B". Changing the roles is how the same data answers
// another question ("cancelled out of everything").
//
// TWO MODES, decided by the config rather than a switch -- the same way the chart
// decides between a pie and a stacked bar:
//   no group  -> ONE bar; its segments are the X categories (the status field on X)
//   group set -> a LIST of bars, one per X category; segments are the series

export const PROGRESS_ROLES = ['done', 'total', 'skip'];
// T2169 S5 (the maintainer 2026-11-11, reversing "thickness = the widget's height"): the bar
// has a THICKNESS setting, a fixed number of pixels. Height-derived thickness made a
// bar with the go-to-page icon thinner than its neighbour without one, because the
// icon row took the room. One table, read by the bar, the height report and the panel.
export const PROGRESS_THICKNESS = { thin: 8, medium: 16, thick: 28 };
export const PROGRESS_THICKNESS_DEFAULT = 'medium';
export function progressBarPx(thickness) {
  return PROGRESS_THICKNESS[thickness] || PROGRESS_THICKNESS[PROGRESS_THICKNESS_DEFAULT];
}

// T2211 (the maintainer 2026-11-12): how the legend lays out its statuses. The legend used to be
// a fixed two-column grid, which tore four statuses into two uneven lines. `row` (the
// default) is one line of items that wraps only when the card is too narrow, `column`
// is one under another, `grid` keeps the old two columns. Stored as progress.legendLayout.
export const PROGRESS_LEGEND_LAYOUTS = ['row', 'column', 'grid'];
export const PROGRESS_LEGEND_LAYOUT_DEFAULT = 'row';
export function progressLegendLayout(v) {
  return PROGRESS_LEGEND_LAYOUTS.includes(v) ? v : PROGRESS_LEGEND_LAYOUT_DEFAULT;
}
export const PROGRESS_ROLE_DEFAULT = 'total';

export function roleOf(roles, name) {
  const r = roles && typeof roles === 'object' ? roles[name] : null;
  return PROGRESS_ROLES.includes(r) ? r : PROGRESS_ROLE_DEFAULT;
}

/**
 * T2217: a status field that is a NUMBER has no options to give a role, so the
 * panel stores one threshold instead: `progress.doneValue`. A status whose name
 * reads as that number is Done (a blank threshold matches nothing). An explicit
 * `roles` entry still wins, so the old hand-written workaround keeps working.
 * Mirrored by pdf_progress.role_for.
 */
export function roleFor(roles, name, doneValue) {
  const r = roles && typeof roles === 'object' ? roles[name] : null;
  if (PROGRESS_ROLES.includes(r)) return r;
  if (doneValue == null || String(doneValue).trim() === '' || String(name).trim() === '') return PROGRESS_ROLE_DEFAULT;
  const a = Number(name), b = Number(doneValue);
  return isFinite(a) && isFinite(b) && a === b ? 'done' : PROGRESS_ROLE_DEFAULT;
}

/** T2556: the setup shows 100 while its number is not set, so an unset number IS 100. Only for a
 *  status without a colour of its own: an option of a select field always has one, and its role is
 *  set in the panel -- an option called "100" does not become Done by its name. Roles written by
 *  hand for a number field (before T2217) also stay the whole answer. */
export const DONE_VALUE_DEFAULT = 100;
export const thresholdOf = (doneValue, own) => (own || (doneValue != null && String(doneValue).trim() !== '') ? doneValue : DONE_VALUE_DEFAULT);

const num = (v) => { const n = Number(v); return isFinite(n) ? n : 0; };

/**
 * An option colour fit to FILL a bar. Baserow's option colours are chip
 * BACKGROUNDS, meant to sit under dark text: light-green is #d0f6dc, light-gray
 * #f5f5f5 -- on the bar's neutral track they all but vanish (measured on the
 * first beta render, T2169). A colour that pale keeps its hue and is brought to a
 * mid lightness, so "green option" still reads green; a grey stays grey; a colour
 * that is already strong, and every colour the designer picked, is left alone.
 * Mirrored by pdf_progress.bar_tone.
 */
export function barTone(hex) {
  const m = /^#([0-9a-f]{6})$/i.exec(String(hex || ''));
  if (!m) return hex;
  const n = parseInt(m[1], 16);
  const r = ((n >> 16) & 255) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
  if (l <= 0.8) return hex;
  const d = mx - mn;
  const s0 = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
  let h = 0;
  if (d) h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h = (h * 60 + 360) % 360;
  const grey = s0 < 0.15;
  const S = grey ? 0 : Math.max(s0, 0.55), L = grey ? 0.68 : 0.52;
  const c = (1 - Math.abs(2 * L - 1)) * S, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), o = L - c / 2;
  const [R, G, B] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  const to = (v) => Math.round((v + o) * 255).toString(16).padStart(2, '0');
  return '#' + to(R) + to(G) + to(B);
}

/**
 * @param {object} data   chart-aggregate response ({categories, categoryKeys, categoryColors, series})
 * @param {object} opts   {roles, sort, colors, palette, doneValue, doneColor, otherColor}
 *   doneValue / doneColor / otherColor: T2217, the number-field setup (see roleFor).
 *   sort 'remaining' = most left to do first (B - A, descending); anything else
 *   keeps the order the server returned (options / label / value -- the server
 *   sorts those, and the PDF reads the same response).
 * @returns {{grouped:boolean, bars:Array, legend:Array}}
 *   bar     = {label, key, done, total, segments:[{name, key, value, color, role}]}
 *   legend  = [{name, key, value, color}] -- the non-skipped statuses, with totals
 */
export function buildProgress(data, opts = {}) {
  const roles = opts.roles || null;
  const colors = opts.colors || {};
  const palette = Array.isArray(opts.palette) && opts.palette.length ? opts.palette : ['var(--fg-faint)'];
  const cats = (data && Array.isArray(data.categories)) ? data.categories : [];
  const keys = (data && Array.isArray(data.categoryKeys)) ? data.categoryKeys : [];
  const catColors = (data && Array.isArray(data.categoryColors)) ? data.categoryColors : [];
  const series = ((data && Array.isArray(data.series)) ? data.series : []).filter((s) => s && s.axis !== 'right');
  const grouped = !!(data && data.meta && data.meta.grouped);
  // T2217: a colour picked for one status wins; then the Done / other colour of the
  // panel; then the option's own colour; then the palette.
  const byHand = !!roles && Object.keys(roles).length > 0;
  const roleIn = (name, own) => roleFor(roles, name, thresholdOf(opts.doneValue, own || byHand));
  const tone = opts.tone || ((c) => c);   // T954: passed in, this file stays import-free
  const pick = (name, own, idx, role) => tone(colors[name]
    || (role === 'done' ? opts.doneColor : opts.otherColor))
    || (own ? barTone(own) : palette[idx % palette.length]);

  const tally = (segments) => {
    let done = 0, total = 0;
    segments.forEach((s) => { if (s.role === 'done') done += s.value; total += s.value; });
    return { done, total };
  };

  let bars;
  let legend;
  if (!grouped) {
    const first = series[0];
    const segs = cats.map((c, i) => {
      const role = roleIn(String(c), catColors[i]);
      return {
        name: String(c), key: keys[i] != null ? keys[i] : null,
        value: num(first && first.data && first.data[i]),
        color: pick(String(c), catColors[i], i, role), role,
      };
    }).filter((s) => s.role !== 'skip');
    bars = [{ label: null, key: null, segments: segs.filter((s) => s.value > 0), ...tally(segs) }];
    legend = segs.map(({ name, key, value, color }) => ({ name, key, value, color }));
  } else {
    const live = series.map((s, idx) => { const role = roleIn(s.name, s.color); return { s, idx, role, color: pick(s.name, s.color, idx, role) }; })
      .filter((x) => x.role !== 'skip');
    bars = cats.map((c, i) => {
      const segs = live.map(({ s, role, color }) => ({ name: s.name, key: s.key != null ? s.key : null, value: num(s.data && s.data[i]), color, role }));
      // "Done" grows from the left of every bar in a list (the sketch the maintainer
      // accepted): done segments first, the rest in the option order the server sent.
      const ordered = [...segs.filter((x) => x.role === 'done'), ...segs.filter((x) => x.role !== 'done')];
      return { label: String(c), key: keys[i] != null ? keys[i] : null, segments: ordered.filter((x) => x.value > 0), ...tally(segs) };
    });
    legend = live.map(({ s, color }) => ({
      name: s.name, key: s.key != null ? s.key : null, color,
      value: (s.data || []).reduce((a, v) => a + num(v), 0),
    }));
    if (opts.sort === 'remaining') {
      bars = bars.map((b, i) => ({ b, i }))
        .sort((p, q) => ((q.b.total - q.b.done) - (p.b.total - p.b.done)) || (p.i - q.i))
        .map((p) => p.b);
    }
  }
  return { grouped, bars, legend };
}

/** 'count' -> "A of B", 'percent' -> "NN%", 'none' -> ''. fmt formats one number. */
export function progressLabel(done, total, mode, fmt) {
  const f = typeof fmt === 'function' ? fmt : String;
  if (mode === 'none') return '';
  if (mode === 'percent') return (total > 0 ? Math.round((done / total) * 100) : 0) + '%';
  return f(done) + ' of ' + f(total);
}

/**
 * The bar-order setting -> the x.sort / x.order the server understands, plus
 * whether the client re-sorts afterwards. ONE table, read by the config panel
 * (which writes x) and by nobody else -- the server and the paper both sort from x.
 */
export const PROGRESS_SORTS = {
  options:    { x: { sort: 'options', order: 'asc' } },
  alpha_asc:  { x: { sort: 'x', order: 'asc' } },
  alpha_desc: { x: { sort: 'x', order: 'desc' } },
  remaining:  { x: { sort: 'x', order: 'asc' } },
  value:      { x: { sort: 'value', order: 'desc' } },
};
