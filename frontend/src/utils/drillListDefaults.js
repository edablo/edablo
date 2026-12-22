// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/drillListDefaults.js
// T1023: the defaults the drill list (ListPanel) opens with, in ONE place.
//
// A drill list is the "what is behind this number" surface of a stat tile or a
// chart segment -- something you scan and close, not a workspace. It therefore
// opens denser and quieter than a canvas Table widget: XS rows, no row-number
// column, no vertical grid lines, no Export menu. Horizontal lines stay, because
// they are what keeps a dense list readable row by row.
//
// Every other user action (search / sort / filter / group / row height / resize
// columns / fill handle / summary footer / import) is ALREADY default-off in
// TableWidget, so this object only names the ones whose widget default is on.
//
// Applied BEFORE the saved `listTable` spreads, so it is a default and not a
// rule: anything a designer configured on this drill still wins.
//
// Single source on purpose: the runtime (ListPanel -> TableWidget) and the
// drill's own gear read it from here. A hand-copied `?? 1` in a config panel is
// how a picker ends up highlighting S while the list renders XS.
// T1128: there used to be a THIRD reader -- the stat tile's "List table" nav tab
// -- and it is gone. This file existing at all was the tell: three surfaces over
// one state need a shared constant to stop drifting, whereas two surfaces where
// one IS the thing being configured need only the constant they both open with.
export const DRILL_LIST_DEFAULTS = {
  rowHeight: 0,        // XS -- one line per row
  showLeadCol: false,  // no row-number column
  gridLinesV: false,   // vertical lines off, horizontal (gridLinesH) left on
  allowExport: false,  // no CSV/XLSX menu (TableWidget defaults this one ON)
};
