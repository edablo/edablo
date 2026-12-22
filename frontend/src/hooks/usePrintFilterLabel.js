// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * usePrintFilterLabel.js (T1755)
 *
 * "Tell the printout WHAT the user narrowed it to" -- the T743/T1142 rule, as one
 * effect instead of two copies.
 *
 * The rows on paper were always right (effectiveFilters travels in the print
 * state), but a "Braki" tab over a quiet month prints exactly like an unfiltered
 * calendar with nothing in it, and the reader cannot tell "no gaps" from "nothing
 * printed". So the widget registers a short human LABEL; the renderer puts it
 * under the heading as one grey line. `userFilterLabel` returns '' when nothing
 * narrows the data, so an unfiltered printout stays clean.
 *
 * TableGrid and the SectionHeader had this as the same nine lines apiece -- same
 * builder, same registry, same four inputs -- and differed only in a guard and in
 * one extra dependency. Both are parameters here (`enabled`, `extraKey`) rather
 * than a reason to keep two copies: the next surface that prints a curated filter
 * would otherwise copy whichever of the two it happened to find.
 *
 * `registerPrintContext` returns its own unregister, so the effect returns it
 * straight through -- and returns undefined when disabled, which is an effect
 * with no cleanup rather than a cleanup that does nothing.
 */
import { useEffect } from 'react';

import { registerPrintContext } from '../state/printRegistry';
import { userFilterLabel } from '../utils/userFilterLabel';

export default function usePrintFilterLabel({
  widgetId,
  userTabs, activeTabId, userDropdowns, dropdownValues,
  // The SectionHeader registers only while it actually cascades its filters to
  // the widgets below; a section that governs nothing has nothing to say on paper.
  enabled = true,
  // A caller whose inputs are rebuilt objects passes a stable KEY for them (the
  // section passes JSON.stringify(dropdownConditions)). Null for callers whose
  // four inputs are stable by identity.
  extraKey = null,
}) {
  useEffect(() => {
    if (!enabled || !widgetId) return undefined;
    return registerPrintContext(widgetId, () => userFilterLabel({
      userTabs, activeTabId, userDropdowns, dropdownValues,
    }));
  }, [enabled, widgetId, activeTabId, userTabs, userDropdowns, dropdownValues, extraKey]);
}
