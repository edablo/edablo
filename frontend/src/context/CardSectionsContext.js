// SPDX-License-Identifier: AGPL-3.0-or-later
// context/CardSectionsContext.js -- T2196 #3: the titled sections of the record card
// that is being DESIGNED, offered to the go-to-page picker so a button on a card can
// jump to a section of the same card. null = not inside a card designer (no option).
import { createContext } from 'react';
import { sectionLabel } from '../utils/recordViews';
export const CardSectionsContext = createContext(null);
export const CARD_SECTION_JUMP = 'edablo:card-section-jump';

/** The titled sections of a layout as picker options; null for a form (it has no card to jump in). */
export function cardSectionOptions(sections, isForm, views = []) {
  if (isForm) return null;
  return (sections || []).filter((s) => s?.id && String(s.header?.title ?? '').trim() !== '')
    .map((s) => ({ value: s.id, label: sectionLabel(s, views) }));
}
