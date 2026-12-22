// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/MasterDetail/singlePane.js -- T1346: WHEN does a master-detail fold
// into one pane? Until now the answer was "below md" (a phone). A tablet in
// portrait (iPad 768 px) is not below md, yet with the sidebar open and the
// list at its 55 % cap the record pane got ~220 px -- the same broken titles
// T711 measured on a phone, 380 px wider (audit 2026-09-02, Panel Pracownika).
// The pane width is what matters, so the decision reads the WIDGET's width
// (ResizeObserver on its root) and keeps the viewport rule as the floor.
export const SINGLE_PANE_PX = 520;

export function isSinglePane(narrowViewport, rootWidth) {
  if (narrowViewport) return true;
  return rootWidth > 0 && rootWidth < SINGLE_PANE_PX;
}
