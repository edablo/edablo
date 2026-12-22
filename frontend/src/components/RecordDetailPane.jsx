// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordDetailPane.jsx
// E7 -- inline record-detail pane, the RIGHT side of the master-detail shell.
//
// Resolves the table's record layout (getRecordLayouts + resolveLayout, refresh
// on edablo:record-layouts-changed) and renders the SHARED RecordDetailBody --
// the exact same layered, partially-pinned mechanism as RecordLayoutModal:
// pinned header canvas (RecordSummaryBar) + section nav + scrolling layout, and
// on dev the live layout designer (click a field -> setup left, auto-save).
// No view chrome and no row resolution -- the shell binds the row via the left
// list + the ?rec= query param; switching records is a plain rowId prop change.
//
// props: { tableId, rowId, pageId, widgetId, recordLayoutId, noDesigner,
//          fitContent }
//   rowId == null  -> "No records to display" (spec 1.11b).
//   no layout      -> "No record layout configured for this table."
//   noDesigner (T962) -> forwarded to RecordDetailBody: the pane a linked
//                     master detail nests inside a record layout never mounts
//                     the live layout designer (read engine only).
//   fitContent (T962) -> forwarded to RecordDetailBody (the T959 flow-at-
//                     natural-height mode) so an Auto master-detail shell can
//                     take its height FROM the layout. The placeholder
//                     branches swap h-full -- meaningless in an auto-height
//                     host -- for a min-h block, so empty/loading states stay
//                     visible instead of collapsing to a text line.

import { useState, useEffect, useMemo } from 'react';
import { getRecordLayouts } from '../api/builder';
import { resolveLayout, layoutIssueMessage } from '../utils/recordLayouts';
import { canEditInterface } from '../utils/roles';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import RecordDetailBody from './RecordDetailBody';
import Spinner from './Spinner';

export default function RecordDetailPane({ tableId, rowId, pageId = null, widgetId = null, recordLayoutId = null, noDesigner = false, fitContent = false }) {
  const [layouts, setLayouts] = useState(null);

  // Layouts for the table (refresh when the designer saves) -- modal parity.
  useEffect(() => {
    if (!tableId) { setLayouts([]); return; }
    let alive = true;
    const load = () => getRecordLayouts(tableId)
      .then(r => { if (alive) setLayouts(Array.isArray(r?.layouts) ? r.layouts : []); })
      .catch(() => { if (alive) setLayouts([]); });
    load();
    const h = (e) => { if (String(e.detail?.tableId) === String(tableId)) load(); };
    window.addEventListener('edablo:record-layouts-changed', h);
    return () => { alive = false; window.removeEventListener('edablo:record-layouts-changed', h); };
  }, [tableId]);

  const { layout, missing, unset } = useMemo(() => resolveLayout(layouts, recordLayoutId), [layouts, recordLayoutId]);
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  const isDesigner = canEditInterface(user, previewMode);   // View-As reads as live (T940)

  // T962: shared placeholder box -- definite-height hosts keep h-full, an
  // auto-height (fitContent) host gets min-h instead.
  const box = (fitContent ? 'min-h-[200px]' : 'h-full') + ' flex items-center justify-center bg-surface';

  if (rowId == null) {
    return <div className={box + ' text-sm text-fg-muted'}>No records to display</div>;
  }
  if (layouts === null) {
    return <div className={box}><Spinner /></div>;
  }
  // T927: nothing picked -> nothing opens; no table default stands in.
  // T913: a deleted pinned layout is called out, not replaced by another one.
  // T1009 S5: both sentences are DESIGNER-ONLY. This pane always has a widget
  // behind it, so reaching either means an intent was declared and cannot be
  // met -- the affordance stays and says so, but a live user is asked to report
  // it rather than to open a setup screen they have no way into.
  if (unset || missing) {
    return <div className={box + ' text-sm text-fg-muted px-6 text-center'}>{layoutIssueMessage(missing ? 'deleted' : 'unset', isDesigner)}</div>;
  }
  if (!layout) {
    return <div className={box + ' text-sm text-fg-muted'}>No record layout configured for this table.</div>;
  }

  return (
    <RecordDetailBody
      tableId={tableId}
      rowId={rowId}
      pageId={pageId}
      widgetId={widgetId}
      layout={layout}
      noDesigner={noDesigner}
      fitContent={fitContent}
    />
  );
}
