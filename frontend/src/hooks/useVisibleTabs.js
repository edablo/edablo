// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useVisibleTabs.js
// T1749: which page tabs this reader gets, and keeping the active one valid.
//
// One concern in one place, extracted from InterfacePage rather than left inline
// -- partly because that component sits on a function-size cap, but mostly
// because the three steps below only make sense together: asking the question,
// ruling on the answer, and repairing the selection the ruling just invalidated.
// Splitting them across a component body would have put the repair a hundred
// lines from the rule that causes it.
//
// THE SECOND GATE. utils/pageChrome's `views` has already answered WHO may see a
// tab (canSeeView, mirrored server-side). This answers whether the tab has
// anything to show TODAY, and it is presentation only: a rule here never grants
// a tab to a role that cannot see it -- the role filter ran first and produced
// the list this hook receives -- and a role that CAN see it still loses the tab
// when its rule says no. They multiply, exactly as visibleTo and visibleWhen do
// on a section (T1073).
//
// The RULING itself lives in utils/pageChrome.visibleTabs, pure and asserted
// without a browser (test_page_chrome.cjs). Only the ASKING needs React.
import { useEffect, useMemo } from 'react';
import useSectionStatVisibility from './useSectionStatVisibility';
import { visibleTabs } from '../utils/pageChrome';

export default function useVisibleTabs(views, { pageId = null, editMode = false,
                                                activeViewId = null, setActiveViewId = null } = {}) {
  // `enabled: !editMode` stops the requests entirely in the Designer, where the
  // answer could not change anything anyway -- visibleTabs returns every tab
  // there. Asking regardless would spend a round trip per page load to compute a
  // verdict nothing reads.
  const verdicts = useSectionStatVisibility(views, { pageId, enabled: !editMode });
  const visible = useMemo(() => visibleTabs(views, verdicts, editMode),
    [views, verdicts, editMode]);

  // When the rule hides the tab the reader is STANDING ON, move them to the
  // first one that survives. Doing nothing leaves the page rendering a view that
  // is no longer in the strip -- content with no tab to explain where it came
  // from, and no way back to it.
  useEffect(() => {
    if (editMode || !visible.length || !setActiveViewId) return;
    if (!visible.some(v => v.id === activeViewId)) setActiveViewId(visible[0].id);
  }, [visible, activeViewId, editMode, setActiveViewId]);

  return visible;
}
