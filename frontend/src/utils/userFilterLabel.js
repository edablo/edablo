// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/userFilterLabel.js
// T743 / T1142: the ONE way a curated user-filter layer describes itself in
// PLAIN WORDS for the printout's context line ("Braki · Pracownik: Nowak").
//
// Display only -- it never takes part in a query. The rows on paper were always
// filtered correctly; this exists because a narrowed printout is otherwise
// indistinguishable from a complete one over a quiet month, and the reader has
// no way to tell "no gaps" from "nothing printed".
//
// Extracted from TableGrid (T743, where it was the only implementation) when the
// SECTION header gained the same curated layer in T1142. A section filter reaches
// the printed rows through every widget it governs (sectionWhereFor ->
// extraFilters -> effectiveFilters -> the registered print state), so it owed the
// reader the same sentence -- and a second copy of the wording would have drifted
// from the first on the next fix, T774 being exactly such a fix.

// T2275: a choice dropdown prints its option's name
import { isChoiceDrop, choiceLabel } from './choiceDropdown';

/**
 * A filter value rendered for HUMAN eyes. Handles the shapes a user-dropdown
 * value can take: a scalar, a multi-select array, and the option objects some
 * pickers store.
 */
export function filterValueText(v) {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(filterValueText).filter(Boolean).join(', ');
  if (typeof v === 'object') return String(v.label ?? v.value ?? v.name ?? '').trim();
  return String(v).trim();
}

/**
 * One short label for the ACTIVE narrowing of a curated user-filter layer.
 * Empty string when nothing narrows the data, so an unfiltered printout stays
 * clean (the renderer omits the line entirely).
 */
export function userFilterLabel({
  userTabs = [],
  activeTabId = null,
  userDropdowns = [],
  dropdownValues = {},
} = {}) {
  const bits = [];
  const tabs = Array.isArray(userTabs) ? userTabs : [];
  const tab = tabs.find((t) => String(t?.id) === String(activeTabId));
  // The first tab is the widget's normal state -- naming it would be noise.
  if (tab && (tab.label || '').trim() && String(tab.id) !== String(tabs[0]?.id)) {
    bits.push(String(tab.label).trim());
  }
  (Array.isArray(userDropdowns) ? userDropdowns : []).forEach((d) => {
    // T774: the stored value is the {condition, value, disabled} wrapper that
    // dropdownsToConditions consumes -- NOT a bare scalar. Stringifying the
    // wrapper printed "[object Object]" under every heading. A disabled dropdown
    // narrows nothing, so it stays off the line entirely.
    const cur = (dropdownValues || {})[d?.id];
    if (!cur || typeof cur !== 'object' || cur.disabled) return;
    const noVal = ['empty', 'not_empty'].includes(cur.condition);
    const val = isChoiceDrop(d) ? choiceLabel(d, cur.value)   // T2275: the option's name, not its id
      : noVal
      ? (cur.condition === 'empty' ? '(empty)' : '(not empty)')
      : filterValueText(cur.value);
    if (!val) return;
    bits.push(((d?.label || '').trim() ? d.label.trim() + ': ' : '') + val);
  });
  return bits.join(' \u00b7 ');
}
