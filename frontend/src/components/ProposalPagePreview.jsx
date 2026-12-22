// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ProposalPagePreview.jsx -- T2073 (AI Builder E): "this is what it will look like".
//
// A page config from a proposal, drawn by the SAME engine a real page uses:
// pageChrome for the view tabs (role-filtered exactly like InterfacePage),
// SectionedCanvas for the sections and the widget registry behind it. The
// widgets fetch real tenant data through the ordinary read routes, so a table
// in the preview shows the rows Raw Data shows -- narrowed by View-As when the
// owner previews as a role, because those routes narrow themselves.
//
// ⚠ READ-ONLY BY CONSTRUCTION, and that is the point of not reusing
// InterfacePage/usePageEditor: opening the designer IS a save (KL-239), and
// usePageEditor fetches and autosaves the page under its id. Here the config
// lives in memory only -- editMode=false, no onSectionLayoutSave, no
// useWidgetConfigPersist -- so looking at a proposal writes nothing: the
// draft file's mtime and `_rev` stay where they were (ticket E, Verify 3).
//
// PageIdContext carries the proposal's pageId, so widget reads send the same
// pageId/widgetId a real page would. For a page that does not exist yet the
// server finds no config and lets the read through on the table gates alone
// (permissions.is_widget_accessible: cfg None -> True); for an existing page
// the new widget id is simply not in the stored config yet -- same answer.
import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { PageIdContext } from '../context/PageIdContext';
import SectionedCanvas from './SectionedCanvas';
import ViewTabs from './ViewTabs';
import { useV3SectionCollapse } from '../hooks/useSectionCollapse';
import useSectionCascade from '../hooks/useSectionCascade';
import { pageChrome } from '../utils/pageChrome';
import { pageWidgets } from '../utils/proposalSummary';
import { previewRoles } from '../utils/roles';
import { apiGet } from '../api/client';

export default function ProposalPagePreview({ pageId, config }) {
  const { user } = useAuth();
  const [pickedViewId, setPickedViewId] = useState(null);
  // The view list as THIS viewer would get it (View-As included): pageChrome's
  // role filter is the one InterfacePage uses, so a view the driver may not see
  // does not appear here either.
  // (views and showViewTabs do not depend on the active view, so one call.)
  const { allViews, views, showViewTabs } = pageChrome({ config, activeView: null, user, editMode: false });
  const activeView = useMemo(
    () => views.find(v => v.id === pickedViewId) ?? views[0] ?? null,
    [views, pickedViewId]);
  const { collapsed, toggle } = useV3SectionCollapse(activeView?.sections);
  // Previewing AS A ROLE: the reads are narrowed by the server, and the T1953
  // reachability gate answers 403 for a table that nothing in the role's
  // PUBLISHED menu leads to -- which is every table only this new page leads to.
  // The grid then says "No records", which reads as "the driver will see an empty
  // list". It will not; the page is simply not published yet. Ask once per table
  // and say so, rather than either faking access or leaving the wrong sentence.
  const roleKey = previewRoles(user).join(',');
  const tableIds = useMemo(
    () => [...new Set(pageWidgets(config).map(w => w.tableId).filter(v => v != null).map(String))],
    [config]);
  const [unreachable, setUnreachable] = useState([]);
  useEffect(() => {
    if (!roleKey || !tableIds.length) { setUnreachable([]); return undefined; }
    let off = false;
    Promise.all(tableIds.map(tid => apiGet(`/api/baserow/tables/${tid}/data?limit=1`)
      .then(() => null, e => (e?.status === 403 ? tid : null))))
      .then(list => { if (!off) setUnreachable(list.filter(Boolean)); });
    return () => { off = true; };
  }, [roleKey, tableIds]);
  const { sectionFilterResults, reportSectionFilters } = useSectionCascade();

  if (!activeView) {
    return (
      <p className="text-xs text-fg-muted p-4">
        {allViews.length ? 'This page is not available for the role you are previewing as.'
                               : 'This page has no views.'}
      </p>
    );
  }
  return (
    <PageIdContext.Provider value={pageId}>
      <div data-proposal-preview={pageId} className="flex flex-col min-w-0">
        {unreachable.length > 0 && (
          <p data-preview-unreachable className="text-2xs text-fg-muted px-3 py-2 border-b border-line">
            As this role, {unreachable.length === 1 ? `table ${unreachable[0]} is` : `tables ${unreachable.join(', ')} are`} not
            reachable yet: nothing in the role's published menu leads there, so the preview shows no rows. The role
            sees them once this page is applied and published to its menu.
          </p>
        )}
        {showViewTabs && (
          <div className="border-b border-line bg-surface min-w-0">
            <ViewTabs views={views} activeId={activeView.id} onSelect={setPickedViewId} editMode={false} />
          </div>
        )}
        <div className="p-3 bg-surface min-w-0">
          <SectionedCanvas view={activeView} editMode={false}
            collapsed={collapsed} onToggleCollapse={toggle}
            sectionFilterResults={sectionFilterResults} onSectionFilters={reportSectionFilters} />
        </div>
      </div>
    </PageIdContext.Provider>
  );
}
