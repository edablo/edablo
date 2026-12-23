// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/presets.js (T2169) -- import-free on purpose: WidgetConfigPanel and the
// picker read it, and widgets/registry.js (which imports every widget) re-exports it.

/**
 * T2169: a PRESET is a picker entry that is not a widget type of its own -- the
 * same engine with a setting fixed in advance. "Progress bar" is the chart with
 * chartType 'progress': for the designer it is its own item, its own short
 * settings and its own name (the maintainer, 2026-11-10), while the data, the filters, the
 * drill and the PDF stay the chart's, so nothing is copied. Every backend list of
 * widget types (permissions, print, AI schema) therefore already knows it.
 */
export const WIDGET_PRESETS = [
  {
    key: 'progress', type: 'chart', label: 'Progress bar',
    // T2556 (2026-12-23): released to live by the maintainer's decision; `beta: true` after the label brings the gate back.
    // What makes a stored `chart` THIS preset. Read by presetOf() below and by
    // backend/scripts/check_beta_in_live.py (a beta preset published on a client
    // tenant is reported like a beta type) -- one declaration, two readers.
    match: { chartType: 'progress' },
    description: 'How many of how many are done — one bar of status segments, or one bar per project',
    defaultSize: { w: 12, h: 12 },   // title + label + bar + legend; 6 rows left a 6 px bar
    // Chapters of the base type that mean nothing here: the status field and the
    // bar order are asked in the progress panel itself (Display).
    hideChapters: ['grouping', 'sort'],
    config: { chartType: 'progress', legend: 'bottom', progress: { label: 'count' } },
  },
];

/** The preset a stored widget was made from, or null (read from its config, not stored). */
export function presetOf(type, config) {
  if (!config) return null;
  return WIDGET_PRESETS.find((p) => p.type === type
    && Object.entries(p.match).every(([k, v]) => config[k] === v)) || null;
}
