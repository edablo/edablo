// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/widgetFormat.js
// T1246 — canvas format clipboard: what "format" means for a page widget.
//
// "Format" = how a widget LOOKS, never what it SAYS, what it COUNTS, what it
// DOES, or who may SEE it. The maintainer settled the boundary on 2026-08-29 with the
// argument that decides every borderline key: Duplicate already serves "I want
// the same tile", so format-copy has no reason to carry anything Duplicate
// carries.
//
//     Duplicate = same content and same data.   Format = same look.
//
// This replaces the six-name DENYLIST that shipped with T18 (2c90d998), which
// read "everything is format unless named as data" and, on a stat tile, let
// through the title, the description, the summary field, the aggregation, the
// jump target and the role gates. The sibling implementation for record-detail
// fields (utils/fieldFormat.js, T488, five days later and titled "T18 parity")
// already chose an allow-list and wrote the same rule in prose; this file brings
// that parity back to the canvas, so it applies a decision rather than reversing
// one.
//
// WHY AN ALLOW-LIST, given that it will one day forget a new format key: the two
// failure modes are not equal. A format key that stops being copied is VISIBLE —
// someone pastes, sees the colour did not come, and says so. A data or content
// key that should not travel is SILENT: a field id from another table returns a
// plausible number, a pasted role gate hides a widget from someone. So the rule
// for every borderline key is WHEN IN DOUBT, EXCLUDE.
//
// The lists below were built from a census of the live tenant configs (every
// widget in every page_config, keys counted per widget type and per view type),
// not from memory — which is how the original six names came to cover a table
// widget and nothing else.
//
// Two tiers, mirroring fieldFormat.js:
//   - UNIVERSAL_FMT_KEYS: presentation that means the same on any widget.
//   - TYPE_FMT_KEYS: presentation that only means something for one widget type
//     or view type, pasted only when source and target are that same type.
//
// TOP-LEVEL KEYS ONLY, deliberately. Nothing here recurses into a value. A key
// that is excluded takes everything nested inside it with it — e.g. `groupChips`
// (T1244) carries its own per-chip `colorRules`, and because `groupChips` is not
// on the list those rules cannot travel apart from the `fieldId` they belong to.

export const UNIVERSAL_FMT_KEYS = [
  'titleMode',        // whether the title shows: visible | tooltip | off
  'descriptionMode',  // whether the description shows — NOT what it says
  'headingSize',      // title text size
  'textSize',         // value text size
  'align',            // alignment of the widget's own stack
  'labelLayout',      // stacked vs inline label
  'frameStyle',       // none | border | card
  'bgColor',          // resting background tint (sidebar palette id)
  'autoHeight',       // height mode: grow to content vs fixed
  'heightCap',        // the fixed height, in px, when autoHeight is off
];

// Keyed by VIEW type for envelope (v2) widgets and by WIDGET type for flat ones.
// An absent entry is not an error: the widget simply gets the universal keys.
export const TYPE_FMT_KEYS = {
  // ── flat widgets ──────────────────────────────────────────────────────────
  stat: [
    'decimals', 'separator', 'prefix', 'suffix',  // number presentation
    'format',                                     // legacy currency/percent enum
    'colorRules',                                 // conditional colours, WITH thresholds
    'drillWidthPx',                               // width of the drill panel
  ],
  chart: [
    'chartType', 'stacking', 'orientation', 'legend',
    'y2Type', 'barColor', 'xLabelAngle',
    'hideWhenEmpty',   // T2209: the Progress bar's "No data: Show / Hide" on a record card
  ],
  master_detail: ['listWidth', 'fillPage'],
  // text / section_header / image / pivot: universal keys only. Their remaining
  // keys are the text itself, the badge set, the image source or the metric
  // definition — content and data, all of it.

  // ── envelope view types ───────────────────────────────────────────────────
  table: ['rowHeight', 'gridLinesV', 'gridLinesH', 'showLeadCol', 'showFooter', 'frozenCols', 'colorRules'],
  list: ['photoSide', 'colorRules'],
  calendar: ['eventSize', 'size', 'colorRules', 'defaultScale', 'defaultWeekendMode'],
  kanban: ['cardSize'],
  // `widgetSize` is NOT here on purpose: kanban derives autoHeight's default from
  // it (`autoHeight ?? widgetSize === 'XL'`), so carrying one without the other
  // would pin an explicit height on a target that was following its own size.
  // Painting already handles the case that matters -- a source without autoHeight
  // writes undefined, and the target falls back to its own derived default.
  timeline: ['zoom', 'rowHeight', 'colorRules'],
  gallery: ['photoFit'],
  miniatures: [],
  record_detail: [],
};

// T2209: NESTED format. The allow-list above is top-level only, and the Progress
// bar keeps its look inside one object, `progress`, next to keys that are NOT look:
// `roles` (what counts as done -- WHAT IT COUNTS) and `sort` (bound to the "one bar
// per" field). So the object itself cannot be allow-listed; only the named keys
// inside it travel, and only between two progress bars (see isProgressBar).
// Paste merges them into the TARGET's own `progress`, leaving its roles and sort.
export const NESTED_FMT_KEYS = {
  chart: { progress: ['label', 'thickness', 'legendLayout'] },   // T2211: legendLayout is look
};

/** A chart view in Progress-bar mode (its x / group mean status / "one bar per"). */
export const isProgressBar = (base) => base?.chartType === 'progress';

