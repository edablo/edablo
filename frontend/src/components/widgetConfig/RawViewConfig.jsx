// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/RawViewConfig.jsx
// [E12 D2] Per-view config popover for the Raw Data browser. Reuses the WCP
// tab machinery (ColumnsSection / FilterControl / GroupingTab / SortTab /
// ColorsTab) exactly like LinkedWidgetConfig: fed flattenForPanel(widget,
// editIdx) + a local ch routed through applyEnvelopePatch back into the
// synthetic raw envelope (RawDataPage owns persistence via PUT
// /api/raw/tables/{id}/saved-views, debounced — NOT /views, which is the S1b
// Baserow-views picker endpoint).
//
// ONE deliberate twist vs the page-widget WCP: the per-view DEVELOPER filter
// lives in view.typeConfig.filters, NOT shared.developerFilter — raw views
// are sibling slices of the same table, so the filter must be per-view, and
// shared.developerFilter would apply to all of them. viewToFlat lets
// typeConfig.filters through untouched because the raw envelope's
// developerFilter is always empty (RawDataPage sanitizer guarantees it).
// flattenForPanel CLOBBERS flat.filters with that empty developerFilter, so
// the draft re-overrides it from typeConfig; ch intercepts 'filters' patches
// and routes them into typeConfig manually (applyEnvelopePatch would send
// them to shared).
//
// Tab content is keyed on editView.viewId: ColumnsSection is locally
// authoritative after mount (fetch effect on [tableId] only), so switching
// views MUST remount it or it would keep showing/writing the previous view's
// column state.

import { useState, useMemo, useCallback } from 'react';
import { Columns, ListFilter, List, ArrowUpDown, Palette } from 'lucide-react';
import { flattenForPanel, applyEnvelopePatch } from './envelopeMachinery';
import ColumnsSection from './ColumnsSection';
import { GroupingTab, SortTab } from './GroupSortTabs';
import { ColorsTab } from './DisplayTabs';
import FilterControl from '../FilterControl';
import { genId } from '../FilterControl/utils';
import { ROW_HEIGHT_DEFAULT } from '../table/tableHelpers';   // T1389: unset means XS, in one place

const EMPTY_FILTER = { logicalOperator: 'and', conditions: [] };

const TABS = [
  { id: 'columns',  label: 'Columns',  icon: Columns },
  { id: 'filter',   label: 'Filter',   icon: ListFilter },
  { id: 'grouping', label: 'Grouping', icon: List },
  { id: 'sort',     label: 'Sort',     icon: ArrowUpDown },
  { id: 'colors',   label: 'Colours',   icon: Palette },
];

// E12: split-into-toolbar-icons mode — one section per popover. Widths/labels
// for single-section rendering (section prop set by RawDataPage).
const SECTION_WIDTH = { columns: 600, filter: 760, grouping: 480, sort: 480, colors: 560, rowheight: 220 };
const SECTION_LABEL = { columns: 'Columns', filter: 'Filter', grouping: 'Grouping', sort: 'Sort', colors: 'Colours', rowheight: 'Row height' };

// Per-view row height (XS..XL -> 0/1/2/4/6, same scale as the table toolbar).
// Writes view.typeConfig.rowHeight via ch (applyEnvelopePatch routes unknown
// keys to typeConfig); the grid reads it through viewToFlat -> config.rowHeight.
const RH_OPTS = [
  { v: 0, l: 'Extra short' }, { v: 1, l: 'Short' }, { v: 2, l: 'Medium' },
  { v: 4, l: 'Tall' }, { v: 6, l: 'Extra tall' },
];
function RowHeightSection({ c, ch }) {
  const cur = c?.rowHeight ?? ROW_HEIGHT_DEFAULT;
  return (
    <div className="space-y-0.5">
      {RH_OPTS.map((o) => (
        <button key={o.v} type="button" onClick={() => ch({ rowHeight: o.v })}
          className={'w-full text-left text-xs px-2 py-1.5 rounded-lg transition-colors ' +
            (cur === o.v ? 'bg-accent-tint/10 text-accent' : 'text-fg-2 hover:bg-canvas')}>
          {o.l}
        </button>
      ))}
    </div>
  );
}

