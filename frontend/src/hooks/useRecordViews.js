// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useRecordViews.js -- T684: which tab of a record layout is on screen.
//
// The choice lives in the record BODY, not in the engine, so stepping to the next
// record keeps the tab. It is a wish, not a fact: when the wanted tab is gone
// (another layout, another role in View-As) the first shown one answers.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { sectionsIn, shownViews, viewIdOf, viewsOf } from '../utils/recordViews';

export default function useRecordViews(layout, sees, onViewChange = null) {
  const [wanted, setWanted] = useState(null);
  useEffect(() => { setWanted(null); }, [layout?.layoutId]);
  const tabs = useMemo(() => shownViews(layout, sees), [layout, sees]);
  const activeId = tabs.some(v => v.id === wanted) ? wanted : (tabs[0]?.id ?? null);
  const viewLayout = useMemo(() => {
    const all = viewsOf(layout);
    return all.length && Array.isArray(layout.sections)
      ? { ...layout, sections: sectionsIn(layout.sections, all, activeId) } : layout;
  }, [layout, activeId]);
  useEffect(() => { onViewChange?.(activeId); }, [activeId, onViewChange]);
  /** Bring a section's tab on screen. -> true when the tab had to change. */
  const showSection = useCallback((sectionId) => {
    const sec = (layout?.sections ?? []).find(s => s?.id === sectionId);
    const id = sec ? viewIdOf(sec, viewsOf(layout)) : null;
    if (!id || id === activeId || !tabs.some(v => v.id === id)) return false;
    setWanted(id);
    return true;
  }, [layout, activeId, tabs]);
  return { tabs, activeId, select: setWanted, viewLayout, showSection };
}
