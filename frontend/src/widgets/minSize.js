// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/minSize.js (T2181) -- import-free, like presets.js: the canvas reads it
// on every layout pass and must not pull the registry (every widget) along.
//
// The smallest box, in grid units (COLS = 24 across, 14 px per row), a designer
// can drag a widget down to. Until T2181 every widget could be shrunk to one
// column by one row (6 px), so a tester resized a chart, a table and an empty
// calculator until their content -- and even the "add inputs" empty state -- was
// cut off with nothing on screen saying so. A floor per TYPE, because a stat
// tile reads at 3 columns and a scheduler does not; measured against each
// widget's header + empty state at the narrowest desktop canvas.
//
// Existing boxes already smaller than their floor are NOT rewritten: RGL applies
// minW/minH while a handle is held, so the next resize brings them up to it.
//
// A type NOT listed keeps the old 1x1: the same canvas lays out record layouts,
// whose field rows, dividers and buttons are legitimately one or two rows tall.
const DEFAULT_MIN = { w: 1, h: 1 };

export const WIDGET_MIN_SIZE = {
  text:        { w: 2, h: 2 },
  stat:        { w: 3, h: 5 },
  image:       { w: 3, h: 4 },
  chart:       { w: 6, h: 12 },
  pivot:       { w: 6, h: 10 },
  table:       { w: 6, h: 8 },
  data:        { w: 6, h: 8 },
  map:         { w: 6, h: 12 },
  scanner:     { w: 6, h: 12 },
  timer:       { w: 4, h: 10 },
  calculator:  { w: 6, h: 12 },
  wizard:      { w: 8, h: 14 },
  scheduler:   { w: 12, h: 14 },
  tree:        { w: 6, h: 10 },
  matrix:      { w: 12, h: 12 },
  activity:    { w: 6, h: 8 },
  alerts:      { w: 6, h: 8 },
};

export function minSizeOf(type) {
  return WIDGET_MIN_SIZE[type] ?? DEFAULT_MIN;
}