export default function RawViewConfig({ widget, editViewId, patchWidget, tableId, section = null, onRequestSection = null }) {
  const views = Array.isArray(widget?.views) ? widget.views : [];
  const editIdx = Math.max(0, views.findIndex((v) => v.viewId === editViewId));
  const editView = views[editIdx] ?? null;
  const [tab, setTab] = useState('columns');
  const activeTab = section || tab;   // section mode = parent-controlled single section

  // Draft for the shared tab components: flattenForPanel resets flat.filters
  // to the (always empty) shared.developerFilter — re-override per-view.
  const draft = useMemo(() => {
    if (!editView) return {};
    const f = flattenForPanel(widget, editIdx);
    return { ...f, filters: editView.typeConfig?.filters || EMPTY_FILTER };
  }, [widget, editIdx, editView]);

  // Patch router: 'filters' -> view.typeConfig.filters (per-view, see header);
  // everything else through the standard envelope routing (columns/colOrder/
  // rowColors -> typeConfig, setupSort -> view.sort, grouping -> view.group).
  const ch = useCallback((p) => {
    if (!p || typeof p !== 'object') return;
    const { filters, ...rest } = p;
    patchWidget((w) => {
      let next = Object.keys(rest).length ? applyEnvelopePatch(w, editIdx, rest) : w;
      if (filters !== undefined) {
        const nv = [...(next.views || [])];
        const v = nv[editIdx];
        if (v) {
          nv[editIdx] = { ...v, typeConfig: { ...(v.typeConfig || {}), filters } };
          next = { ...next, views: nv };
        }
      }
      return next;
    });
  }, [patchWidget, editIdx]);

  if (!editView) return null;

  // D4: create-filter from column header — adds condition + switches to Filter tab.
  const onCreateFilter = (fieldId) => {
    const cond = { id: genId(), field: fieldId, operator: 'contains', value: '' };
    const cur = draft.filters?.conditions?.length
      ? draft.filters
      : { logicalOperator: 'and', conditions: [] };
    ch({ filters: { ...cur, conditions: [...cur.conditions, cond] } });
    if (section) onRequestSection?.('filter'); else setTab('filter');
  };

  // Locate column in the grid (Raw Data): dispatch -> TableGrid scrollToCol.
  const onLocate = (fieldId) => {
    window.dispatchEvent(new CustomEvent('edablo:scroll-to-column', { detail: { tableId, fieldId } }));
  };

  // T202 Faza A / [T818]: the Columns picker now reads the health scan itself
  // (hooks/useFieldIssues), so the old brokenByKey prop-drill from RawDataPage
  // is gone. What stays host-side is the CLICK target: firing
  // edablo:open-field-deps here, handled by RawDataPage and NOT rendered here, so
  // the per-field modal survives this popover closing on click-away.
  const onShowDeps = (fieldId) => {
    window.dispatchEvent(new CustomEvent('edablo:open-field-deps', {
      detail: { tableId, fieldId: Number(String(fieldId).replace(/^field_/, '')) },
    }));
  };

  return (
    <div className="bg-popover border border-line rounded-xl shadow-menu flex flex-col overflow-hidden"
         style={{ width: section ? `min(${SECTION_WIDTH[section] ?? 600}px, var(--overlay-max-w))` : 'min(760px, var(--overlay-max-w))', maxHeight: '70vh' }}>
      <div className="flex items-center gap-2 px-3 pt-2.5 pb-2 border-b border-line shrink-0">
        <p className="text-xs font-semibold text-accent truncate">
          {section ? `${SECTION_LABEL[section] ?? ''} — ${editView.name || 'Untitled'}` : `This view: ${editView.name || 'Untitled'}`}
        </p>
        <div className="flex-1" />
        {!section && (
          <div className="flex flex-wrap items-center gap-1">
            {TABS.map(({ id, label, icon: Icon }) => {
              const on = id === tab;
              return (
                <button key={id} type="button" onClick={() => setTab(id)}
                  className={'inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium border transition-colors ' +
                    (on ? 'border-accent bg-accent-bg text-accent-strong' : 'border-line bg-surface text-fg-muted hover:bg-canvas')}>
                  <Icon size={12} className="shrink-0" />{label}
                </button>
              );
            })}
          </div>
        )}
      </div>
      {/* keyed on viewId: remount locally-authoritative tab state on view switch */}
      <div key={editView.viewId} className="p-3 overflow-y-auto">
        {activeTab === 'columns'  && <ColumnsSection c={draft} ch={ch} tableId={tableId} onCreateFilter={onCreateFilter} onLocate={onLocate} onShowDeps={onShowDeps} />}
        {activeTab === 'filter'   && (
          <div className="space-y-2">
            <p className="text-xs text-fg-faint px-0.5">Rows in this view are limited to records matching this filter.</p>
            <FilterControl tableId={tableId} value={draft.filters} onChange={(v) => ch({ filters: v })} />
          </div>
        )}
        {activeTab === 'grouping' && <GroupingTab c={draft} ch={ch} tableId={tableId} />}
        {activeTab === 'sort'     && <SortTab c={draft} ch={ch} />}
        {activeTab === 'colors'   && <ColorsTab c={draft} ch={ch} widgetType="table" tableId={tableId} />}
        {activeTab === 'rowheight'&& <RowHeightSection c={draft} ch={ch} />}
      </div>
    </div>
  );
}
