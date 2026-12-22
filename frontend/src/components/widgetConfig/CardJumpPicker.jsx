// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/CardJumpPicker.jsx -- T2196 #3: the "This card" half of the
// go-to-page target picker (StatJumpTarget): a section of the record card being designed.
import { AlertTriangle } from 'lucide-react';
import SearchableSelect from '../SearchableSelect';
import { F, Seg } from './PanelPrimitives';

export const JUMP_MODE_OPTS = [{ value: 'page', label: 'Another page' }, { value: 'card', label: 'This card' }];
// What picking a card section clears, so a stored target never points at two places.
export const CLEAR_JUMP_PAGE = { pageId: null, url: null, sectionId: null, pageViewId: null, widgetId: null, viewId: null, tabId: null, recordSectionId: null, recordWidgetId: null, recordTabId: null };

export default function CardJumpPicker({ value, onChange, cardSections }) {
  const gone = value.cardSectionId && !cardSections.some((s) => s.value === value.cardSectionId);
  return (
    <div className="space-y-2">
      <Seg value="card" onChange={(m) => m === 'page' && onChange({ cardSectionId: null })} options={JUMP_MODE_OPTS} />
      <F label="Section of this card">
        <SearchableSelect value={value.cardSectionId || ''} onChange={(id) => onChange({ ...CLEAR_JUMP_PAGE, cardSectionId: id || '' })}
          options={cardSections} placeholder={'\u2014 select section \u2014'} />
      </F>
      {gone && (
        <div className="flex items-center gap-1.5 px-2 py-1 rounded-lg border border-line bg-surface-2">
          <AlertTriangle size={12} className="text-warn shrink-0" />
          <span className="text-2xs text-fg-2 truncate">That section is no longer on this card</span>
        </div>
      )}
    </div>
  );
}
