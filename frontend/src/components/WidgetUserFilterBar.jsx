// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * WidgetUserFilterBar.jsx (T1474)
 *
 * The user-filter bar as five widgets render it -- Scheduler, Matrix, Tree,
 * RouteMap and Timer -- wrapper included, byte-identical in all five.
 *
 * The wrapper is the part worth having in one place. The bar renders only when
 * there is something to show AND that something is enabled, and the condition
 * is easy to get subtly wrong in a sixth copy: `length > 0` on the VISIBLE list
 * (a tab the viewer's role cannot see must not open the bar), and `!== false`
 * rather than a truthiness test on the enabled flags (absent means enabled --
 * an older config has neither key). Rendering an empty bordered strip above a
 * board is the visible failure; the invisible one is a bar that never appears
 * because a widget tested the raw list instead of the visible one.
 *
 * Deliberately NOT covering the other six call sites. Pivot, Chart, Gallery,
 * Kanban, Calendar and SectionHeader each render this bar differently -- five
 * more spellings between them -- and folding those in would be a behaviour
 * change dressed as a merge. They stay as they are until somebody measures
 * what the differences actually do.
 */
import UserFilterBar from './UserFilterBar';

export default function WidgetUserFilterBar({
  visibleUserTabs, visibleUserDropdowns, userTabsEnabled, userDropdownsEnabled,
  allTab, onReorderTabs, onReorderDropdowns,
  activeTabId, setActiveTabId, dropdownValues, setDropdownValues,
  defaultDropValues, fieldOptions, tableId, pageId, wid,
  // T1536: the viewer's own saved sets, or null when the designer left the
  // feature off for this widget. Default null keeps every existing caller
  // byte-identical.
  saved = null,
  tabCounts = null, showTabCounts = false, hideEmptyTabs = false,   // T2252
  dropdownExtra = null,   // T2271 round 2: the widget's own chip in the dropdown strip
}) {
  // T1536: the bar must also open for a widget whose ONLY user filters are the
  // viewer's own -- otherwise switching the feature on changes nothing visible
  // until the designer also defines a shared tab, which reads as "it is broken".
  const show = (visibleUserTabs.length > 0 && userTabsEnabled !== false)
            || (visibleUserDropdowns.length > 0 && userDropdownsEnabled !== false)
            || !!dropdownExtra   // T2271 round 2: a widget's own chip alone opens the bar too
            || !!saved;
  if (!show) return null;
  return (
    <div className="px-1 border-b border-line shrink-0">
      <UserFilterBar
        userTabs={visibleUserTabs} allTab={allTab} userDropdowns={visibleUserDropdowns}
        userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled}
        onReorderUserTabs={onReorderTabs} onReorderUserDropdowns={onReorderDropdowns}
        activeTabId={activeTabId} setActiveTabId={setActiveTabId}
        dropdownValues={dropdownValues} setDropdownValues={setDropdownValues}
        defaultDropValues={defaultDropValues} fieldOptions={fieldOptions}
        tableId={tableId} optionsCtx={{ pageId, widgetId: wid }}
        saved={saved} tabCounts={tabCounts} showTabCounts={showTabCounts} hideEmptyTabs={hideEmptyTabs}
        dropdownExtra={dropdownExtra} />
    </div>
  );
}
