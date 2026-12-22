// SPDX-License-Identifier: AGPL-3.0-or-later
// components/heightFloor.js
// T1588: the canvas holds a FLOOR under a widget's reserved height while that
// widget is still loading, and lets go of it the moment the widget reports a
// settled measurement.
//
// WHY A FLOOR AND NOT A SEED, which is the whole history of this ticket. The
// same idea was built twice as a SEED -- an initial reservation that any later
// report could beat down -- and both times it measured WORSE than doing nothing
// (warm medians 0,1271 and 0,1084 against 0,0899). The reason is structural and
// was measured in T1634: the reports that beat the reservation down are not
// placeholders, they are REAL measurements of content arriving in stages (rows
// append, aggregates land in a later request). Suppressing them is therefore not
// allowed -- they are true about a state that is about to change.
//
// A seed turns a monotonic path
//     104 -> 321 -> 412 -> 524
// into a round trip
//     524 -> 499 -> 426 -> 412 -> 510 -> 524
// and CLS sums EVERY movement, not the distance from the final state. That is
// why the gentler-looking fix was the worse one.
//
// A floor is the opposite operation: it suppresses nothing and takes max(). A
// report smaller than what this viewer measured last time does not shrink the
// cell while loading; it simply does not raise it either.
//
// ⚠ THE FLOOR IS RELEASED, and the release is the part to watch: at the first
// settled report the canvas takes the measurement as-is. If that measurement is
// SMALLER than the remembered height, the cell drops and CLS counts that drop.
// The memory is rewritten on every settled report precisely so this costs at
// most ONE visit: a widget that genuinely shrank is remembered smaller straight
// away, and the next load starts from the truth.
//
// Storage is per-viewer and per-widget, in the browser. Nothing is written to
// the tenant's saved configuration -- the maintainer rejected that explicitly (2026-09-12),
// because it would mean writing to a client's configuration in the background.
import { readRaw, writeRaw } from '../utils/storage';

const KEY = 'edablo_h_';

// Both helpers swallow a blocked store (private window, storage disabled) and
// never throw, so a viewer who cannot persist simply gets no floor.
// Number(null) is 0, not NaN -- the `> 0` test below rejects a missing key.
const read = (widgetId) => {
  const v = Number(readRaw(KEY + widgetId));
  return Number.isFinite(v) && v > 0 ? v : null;
};

const write = (widgetId, rows) => writeRaw(KEY + widgetId, String(rows));

/** The height this cell should reserve for `rows`, given what we remember. */
export function flooredHeight(widgetId, rows, settled) {
  if (!widgetId || !Number.isFinite(rows)) return rows;
  // ⚠ A caller that sends no third argument (Pivot, and anything else not built
  // on useHeightCap) must behave EXACTLY as before: no floor, ever. Treating
  // `undefined` as "not settled" would floor such a widget forever and never
  // release -- the permanent dead space the maintainer rejected, arriving by accident.
  if (settled === undefined) return rows;
  if (settled) { write(widgetId, rows); return rows; }
  const remembered = read(widgetId);
  return remembered == null ? rows : Math.max(remembered, rows);
}

/** The height a cell reserves BEFORE the widget has reported anything.
 *
 *  Without this the floor only merged REPORTS, and the dominant shift on the page
 *  that reproduces this ticket happens BEFORE the first report: measured on northwind
 *  "Kasa", the section moved 420 px at 1678 ms while the first settled report landed
 *  at 2091 ms. Until a report arrives the canvas uses the configured grid `h`, so a
 *  floor that starts at the first report starts after the jump it exists to prevent.
 *
 *  It is max(), never a replacement: a remembered height SMALLER than the configured
 *  one is ignored, so this can only ever reserve more space than today -- it cannot
 *  introduce a downward movement of its own at first paint. */
export function seedHeight(widgetId, configuredRows) {
  const remembered = read(widgetId);
  return remembered == null ? configuredRows : Math.max(remembered, configuredRows);
}

/** The onHeightChange the canvas hands a widget. Kept here rather than inline so
 *  InterfaceCanvas stays at its line cap -- and so the rule above lives with its
 *  reasoning instead of in a callback. */
export function floorReporter(widgetId, setHeightOverrides) {
  return (rows, _px, settled) => setHeightOverrides((prev) => {
    const next = flooredHeight(widgetId, rows, settled);
    return prev[widgetId] === next ? prev : { ...prev, [widgetId]: next };
  });
}
