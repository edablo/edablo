// SPDX-License-Identifier: AGPL-3.0-or-later
import { startNumberFormat } from './utils/numberLocale';

// Accent color: resolves to runtime CSS vars set per-tenant by state/accentTheme
// from the chosen sidebar colour. Inline style={{color: ACCENT}} etc. stay put and
// become tenant-reactive for free; hex fallbacks live in index.css (:root/html.dark)
// so pre-JS / login render is still brand orange.
export const ACCENT       = 'var(--accent)';        // was #f47c20
export const ACCENT_LIGHT = 'var(--accent-bg)';     // was #fde8c0

// T1488: THE LAYER SCALE. Layer order is a global relation -- panel below modal
// below dialog below inspector below toast -- and until now it lived only in
// people's heads and in KL-021, which describes the ladder in prose while the
// code carried none of it. Measured 2026-09-07 before writing this: 50 distinct
// z-index values across 120 files, 1 to 100000, including the ladders 9000/9001,
// 9990/9991/9998/9999 and 10000/10001/10010/10200/10300. Nobody picked those
// against a scale; each author read a neighbour and added one.
//
// The NUMBERS below are the ones already in the code, not new ones. Each name
// was taken from what actually sits at that value today, so adopting a name
// never moves anything:
//   panel     GlobalSearch, BacklogPanel, SidebarSetupModal, MultiSelectToolbar
//   modal     WebhookManagerModal, TableDeleteModal, ThemePicker, FieldDependencies
//   overlay   RawDataOverlays, SchemaSaveIndicator, UpdateToast
//   popover   SmartPortal's default, DbOfflineOverlay, ViewAsMenu, drag ghosts
//   dialog    ActionButton, BulkEditModal, SelectOptionsManager, LinkFilterModal
//             -- i.e. a dialog opened FROM a modal, which is why it outranks one
//   inspector the style inspector, which must sit above what it is styling (KL-021)
//   toast     Toast, WidgetPickerPanel
//   skiplink  the skip-to-content link in Layout.jsx: above absolutely everything,
//             and only while focused, or it would cover the app for a keyboard user
//
// Gaps between the steps are deliberate -- a component that genuinely needs to
// sit just above its own layer can use Z.modal + 1 without inventing a rung.
export const Z = {
  panel:     1000,
  modal:     9000,
  overlay:   9600,
  popover:   9999,
  dialog:   10000,
  inspector:10400,
  // T1600: three tiers the scale was missing, each answering the only question
  // that decides an order -- WHAT CAN BE ON SCREEN AT THE SAME TIME.
  //
  // dropTarget / drag: a drag paints two things at once, and their order is not
  // a preference -- the ghost you are carrying rides ABOVE the outline of where
  // it will land, or you cannot see what you are holding. Both were nameless and
  // disagreed: one ghost sat at 9998 (UNDER every dialog) and another at 10000.
  dropTarget:10500,
  drag:      10600,
  // alert: an app-level failure message, above every dialog it just froze and
  // below the toast. Both offline overlays sat at 9999, so "Reconnecting... your
  // work is safe" rendered UNDER the bulk-edit modal that had stopped
  // responding -- and the deeper the user was in their work, the higher the open
  // dialog and the surer the message was hidden.
  alert:     50000,
  toast:    99999,
  skiplink:100000,
};

// Designer-tier blue: distinguishes DESIGNER powers (Designer mode pill + interface
// Publish) from the orange DEVELOPER/edit accent. Orange = you are editing / code;
// blue = design & publish. Used by ViewAsMenu + InterfacePublishControls.
export const DESIGNER_BLUE       = '#3b82f6';
export const DESIGNER_BLUE_LIGHT = 'rgba(59,130,246,0.05)';

// Default typeConfig for a new table view — drives Interactions tab ON/OFF defaults
// and (T835) the initial Row height. Keys with explicit values override the
// implicit "falsy = OFF" behaviour. showLeadCol:false / gridLinesV:false /
// allowExport:false all exist for the SAME reason: their Toggle reads
// `!== false` (undefined → ON by default) or Table/index.jsx gives the prop its
// own `= true` default, so getting OFF requires an explicit false here.
// rowHeight:0 (XS/1 line) is the seed AND, since T1389, what "no rowHeight
// saved" resolves to everywhere: tableHelpers.ROW_HEIGHT_DEFAULT / rowHeightPx.
// This paragraph used to say the opposite -- that keyless tables kept resolving
// through separate `?? 1` fallbacks -- which was true, was the bug, and had
// itself drifted (it named two files that no longer held such a fallback).
// A comment describing a disagreement is not documentation of it; the four
// answers now agree, so there is nothing here to warn about.
// T865: whole block reconciled against the maintainer's reference screenshot of the
// Interactions tab (Search/Sort/Filter/Group ON, everything else in USER
// ACTIONS + ROW OPERATIONS OFF, Horizontal lines ON / Vertical lines OFF).
// Only the four keys below actually diverged from that screenshot; every other
// row/toggle it shows OFF was already OFF by implicit default and needed no key.
// T1202: how a fresh table is DRAWN -- one statement, two consumers. Splitting
// this out of DEFAULT_TABLE_TYPECONFIG was not tidying: the LINKED-records widget
// builds its own fallback envelope (LinkedViewWidget.lockedEnvelope) and never saw
// that block at all, so a linked grid arrived with row numbers ON, vertical lines
// ON and 2-line rows -- the exact opposite of a page grid, and every designer had
// to undo it by hand (the maintainer, 2026-08-27). The runtime fallbacks in
// widgets/Table/index.jsx (showLeadCol/gridLinesH/gridLinesV = true) stay as they
// are ON PURPOSE: they answer for widgets saved before any of this existed, and
// flipping them would be a silent repaint of every tenant. So the rule is "a table
// SEEDED from now on looks like this", not "every table looks like this".
//
// Measured before the change, so "new only" is a fact and not a hope: of 82 linked
// widgets across all record layouts, 81 already carry their own envelope and 1 does
// not (table 860, field_11312) -- that one widget is the entire retroactive blast
// radius. Of 197 table widgets in page_configs, 0 are still pre-envelope, so the
// legacy migration path that also reads this block cannot touch anything today.
export const DEFAULT_TABLE_DISPLAY = {
  showLeadCol:            false,
  gridLinesH:             true,  // stated, not merely inherited from the runtime default
  gridLinesV:             false, // T865: Table/index.jsx defaults this true when absent
  rowHeight:              0,     // T835 seed; T1389 made it the default everywhere (tableHelpers.ROW_HEIGHT_DEFAULT)
  autoHeight:             true,  // grow to content; Fixed is the deliberate opt-out
};

