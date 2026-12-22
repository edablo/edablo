// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UserFilterBar.jsx
// Curated user-filter header: composes the existing UserDropdownBar + UserTabsBar
// primitives, driven by useUserFilters state. This is the reuse surface for view
// renderers that do NOT mount TableToolbar (kanban/gallery/calendar, T88 S1-S3) and
// it faithfully reproduces TableToolbar's placement so every view's filter header
// looks identical to the table:
//   - a SEPARATE dropdown row (with its own chrome, from UserDropdownBar non-inline)
//     ONLY when dropdowns AND tabs are both active (mirrors
//     TableToolbar.hasSeparateDropdownRow);
//   - a MAIN row carrying the tabs (or inline dropdowns when dropdowns-only) on the
//     left and the renderer's own icon controls (`rightSlot`) on the right (ml-auto).
// No new filter UI; only layout glue. Table + List still render the same two bars
// through TableToolbar directly -- this wrapper is for the other view types.
//
// Props mirror what useUserFilters returns + the renderer's own fieldOptions
// (option lists for picker dropdowns), tableId (link-row option fetch) and
// `rightSlot` (the renderer's per-user icon buttons, placed on the main row ml-auto).
// `layout`:
//   'stacked' (default) -> table-faithful header described above. The main row is
//                ALWAYS rendered when `rightSlot` is present, so the renderer's icon
//                controls stay visible even with no user tabs/dropdowns configured.
//   'inline'  -> legacy: dropdowns + tabs (+ rightSlot) share one bare horizontal
//                row (no chrome). Kept for API stability; not used by any renderer.

import { useState } from 'react';

import UserDropdownBar from './UserDropdownBar';
import UserTabsBar from './UserTabsBar';
import { useTranslation } from 'react-i18next';
import { BookmarkPlus } from 'lucide-react';

import { withAllTab } from '../utils/userTabs';
import { decorateTabs } from '../utils/tabCounts';   // T2252

