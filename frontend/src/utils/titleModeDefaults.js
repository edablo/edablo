// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/titleModeDefaults.js -- T2312: ONE source for "what does a view do when the
// config carries no `titleMode` key". The four toolbar views (Cards = 'list',
// Kanban, Gallery, Miniatures) default to 'off': their toolbar sits above the data
// and a title there was never shown unless someone clicked the eye. Every other
// type renders its header, so its default is 'visible'.
//
// The view reads this when it destructures its props, and the Title & frame panel
// reads it for the eye it lights -- so the panel can no longer say "visible" about
// a title the view is hiding. Changing a default here changes both at once; saved
// configs are untouched (a stored titleMode always wins over the default).
export const TITLE_OFF_BY_DEFAULT = Object.freeze(new Set(['list', 'kanban', 'gallery', 'miniatures']));

export function defaultTitleMode(type) {
  return TITLE_OFF_BY_DEFAULT.has(type) ? 'off' : 'visible';
}
