// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/UserTabsRow.jsx -- T1755: the filter-tab strips in the data
// widget's toolbar. Two of them now: the DESIGNER's curated tabs, which belong to
// everybody, and the VIEWER's own saved sets (T1536), which belong to one account.
//
// Carved out of TableToolbar for the reason OperatorButton was (see its header):
// the block reads seven things and hands NOTHING back, which is the definition of
// a seam -- and TableToolbar sits on a function-size cap that a second strip could
// not be squeezed past without shortening somebody's comments.
//
// Everything arrives as PROPS rather than out of the toolbar context, for the
// reason OperatorButton's `widgetId` does: a gate holds that context to "nothing
// is provided that nobody reads", where "nobody" means TableToolbar. A name only
// THIS component consumed would be reported as dead. Passing them down keeps that
// check meaningful instead of teaching it about a second consumer -- and costs the
// toolbar nothing, because it already destructured all seven.
//
// The designer's bar is UserTabsBar unchanged, in a FRAGMENT rather than a
// wrapper, so it renders byte-identically to the block this replaces. The
// personal one is UserFilterBar with BOTH designer lists empty, which draws
// exactly two things -- the "My filters" tabs and the save control. That is the
// composition T1536 already built and six widgets already use; a second spelling
// of it here is how the two would drift apart.
//
// `saved` null is the designer's switch being off, and the gate lives here so the
// toolbar stays one line. It is NOT the T1123 "present and greyed out" case: this
// strip is the viewer's OWN data, and an empty one states nothing they could act
// on. The place that must speak is the Operator's "Save as my filter", and it
// does -- offered, disabled, with the reason (OperatorPanel).
import { useTranslation } from 'react-i18next';

import UserTabsBar from '../UserTabsBar';
import UserFilterBar from '../UserFilterBar';
import { withAllTab } from '../../utils/userTabs';
import { decorateTabs } from '../../utils/tabCounts';   // T2252

export default function UserTabsRow({
  userTabs, userTabsEnabled, allTab = null, onReorderUserTabs = null,
  activeTabId, setActiveTabId, saved = null,
  counts = null, showCounts = false, hideEmpty = false,   // T2252: null counts = still loading -> a dash
}) {
  const { t } = useTranslation('common');
  return (
    <>
      {userTabs?.length > 0 && userTabsEnabled !== false && (
        <UserTabsBar inline
          tabs={decorateTabs(withAllTab(userTabs, allTab, t('all')), counts,
            { show: showCounts, hideEmpty, activeTabId })}
          activeTabId={activeTabId}
          onSelect={setActiveTabId}
          onReorder={onReorderUserTabs}
        />
      )}
      {saved && (
        <UserFilterBar layout="inline" className="shrink-0"
          userTabs={[]} userDropdowns={[]}
          activeTabId={activeTabId} setActiveTabId={setActiveTabId}
          saved={saved}
        />
      )}
    </>
  );
}