export default function UserFilterBar({
  userTabs = [],
  userDropdowns = [],
  allTab = null,
  // T1015: Designer-only in-place reorder. Null (the default) = read-only bars,
  // so every Live render stays exactly what it was. Gate + write live in
  // hooks/useUserFilterReorder; this component only forwards.
  onReorderUserTabs = null,
  onReorderUserDropdowns = null,
  userTabsEnabled = true,
  userDropdownsEnabled = true,
  activeTabId,
  setActiveTabId,
  dropdownValues = {},
  setDropdownValues,
  defaultDropValues = {},
  fieldOptions = {},
  tableId = null,
  optionsCtx = null,   // T868: {pageId,widgetId} -> per-dropdown designer options filter
  layout = 'stacked',
  rightSlot = null,
  className = '',
  // T1536: the viewer's OWN saved sets, as a SECOND tab group after the
  // designer's. Additive with empty defaults, so the eleven existing call sites
  // render byte-identically. Deliberately a separate prop and not merged into
  // `userTabs`: that array is the designer's configuration and `onReorderUserTabs`
  // WRITES IT BACK, so one personal entry mixed in would be saved into everyone's
  // config the first time somebody dragged a tab.
  //   { myTabs, save(name, payload), currentFilters, currentDropdowns }  -- or null when the
  // designer has not switched the feature on for this widget.
  saved = null,
  // T2252: row counts on the designer's tabs (null = not answered yet).
  tabCounts = null, showTabCounts = false, hideEmptyTabs = false,
  // T2271 round 2: a widget's own chip in the dropdown strip (UserDropdownBar `extra`).
  dropdownExtra = null,
}) {
  const { t } = useTranslation('common');

  // T1536: everything the early return reads is computed ABOVE it, and the hook
  // above that. Both matter and neither is style: a name read before its `const`
  // throws at render (this shipped for exactly one gate run), and a useState
  // BELOW a conditional return changes the hook order between renders, which is
  // the failure React reports as somebody else's bug three components away.
  const [naming, setNaming] = useState(null);   // null = closed, '' = open and empty
  const myTabs = saved?.myTabs || [];
  const showMine = myTabs.length > 0;

  const showDropdowns = (userDropdownsEnabled !== false && (userDropdowns?.length > 0)) || !!dropdownExtra;
  const showTabs      = userTabsEnabled !== false && (userTabs?.length > 0);
  if (!showDropdowns && !showTabs && !rightSlot && !showMine && !saved) return null;
  // No `onReorder`: the order of a personal list is not a designer decision, and
  // wiring the designer's reorder handler here would write personal entries into
  // the shared config -- see the prop comment above.
  const mineEl = showMine ? (
    <UserTabsBar
      inline
      tabs={myTabs}
      activeTabId={activeTabId}
      onSelect={setActiveTabId}
    />
  ) : null;

  // The control is what makes the feature discoverable at all -- without it a
  // viewer has no way to learn it exists. It appears only when `saved` is passed,
  // which happens only when the designer switched the row on for this widget.
  //
  // Naming happens INLINE rather than in a dialog: the thing being named is the
  // filter state currently on screen, and a modal covers the very thing the
  // viewer is deciding a name for.
  const commitSave = () => {
    const name = String(naming ?? '').trim();
    if (name) saved.save(name, { filters: saved.currentFilters || null, dropdowns: saved.currentDropdowns });   // T2517
    setNaming(null);
  };
  const saveEl = !saved ? null : (naming === null ? (
    <button type="button" onClick={() => setNaming('')} title="Save these filters as mine"
      className="inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs text-fg-muted hover:bg-surface-2 shrink-0">
      <BookmarkPlus size={14} />
    </button>
  ) : (
    <input
      autoFocus
      value={naming}
      placeholder="Name this filter set"
      onChange={(e) => setNaming(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') commitSave();
        // Escape closes without saving -- every picker in this panel does both
        // Escape and click-away, and a naming field that can only be finished is
        // a trap (INSTRUKCJA, zasada 16).
        if (e.key === 'Escape') setNaming(null);
      }}
      onBlur={() => setNaming(null)}
      className="h-7 px-2 rounded-lg border border-line bg-surface text-xs w-44 shrink-0"
    />
  ));

  const tabsEl = showTabs ? (
    <UserTabsBar
      inline
      tabs={decorateTabs(withAllTab(userTabs, allTab, t('all')), tabCounts,
        { show: showTabCounts, hideEmpty: hideEmptyTabs, activeTabId })}
      activeTabId={activeTabId}
      onSelect={setActiveTabId}
      onReorder={onReorderUserTabs}
    />
  ) : null;

  const inlineDropdownEl = showDropdowns ? (
    <UserDropdownBar
      inline
      dropdowns={userDropdownsEnabled !== false ? userDropdowns : []}
      values={dropdownValues}
      defaults={defaultDropValues}
      onChange={setDropdownValues}
      fieldOptions={fieldOptions}
      tableId={tableId}
      optionsCtx={optionsCtx}
      onReorder={onReorderUserDropdowns}
      extra={dropdownExtra}
    />
  ) : null;

  // Legacy single bare row (dropdowns + tabs inline). Kept for API stability.
  if (layout === 'inline') {
    return (
      <div className={'flex items-center gap-2 min-w-0 flex-wrap ' + className}>
        {inlineDropdownEl}
        {tabsEl}
        {mineEl}
        {saveEl}
        {rightSlot && <div className="ml-auto flex items-center gap-2">{rightSlot}</div>}
      </div>
    );
  }

  // Table-faithful header. The dropdown bar gets its OWN chrome row only when tabs
  // are ALSO present; otherwise it rides the main row inline. The main row always
  // renders when rightSlot is present so the renderer's icon controls stay visible
  // even with no filters configured.
  const hasSeparateDropdownRow = showDropdowns && showTabs;
  const inlineDropdowns        = showDropdowns && !hasSeparateDropdownRow;
  const showMainRow            = !!rightSlot || inlineDropdowns || showTabs || showMine || !!saveEl;

  return (
    <div className={'flex flex-col shrink-0 min-w-0 ' + className}>
      {hasSeparateDropdownRow && (
        <UserDropdownBar
          dropdowns={userDropdownsEnabled !== false ? userDropdowns : []}
          values={dropdownValues}
          defaults={defaultDropValues}
          onChange={setDropdownValues}
          fieldOptions={fieldOptions}
          tableId={tableId}
          optionsCtx={optionsCtx}
          onReorder={onReorderUserDropdowns}
          extra={dropdownExtra}
        />
      )}
      {showMainRow && (
        <div className="flex items-center gap-1.5 px-3 py-1.5 border-b border-line bg-surface shrink-0">
          {inlineDropdowns && inlineDropdownEl}
          {tabsEl}
          {showMine && showTabs && <span className="w-px self-stretch bg-line shrink-0" aria-hidden="true" />}
          {mineEl}
          {saveEl}
          {rightSlot && <div className="ml-auto flex items-center gap-2">{rightSlot}</div>}
        </div>
      )}
    </div>
  );
}
