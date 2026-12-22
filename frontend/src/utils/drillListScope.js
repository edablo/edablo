// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/drillListScope.js
// T1128 S3: one `listTable` blob, N source tabs.
//
// A multi-source stat tile drills into a DIFFERENT table per tab, but its drill
// list config was stored as a single object applied to every tab. Column ids,
// colour rules and filter conditions are keyed to one table's fields, so config
// written against source A landed on source B -- where it mostly fell through to
// defaults rather than showing wrong data. That is the worse failure: the list
// looks unconfigured instead of misconfigured, so nobody files a bug, they just
// set it up again and watch it come undone on the next tab.
//
// The split is not a new taxonomy. `TABLE_SCOPED_KEYS` already names every key
// whose meaning dies with the table it was written against -- it is what clears
// a widget's config when its tableId changes -- so this module reuses it rather
// than inventing a second, drifting list. `filters` joins it here: it lives
// outside that constant because the envelope clears it on its own path
// (WidgetConfigPanel.applyChange), but its conditions are field-keyed all the
// same, and T1128 S2 has just made the drill's own filters a thing that exists.
//
// Everything else -- row height, lead column, grid lines, export -- describes
// how the list LOOKS, not which fields it points at, so it stays shared across
// tabs. Setting XS rows on one tab and getting XL on the next would be its own
// small betrayal.
//
// Shape:
//   listTable = { rowHeight, showLeadCol, ...,          // shared presentation
//                 bySource: { [sourceKey]: { columns, colOrder, filters, ... } } }
//
// LEGACY, and why there is no migration script. Pre-T1128 blobs hold their
// table-scoped keys at the top level. On read those keys answer for the FIRST
// source only (the one they were almost certainly written against); every other
// tab starts clean instead of inheriting a stranger's columns. On the first
// write in multi mode they are moved into `bySource` and dropped from the top
// level, so the file heals itself the moment anyone touches it and no batch job
// has to walk every tenant's configs. A survey of all tenants and both
// namespaces at implementation time found 99 stat widgets and ZERO using
// multiAgg, so this path exists for correctness rather than for a known caller.
import { TABLE_SCOPED_KEYS } from '../components/widgetConfig/envelopeMachinery';

const SCOPED = new Set([...TABLE_SCOPED_KEYS, 'filters']);

const pick = (obj, want) => {
  const out = {};
  for (const [k, v] of Object.entries(obj || {})) {
    if (k === 'bySource') continue;
    if (SCOPED.has(k) === want) out[k] = v;
  }
  return out;
};

/** Keys that describe the list's look; shared by every source tab. */
export const sharedPart = (lt) => pick(lt, false);
/** Keys keyed to one table's fields; per source tab. */
export const scopedPart = (lt) => pick(lt, true);

/**
 * The flat listTable the drill should RENDER and edit for the active tab.
 * Single-source drills (and chart drills) are unchanged: they get their blob
 * back, minus the bySource bookkeeping they never had.
 */
export function readDrillScope(listTable, { isMulti, activeTab, firstKey } = {}) {
  const lt = listTable ?? {};
  if (!isMulti) return { ...sharedPart(lt), ...scopedPart(lt) };
  const saved = lt.bySource?.[activeTab];
  // No entry yet: the legacy top-level keys speak for the first tab only.
  const scoped = saved ?? (activeTab && activeTab === firstKey ? scopedPart(lt) : {});
  return { ...sharedPart(lt), ...scoped };
}

/**
 * Fold an edited flat listTable back into the stored shape. Returns the FULL
 * object, because that is the contract onPatchLinkedTable expects.
 */
export function writeDrillScope(listTable, next, { isMulti, activeTab, firstKey } = {}) {
  const lt = listTable ?? {};
  const flat = next ?? {};
  if (!isMulti) {
    const out = { ...sharedPart(flat), ...scopedPart(flat) };
    if (lt.bySource) out.bySource = lt.bySource;   // never drop a sibling's config
    return out;
  }
  const bySource = { ...(lt.bySource ?? {}) };
  // Heal the legacy blob on the way past: its scoped keys belong to the first
  // tab, and only if that tab has not been written since.
  if (firstKey && !(firstKey in bySource)) {
    const legacy = scopedPart(lt);
    if (Object.keys(legacy).length) bySource[firstKey] = legacy;
  }
  bySource[activeTab] = scopedPart(flat);
  return { ...sharedPart(flat), bySource };
}
