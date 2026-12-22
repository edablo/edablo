// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pageJump.js -- the "On click -- go to page" action (T859), lifted out of
// StatTile in T2169 so the Progress bar takes the SAME jump rather than a copy of
// it: a second copy of this handoff is a second definition of what the stored
// target means (page -> view -> section -> widget -> view -> tab -> record section).
// `j` is the widget's `statJump` config ({pageId, url, pageViewId, sectionId,
// widgetId, viewId, tabId, recordSectionId, recordWidgetId, recordTabId}).
import { writeReveal } from './revealRow';
import { writeJumpTab } from './jumpTab';
import { writeRaw } from './storage';
import { CARD_SECTION_JUMP } from '../context/CardSectionsContext';

// T2196 #3: `from` is the element the click came from. A target on THIS card
// (`cardSectionId`) is announced to the card that contains it, never to the page --
// two cards can be open at once and both would scroll.
export function performPageJump(jump, navigate, from = null) {
  const j = jump ?? {};
  if (j.cardSectionId) {
    window.dispatchEvent(new CustomEvent(CARD_SECTION_JUMP, { detail: { sectionId: j.cardSectionId, from } }));
    return;
  }
  if (!j.pageId) return;
  // Reuse the T230 reveal handoff: InterfacePage peeks {pageId, pageViewId,
  // sectionId}, switches to the owning page view when needed, then expands +
  // scrolls the section. No rowId -- nothing consumes the payload, the 30s
  // TTL retires it.
  // T1020: `recordSectionId` rides the SAME payload (a third handoff file
  // would clone every trap of the first two -- see the T1013 learning). Its
  // reader is RecordDetailView, which takes it only when widgetId addresses
  // that very widget.
  writeReveal({ pageId: j.pageId, pageViewId: j.pageViewId || null, sectionId: j.sectionId || null, widgetId: j.widgetId || null, recordSectionId: j.recordSectionId || null, tableId: null, rowId: null });
  if (j.widgetId && j.tabId) {
    // T1013: which curated filter tab the target should land on. Written as a
    // one-shot token (a fresh mount reads it) AND announced as an event (the
    // same-page case, where nothing remounts). Deliberately not written to the
    // user's remembered-tab key -- see utils/jumpTab.js.
    writeJumpTab(j.widgetId, j.tabId);
    window.dispatchEvent(new CustomEvent('edablo:set-user-tab', { detail: { widgetKey: j.widgetId, tabId: j.tabId } }));
  }
  if (j.widgetId && j.viewId) {
    // Cross-page: persist the choice so the freshly-mounted useWidgetViews
    // reads it (priority 2). Same-page: the hook is already mounted with its
    // own state, so poke it directly via the event it listens for.
    writeRaw('edablo_view_' + j.widgetId, j.viewId);
    window.dispatchEvent(new CustomEvent('edablo:set-widget-view', { detail: { widgetId: j.widgetId, viewId: j.viewId } }));
  }
  if (j.recordWidgetId && j.recordTabId) {
    // T1020 r3: a widget INSIDE the record detail takes the same tab handoff --
    // LinkedViewWidget hands ViewRouter the record widget's own id, and
    // useUserFilters keys `edablo_jump_tab` by exactly that, so no new landing
    // code is needed. Written LAST on purpose: jumpTab holds one slot, and the
    // deeper target is the more specific intent.
    writeJumpTab(j.recordWidgetId, j.recordTabId);
    window.dispatchEvent(new CustomEvent('edablo:set-user-tab', { detail: { widgetKey: j.recordWidgetId, tabId: j.recordTabId } }));
  }
  const target = j.url || ('/' + j.pageId);
  if (window.location.pathname === target) {
    window.dispatchEvent(new CustomEvent('edablo:reveal-row'));
  } else {
    navigate(target);
  }
}
