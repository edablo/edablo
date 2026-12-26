// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/RawViewToolbar.jsx
// T81 S2: the owner view-management bar relocated 1:1 from RawDataPage.jsx --
// ViewTabsBar (table-only palette) + the per-view settings icon strip
// (Columns / Filter / Grouping / Sort / Colors / Row height via RAW_CFG_SECTIONS),
// the Type X-ray toggle, the transient grid Search box and the Excel import
// button. Popovers themselves (RawViewConfig / TypeColorLegend) stay mounted
// in RawDataPage; this bar only owns the anchors and open-state wiring.
import ViewTabsBar from '../widgetConfig/ViewTabsBar';
import { NAV_ICONS } from '../widgetConfig/navConfig';
import { AlignJustify, Highlighter, Search, X, FileUp } from 'lucide-react';
import TrashedFieldsButton from './TrashedFieldsButton';
import TrashedRowsButton from './TrashedRowsButton';

// View-settings sections surfaced as separate toolbar-style ICON buttons
// (icon-only, consistent with WCP via NAV_ICONS + the table toolbar). Columns/
// Filter/Grouping/Sort/Colors/Row height each open RawViewConfig in single-
// section mode (per-view, saved). Search is handled separately (transient).
const RAW_CFG_SECTIONS = [
  { id: 'columns',   label: 'Columns',    icon: NAV_ICONS.columns },
  { id: 'filter',    label: 'Filter',     icon: NAV_ICONS.filters },
  { id: 'grouping',  label: 'Grouping',   icon: NAV_ICONS.grouping },
  { id: 'sort',      label: 'Sort',       icon: NAV_ICONS.sort },
  { id: 'colors',    label: 'Colours',    icon: NAV_ICONS.colors },
  { id: 'rowheight', label: 'Row height', icon: <AlignJustify size={14} /> },
];

export default function RawViewToolbar({
  widget, editViewId, setEditViewId,
  patchRawWidget,
  openSection, setOpenSection, setCfgAnchor, closeSection,
  sectionBtnRefs, arrangeCounts,
  xrayLegendOpen, setXrayLegendOpen,
  xrayMode, setXrayAnchor,
  gridSearch, gridSearchOpen,
  setGridSearchOpen, applyGridSearch,
  setImportOpen, saveErr,
  tableId,
}) {
  return (
                <div className="flex items-center gap-2 mb-2 flex-shrink-0">
                  <div className="flex-1 min-w-0 border border-line rounded-lg overflow-hidden">
                    <ViewTabsBar
                      widget={widget}
                      editViewId={editViewId}
                      setEditViewId={setEditViewId}
                      patchWidget={patchRawWidget}
                      allowedTypes={['table']}
                    />
                  </div>
                  <div className="flex items-center gap-0.5 flex-shrink-0">
                    {RAW_CFG_SECTIONS.map(({ id, label, icon }) => {
                      const on = openSection === id;
                      const cnt = arrangeCounts[id] || 0;   // sort/grouping/filter only
                      return (
                        <button
                          key={id}
                          ref={(el) => { sectionBtnRefs.current[id] = el; }}
                          onClick={(e) => {
                            const el = e.currentTarget;
                            if (openSection === id) { closeSection(); }   // T1562: one closer, so the section and its anchor cannot drift apart
                            else { setOpenSection(id); setCfgAnchor(el); }
                          }}
                          title={`${label} — saved to this view`}
                          className={'relative p-1.5 rounded-lg transition-colors ' +
                            (on ? 'bg-accent-bg text-accent'
                               : cnt > 0 ? 'text-accent hover:bg-surface-2'
                               : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
                          {icon}
                          {cnt > 0 && (
                            <span className="absolute -top-1 -right-1 text-2xs font-bold text-accent leading-none" style={{ lineHeight: 1 }}>{cnt}</span>
                          )}
                        </button>
                      );
                    })}
                    {/* Type X-ray — Highlighter opens the legend; colouring mode
                        is chosen inside (off / all / single type). Orange when
                        legend is open OR any mode is active. */}
                    <div className="w-px h-5 bg-line mx-0.5 flex-shrink-0" />
                    <button
                      ref={setXrayAnchor}
                      title="Field type colours"
                      onClick={() => setXrayLegendOpen(o => !o)}
                      className={'p-1.5 rounded-lg transition-colors ' +
                        ((xrayLegendOpen || xrayMode) ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
                      <Highlighter size={14} />
                    </button>
                    {/* Search — transient grid filter (NOT saved); toggle reveals an inline box */}
                    <div className="flex items-center">
                      {gridSearchOpen && (
                        <input
                          autoFocus
                          value={gridSearch}
                          onChange={(e) => applyGridSearch(e.target.value)}
                          onKeyDown={(e) => { if (e.key === 'Escape') { applyGridSearch(''); setGridSearchOpen(false); } }}
                          placeholder="Search…"
                          className="w-[150px] text-xs px-2 bg-transparent outline-none text-fg"
                        />
                      )}
                      {gridSearchOpen && gridSearch && (
                        <button onClick={() => applyGridSearch('')} title="Clear search"
                          className="p-1 rounded-lg text-fg-faint hover:text-fg-2"><X size={12} /></button>
                      )}
                      <button
                        title="Search"
                        onClick={() => { if (gridSearchOpen) { applyGridSearch(''); setGridSearchOpen(false); } else { setGridSearchOpen(true); } }}
                        className={'p-1.5 rounded-lg transition-colors ' +
                          (gridSearchOpen || gridSearch ? 'bg-accent-bg text-accent' : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
                        <Search size={14} />
                      </button>
                    </div>
                    {/* T72/T317 — file import (xlsx/xls/csv) into the active
                        table (owner-only). Own divider — it's a data action,
                        distinct from the view-settings toggles to its left. */}
                    <div className="w-px h-5 bg-line mx-0.5 flex-shrink-0" />
                    <button
                      title="Import from file"
                      onClick={() => setImportOpen(true)}
                      className="p-1.5 rounded-lg transition-colors text-fg-faint hover:bg-surface-2 hover:text-fg-2">
                      <FileUp size={14} />
                    </button>
                    {/* T1045 - deleted fields are recoverable while Baserow's
                        trash entry is still pending; sits with Import because
                        both are data actions, not view settings. */}
                    <TrashedFieldsButton tableId={tableId} />
                    <TrashedRowsButton tableId={tableId} />
                  </div>
                  {saveErr && <span className="text-xs text-red-500 flex-shrink-0">Save failed</span>}
                </div>
  );
}
