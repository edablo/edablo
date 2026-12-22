// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pdfConfig.js
// ONE shape for "how does this thing export to PDF", read the same way wherever
// an export can be configured (T755 S1).
//
// Three places grew their own vocabulary for the same four-to-six settings:
//   view / page     allowPdf, pdfOrientation, pdfColors, pdfTitle, pdfFilename
//   section header  pdf { enabled, header, orientation, colors }      (T741)
//   record toolbar  toolbarConfig { showPdf, pdfOrientation, pdfColors }  (T751)
// Three names for the same flag (allowPdf / pdf.enabled / showPdf) is how the
// three drifted apart in the first place -- the section never got a file name,
// the record toolbar never got a title, and each inspector had to be edited
// separately to change anything.
//
// The canon is PDF_SHAPE below. This module only READS: every surface resolves
// its settings through the reader for its scope, so the app has a single
// vocabulary while the stored configs still look exactly as they do today.
// Writing the canonical object (and migrating what is on disk) is S2 and S4 --
// keeping the read side and the write side apart is what makes this slice
// invisible to the user and safe to ship on its own.
//
// T755 S4: the legacy mappings below STAY after the migration, on purpose. Live
// and draft configs are canonical once backend/scripts/migrate_pdf_config.py has
// run, but version snapshots and undo history keep their original shape by
// design -- restoring an old page version must bring its export settings back
// with it rather than silently resetting them to defaults. Twelve lines of
// legacy mapping is a cheap price for that; drop them only if snapshots are ever
// migrated too (--include-versions).
//
// Inheritance is expressed by EMPTY, never by a magic value: an empty title or
// file name means "inherit" (the view's name, the section's name, the record's
// name), which is the rule the PDF routes already follow server-side.

import { CODE_KINDS } from './codeColumn';
import { LABEL_DEFAULTS, DEFAULT_KIND } from './labelSheet';

export const PDF_DEFAULTS = {
  enabled: false,        // opt-in for sections and the record toolbar; a PAGE
                         // defaults to ON instead (see pdfFromView)
  orientation: 'auto',   // 'auto' | 'portrait' | 'landscape'
  colors: true,          // reflect on-screen colours; default ON
  header: null,          // record scope only. null = server default (T315)
  title: '',             // '' = inherit (view / section / record name)
  filename: '',          // '' = inherit (title + date)
  // T824: who sees the export BUTTON. The very same {visibleTo, ownerOnly}
  // perms keys every widget/section gate speaks (T238/T244), so the RESOLVED
  // config can be handed to canSeeByPerms as-is at the render sites.
  // [] = everyone (so every config stored before T824 keeps its behaviour);
  // owner always sees regardless.
  visibleTo: [],
  ownerOnly: false,
};

const ORIENTATIONS = new Set(['auto', 'portrait', 'landscape']);

// T2055 (the maintainer 2026-10-26): what the widget's print BUTTON does is the
// DESIGNER's choice, stored under pdf.labels -- superseding T1530's "choose at
// print time, never saved". enabled:false (the default, so every table saved
// before this key existed) = one click straight to the PDF preview, no popover;
// true = the label popover, opened PREFILLED from this preset (the reader may
// still change it for one print). Deliberately NOT a key of PDF_DEFAULTS: those
// mirror the backend key for key (test_section_defaults_parity.py) and apply to
// every scope, while `labels` exists at WIDGET scope only (pdfFromWidget).
// The dimension defaults are utils/labelSheet's, pinned to backend/pdf_labels.
//
// Resolved whole, so `{...pdfFromWidget(c), ...patch}` write sites carry it
// through untouched. Unknown symbology / non-numbers fall back to the defaults
// -- the server clamps dimensions anyway (pdf_labels).
function resolveLabels(raw) {
  const l = (raw && typeof raw === 'object') ? raw : {};
  const n = (v, d) => (Number.isFinite(Number(v)) && v !== '' && v !== null ? Number(v) : d);
  return {
    enabled: l.enabled === true,
    codeFieldId: typeof l.codeFieldId === 'string' ? l.codeFieldId : (l.codeFieldId != null ? String(l.codeFieldId) : ''),
    // The column's name at the time the designer picked it -- shown in the
    // popover only when the column is not on screen. Never used to resolve.
    codeFieldLabel: typeof l.codeFieldLabel === 'string' ? l.codeFieldLabel : '',
    kind: CODE_KINDS.includes(l.kind) ? l.kind : DEFAULT_KIND,
    cols: n(l.cols, LABEL_DEFAULTS.cols),
    wMm: n(l.wMm, LABEL_DEFAULTS.wMm),
    hMm: n(l.hMm, LABEL_DEFAULTS.hMm),
    showText: l.showText !== false,
  };
}

