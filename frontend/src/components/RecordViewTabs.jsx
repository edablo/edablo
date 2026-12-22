// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordViewTabs.jsx -- T684: the tabs of an opened record, for a reader.
// Nothing for a single tab (T63: a lone tab is a control that changes nothing). A new
// tab starts at its top; the pinned header above stays where it is.
import ViewTabs from './ViewTabs';

export default function RecordViewTabs({ tabs, activeId, onSelect, contentRef }) {
  if (tabs.length < 2) return null;
  const pick = (id) => { onSelect(id); if (contentRef.current) contentRef.current.scrollTop = 0; };
  return (
    <div className="shrink-0 edablo-no-print" data-record-views>
      <ViewTabs views={tabs} activeId={activeId} onSelect={pick} />
    </div>
  );
}