export const DEFAULT_TABLE_TYPECONFIG = {
  allowUserSearch:        true,
  allowUserRowHeight:     false,  // T865: was true
  allowUserResizeColumns: false,  // T865: was true
  allowUserSort:          true,
  userFilterButton:       true,
  allowUserGrouping:      true,
  allowExport:            false, // T865: Table/index.jsx defaults this true when absent
  ...DEFAULT_TABLE_DISPLAY,
};

// T877: seed config for a NEW page widget, keyed by widget type -- the page-side
// counterpart of recordDesigner/constants.js `defaultConfig(type)` (record-layout
// widgets) and the sibling of DEFAULT_TABLE_TYPECONFIG above (table views).
// Applied ONLY at creation (usePageEditor's five widget-creation sites), exactly
// like DEFAULT_TABLE_TYPECONFIG is applied only to a freshly seeded envelope:
// already-saved widgets that never stored the key keep resolving through their
// own `?? fallback` (StatTile: `config.frameStyle ?? 'none'`), so nothing that is
// deployed changes look and no migration is needed.
// stat.frameStyle:'border' -- the maintainer 2026-08-06: a bare stat tile reads as loose
// text on the page, so every new one had to be given Frame = Border by hand
// (seed_demo_catering.py already hardcodes 'border' for its demo tiles).
export const DEFAULT_WIDGET_CONFIG = {
  stat: { frameStyle: 'border' },
};

// Fresh (never shared) seed config for `type`; {} for types with no defaults.
// T2505: a stat tile also starts with the number format of the designer's language; it counts
// only where the field has none (effNumberFormat), and "Separator" in the setup replaces it.
export const defaultWidgetConfig = (type) => ({
  ...(DEFAULT_WIDGET_CONFIG[type] ?? {}), ...(type === 'stat' ? startNumberFormat('startSeparator') : {}),
});

// Grid layout constants — used by InterfaceCanvas and WidgetConfigPanel
// ROW_HEIGHT: fixed row unit height - decoupled from column width (COLS=24 sets horizontal grid only)
export const COLS = 24;
export const ROW_HEIGHT = 6;         // T94: half vertical grid step (was 20). Pitch = ROW_HEIGHT+MARGIN[1] = 14px.
                                     // Existing layouts stay pixel-identical: backend read-scaler doubles every
                                     // stored y/h (res-1 -> res-2), so top=(6+8)*2y=28y and h=6*2h+8(2h-1)=28h-8
                                     // match the old 20px-row geometry exactly. Manual bottom-edge drags now snap
                                     // in 14px increments instead of 28px -> 2x finer field/widget height control.
                                     //
                                     // ── TUNING DIAL (safe to change + redeploy, NO refactor, NO data migration) ──
                                     // ROW_HEIGHT is the single global knob for vertical row size. Every consumer
                                     // (the grid, and the height reporters in Table/Calendar/Timeline/Kanban/
                                     // useHeightCap/DisplayTabs) derives its pitch from ROW_HEIGHT + MARGIN[1] --
                                     // no hardcoded px survive (T94 removed them all). Bump this number, redeploy,
                                     // done: it acts as a uniform vertical "zoom". Content-fit widgets (tables,
                                     // lists, fields) recompute their own height; hand-sized widgets render taller/
                                     // shorter proportionally. Nothing crashes, nothing needs re-saving.
                                     //   • px-per-row (visual scale)      = ROW_HEIGHT  -> this free dial.
                                     //   • snap granularity (drag step)   = _gridRes    -> a SEPARATE axis; halving
                                     //     it again would need another scaler pass like T94, NOT a ROW_HEIGHT edit.
                                     // ⚠ Keep 6 for the FIRST deploy: 6 = (20-8)/2 is the only value at which the
                                     //   ×2 read-scaler reproduces the pre-T94 20px layouts pixel-for-pixel. Ship 6
                                     //   first, THEN turn the dial -- once everything is res-2, ROW_HEIGHT is a pure
                                     //   zoom and any value is fine (older layouts just scale, never break).
export const MARGIN = [8, 8];        // [horizontal, vertical] gap between grid items (UNCHANGED by T94)