// The one place that decides what a raw value MEANS. `canon` is the new-shape
// object when a surface already carries one; `legacy` maps that surface's old
// flat keys onto the canonical names. Canon wins key by key, so a half-migrated
// config resolves without either side having to be complete.
function resolve(canon, legacy, opts) {
  const c = (canon && typeof canon === 'object') ? canon : {};
  const l = (legacy && typeof legacy === 'object') ? legacy : {};
  const pick = (key) => (c[key] !== undefined ? c[key] : l[key]);
  const defaultEnabled = opts?.defaultEnabled === true;

  const enabled = pick('enabled');
  const orientation = pick('orientation');
  const colors = pick('colors');
  const header = pick('header');
  const title = pick('title');
  const filename = pick('filename');
  const visibleTo = pick('visibleTo');
  const ownerOnly = pick('ownerOnly');

  return {
    // The DEFAULT differs by surface and that difference is deliberate: a page
    // exports unless the designer turns it off (allowPdf !== false), while a
    // section and the record toolbar are opt-in. Only the default varies -- an
    // explicit true/false always means what it says.
    enabled: (enabled === undefined || enabled === null) ? defaultEnabled : enabled !== false,
    orientation: ORIENTATIONS.has(orientation) ? orientation : PDF_DEFAULTS.orientation,
    // Default ON: only an explicit false turns colours off.
    colors: colors !== false,
    // Tri-state and deliberately NOT coerced to a boolean -- null means "let the
    // server decide" (header above a whole record, none for a single section).
    header: (header === undefined || header === null) ? null : !!header,
    title: typeof title === 'string' ? title : '',
    filename: typeof filename === 'string' ? filename : '',
    // T824: resolved here so every write site that spreads the resolved object
    // back into the config (`{...pdfCfg, ...patch}`) persists the gate
    // canonically. Strings only -- a malformed entry must not become a gate
    // nobody can pass.
    visibleTo: Array.isArray(visibleTo) ? visibleTo.filter(r => typeof r === 'string') : [],
    ownerOnly: ownerOnly === true,
  };
}

// A page/view config: `pdf` once S2 lands, the flat pdf* keys until then.
// Default ON -- a page has always exported unless the designer said otherwise.
export function pdfFromView(view) {
  const v = view || {};
  return resolve(v.pdf, {
    enabled: v.allowPdf,
    orientation: v.pdfOrientation,
    colors: v.pdfColors,
    title: v.pdfTitle,
    filename: v.pdfFilename,
  }, { defaultEnabled: true });
}

// A section header config (T741). Already close to the canon -- it simply has no
// title/filename yet, which is exactly what S3 adds.
export function pdfFromSection(header) {
  return resolve(header?.pdf, {});
}

// A record layout's toolbarConfig (T751). `showPdf` is the same flag under a
// third name; the record toolbar always prints the whole record, so its header
// is on by default rather than left to the server's per-scope guess.
//
// T782: `showPrint` joins the legacy map. It used to gate a SEPARATE printer icon
// (PrintButton), which is now gone -- the export button is the print button. Both
// flags are opt-in and default to false, so without this a layout whose designer
// had turned Print on but never touched PDF would come back with NO export icon at
// all: the feature would look deleted rather than merged. Canon still wins key by
// key, so an explicit `pdf.enabled:false` keeps the button hidden.
export function pdfFromToolbar(toolbarConfig) {
  const tb = toolbarConfig || {};
  const cfg = resolve(tb.pdf, {
    enabled: tb.showPdf !== undefined ? tb.showPdf : (tb.showPrint === true ? true : undefined),
    orientation: tb.pdfOrientation,
    colors: tb.pdfColors,
    title: tb.pdfTitle,
    filename: tb.pdfFilename,
  });
  return { ...cfg, header: cfg.header === null ? true : cfg.header };
}

// T839: a single WIDGET's own export settings -- the fourth scope, and the first
// one with no legacy vocabulary to map, because it never had a flat pdf* key to
// begin with. Opt-in like a section: a table that shares its section with other
// widgets should not start exporting itself alone until the designer says so.
//
// `cfg` is the widget's flat/view config (viewToFlat output on the client, the
// active view's typeConfig on the server) -- the same object every other
// per-widget setting is read from, so the settings travel with the VIEW, and two
// views of one widget can export differently.
export function pdfFromWidget(cfg) {
  // T2055: `labels` only at widget scope -- a page, a section and the record
  // toolbar print layouts, not rows, so they have no button mode to choose.
  return { ...resolve(cfg?.pdf, {}), labels: resolveLabels(cfg?.pdf?.labels) };
}

// T2055: the shape LabelSheetPopover's form and labelsForPrint() speak, built
// from the designer's preset -- the popover opens on this, not on blanks.
export function labelFormFromPreset(labels) {
  const l = resolveLabels(labels);
  return {
    mode: l.codeFieldId ? 'labels' : 'table',
    codeFieldId: l.codeFieldId, kind: l.kind,
    cols: l.cols, wMm: l.wMm, hMm: l.hMm, showText: l.showText,
    gapMm: LABEL_DEFAULTS.gapMm, marginMm: LABEL_DEFAULTS.marginMm,
  };
}
