// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/LinkedDimensionFilter.jsx
// T1109 -- the ONE control for "this dimension groups by a linked record, put
// conditions on the LINKED table".
//
// The pivot grew this twice (PivotDisplayCfg rows axis, T1095; PivotGroupingCfg
// group axis, T1031 S10) as two hand-written copies of the same <F> +
// FilterControl + helptext, and the chart -- where the maintainer actually hit the wall
// (2026-08-22: a chart of hours per employee that cannot say "only the people I
// book time for") -- had none. Copy three and four were about to be written, so
// the control became a component instead. Backend twin: link_dim_filter_sql in
// backend/link_dim_filter.py; the two are meant to be changed together.
//
// Renders NOTHING when the dimension is not a link, so a call site can drop it
// in unconditionally rather than repeating the `linkTid != null &&` guard.
//
// The hint is not decoration. The filter narrows the SHARED where clause, so a
// source row whose linked record fails the conditions leaves the aggregation
// entirely -- axis, subtotals and grand totals move together. A designer who
// reads it as "hide these categories" will misread the totals.
// T1112 revisits the T1109 decision that "every caller says it in that caller's
// own vocabulary": the VOCABULARY was worth keeping, the four hand-written
// copies were not. The fact now lives once in help/registry.js under
// pivot.linkDimFilter and takes the caller's word for its surface (axis /
// matrix / chart) as a param -- shared source, caller's vocabulary, no drift.
import FilterControl from "../FilterControl";
import { F } from "./PanelPrimitives";
import { HelpTip } from "../../help/HelpText";

/**
 * The target table of a link field, or null when the field is not a link.
 * Kept here so call sites stop re-deriving `f.link_row_table_id ?? null` --
 * that expression is the trigger for rendering this control, so it belongs
 * next to it.
 * @param {{link_row_table_id?: number|null}|null|undefined} field
 */
export function linkTargetOf(field) {
  return field ? (field.link_row_table_id ?? null) : null;
}

/**
 * @param {number|null} linkTableId  target table; null renders nothing
 * @param {object|null} value        serialized filter tree (FilterControl shape)
 * @param {(tree:object|null)=>void} onChange
 * @param {string} label             field label ("Filter linked records")
 * @param {string} surface           the caller's word for what the filter trims
 *                                   ("axis", "matrix", "chart") -- flows into
 *                                   the registry entry, which owns the wording
 * @param {string} helpId            T1376: which registry entry explains it.
 *   The default one is about an AGGREGATION -- "a source row whose linked record
 *   fails the conditions leaves the aggregation entirely" -- which is true for
 *   the chart and the pivot and simply false for a caller that filters the
 *   CHOICES in a picker (the timer): nothing is aggregated there and no total
 *   moves. The control is still the right one to reuse -- same tree, same
 *   backend twin -- so what varies is the sentence, not the widget.
 */
export default function LinkedDimensionFilter({
  linkTableId, value, onChange, label = "Filter linked records", surface,
  helpId = "pivot.linkDimFilter",
}) {
  if (linkTableId == null) return null;
  return (
    <F label={<>{label}<HelpTip id={helpId} params={{ surface }} /></>}>
      {/* T1468: the host already names this section (the <F> label above, with its
          help icon), and FilterControl's own toolbar printed a SECOND uppercase
          heading right underneath it -- two titles in the same typography read as
          two different sections, and Timer's Data tab is the longest of the new
          widgets already. The toolbar itself STAYS: hiding it (showToolbar={false},
          the shape AlertBoard's config uses) would take copy / paste / clear away
          with the duplicate word, which is a capability, not a decoration. An empty
          toolbarLabel leaves the buttons and drops the repetition. */}
      <FilterControl tableId={linkTableId} value={value || undefined} onChange={onChange} toolbarLabel="" />
    </F>
  );
}
