// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordViews.js -- T684: tabs ("views") inside one record layout.
//
// `layout.views = [{id, label, hidden?}]` and `section.viewId`; `layout.sections`
// stays one flat list (why: backend/recordlayout_views.py, which mirrors this file).
// No views = no tabs, the layout as it always was.

export const FIRST_VIEW_ID = 'v_default';
export const FIRST_VIEW = { id: FIRST_VIEW_ID, label: 'View 1' };

export const viewsOf = (layout) => (Array.isArray(layout?.views) ? layout.views.filter(v => v?.id) : []);

/** The tab a section sits on. An unknown tab reads as the first one, so a section is never lost. */
export const viewIdOf = (sec, views) =>
  (views.some(v => v.id === sec?.viewId) ? sec.viewId : (views[0]?.id ?? null));

export const sectionsIn = (sections, views, viewId) =>
  (views.length ? (sections ?? []).filter(s => viewIdOf(s, views) === viewId) : (sections ?? []));

/** The tabs a reader gets: not hidden, and with a section this reader may see.
 *  (The server keeps at least one tab visible -- recordlayout_views.normalize_views.) */
export function shownViews(layout, sees = () => true) {
  const all = viewsOf(layout);
  return all.filter(v => !v.hidden && sectionsIn(layout?.sections, all, v.id).some(s => sees(s.header)));
}

/** Section pickers: "Tab / Section" when the layout has tabs, so two sections named alike stay apart. */
export function sectionLabel(sec, views = []) {
  const title = String(sec?.header?.title ?? '').trim();
  const tab = views.length > 1 ? String(views.find(v => v.id === viewIdOf(sec, views))?.label ?? '').trim() : '';
  return tab ? `${tab} / ${title}` : title;
}

/** Is there anything to show at all? Over EVERY section, not the open tab: an empty tab is not an empty record. */
export function layoutHasContent(layout) {
  const some = (m) => Object.keys(m ?? {}).length > 0;
  return some(layout?.headerWidgets)
    || (Array.isArray(layout?.sections) ? layout.sections.some(s => some(s?.body?.widgets)) : some(layout?.widgets));
}