// Deliberately NOT format, grouped by why — kept as a comment rather than a
// second list, because an allow-list needs no denial to work and a second list
// would be a second thing to keep in step:
//   CONTENT   title, description (+ legacy subtitle / content), titleIcon,
//             descriptionIcon, badges, buttons, columns, alt, exportFilename,
//             userTabs / allTab / defaultTabId / userDropdowns, groupChips
//   DATA      tableId, field, aggregation, multiAgg, where, filters,
//             developerFilter, colOrder, colWidths, colHidden, fieldFormats,
//             quickFilterFields, recordLayoutId, envelope, dateFieldId,
//             stackFieldId, startFieldId, levels, photoFieldId, slot*Fields,
//             x / y / y2 / group, rows, metrics, src, recordSource, pinnedRowId
//   BEHAVIOUR onClick, statJump, the allow* toggles, drillWidthResizable,
//             toolbarConfig, filterPersistence, print / pdf, href,
//             clickToRecords, lockScale
//   ACCESS    ownerOnly, visibleTo, permissions, visibleWhen, and EVERY role
//             gate on an operation, wherever it lives (see the note below)
//
// A NOTE ON ROLE GATES, because an allow-list makes this safe and a deny-list
// would not: `OP_PERM_KEYS` (utils/roles since T1751; ViewRouter before) looks
// like the register of per-operation
// role gates and is NOT — it is the list the runtime gate `applyOpRoleGates`
// walks, so every gate enforced somewhere else is missing from it. Measured
// 2026-08-29 (T1241/T1243): `allowLinkPerms` and `allowUnlinkPerms` are read by
// LinkedViewWidget itself; `onClickPerms` and `statJumpPerms` are deliberately
// outside it because StatTile gates itself; and the PDF gate is not even named
// `*Perms` — the row is `pdfPerms` but the values are written to `pdf.visibleTo`
// / `pdf.ownerOnly` inside the `pdf` object, where router_pdf reads them. A
// deny-list seeded from OP_PERM_KEYS would therefore have let six keys and a
// whole sub-object through, silently. Nothing here has to enumerate them: a key
// absent from the allow-list cannot travel, and an excluded key takes everything
// nested inside it along.

/** Which key is this widget's format vocabulary keyed on? `viewIdx` = the view on the
 *  screen (activeViewIndex, T2613); utils/ stays free of the renderer, so the caller asks. */
export function formatTypeKey(w, viewIdx = 0) {
  const views = Array.isArray(w?.views) ? w.views : null;
  if (views && views.length) return views[viewIdx]?.type ?? w?.type ?? null;
  return w?.type ?? null;
}

/** The object this widget's format lives in: that view's typeConfig, else the flat config. */
export function formatBase(w, viewIdx = 0) {
  const views = Array.isArray(w?.views) ? w.views : null;
  if (views && views.length) return views[viewIdx]?.typeConfig ?? {};
  return w?.config ?? {};
}

/** COPY side: the allow-listed keys this widget actually carries. */
export function pickWidgetFormat(base = {}, typeKey = null) {
  const out = {};
  for (const k of UNIVERSAL_FMT_KEYS) if (k in base) out[k] = base[k];
  for (const k of (TYPE_FMT_KEYS[typeKey] || [])) if (k in base) out[k] = base[k];
  // T2209: nested keys, progress bar only. Every named key is recorded, a missing
  // one as undefined, so paste PAINTS (a source on the default label resets the target).
  if (isProgressBar(base)) {
    for (const [obj, keys] of Object.entries(NESTED_FMT_KEYS[typeKey] || {})) {
      const from = base[obj] && typeof base[obj] === 'object' ? base[obj] : {};
      out[obj] = Object.fromEntries(keys.map((k) => [k, from[k]]));
    }
  }
  return out;
}

/** PASTE side: what to write onto a target of `targetTypeKey`.
 *
 * Every allow-listed key is assigned, INCLUDING the ones the source lacks —
 * they come back `undefined`, which the config writers spread in and JSON drops,
 * so the target ends up looking like the source instead of merely gaining its
 * decorations. That is the difference between painting and merging: before
 * T1246 a paste could only add, so copying a plain tile onto a decorated one
 * left the decoration in place and "paste format" was not symmetric.
 *
 * Type-specific keys are applied only when source and target share a type, the
 * same guard fieldFormat.js uses for field-type groups: pasting a calendar's
 * event size onto a kanban would be writing a key nothing there reads.
 */
export function applyableWidgetFormat(fmt = {}, srcTypeKey = null, targetTypeKey = null, targetBase = null) {
  const out = {};
  for (const k of UNIVERSAL_FMT_KEYS) out[k] = fmt[k];
  if (srcTypeKey && srcTypeKey === targetTypeKey) {
    for (const k of (TYPE_FMT_KEYS[srcTypeKey] || [])) out[k] = fmt[k];
    // T2209: a Progress bar and a plain chart are two different data models behind
    // the same view type (x / group mean status vs. axis), so `chartType` never
    // crosses between them -- it would turn a chart into a bar with no status field.
    // The nested progress keys travel only bar -> bar, merged into the target's own
    // `progress` so its roles and bar order stay. Needs `targetBase`; without it
    // (older callers) nothing nested is written.
    if (targetBase) {
      const srcBar = fmt.chartType === 'progress';
      const tgtBar = isProgressBar(targetBase);
      if (srcBar !== tgtBar) delete out.chartType;
      if (srcBar && tgtBar) {
        for (const obj of Object.keys(NESTED_FMT_KEYS[srcTypeKey] || {})) {
          if (fmt[obj]) out[obj] = { ...(targetBase[obj] || {}), ...fmt[obj] };
        }
      }
    }
  }
  return out;
}
