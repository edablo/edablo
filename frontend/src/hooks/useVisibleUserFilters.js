// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useVisibleUserFilters.js
// The ONE answer to "which user-filter controls does THIS end user see" --
// tabs (T1012) and dropdowns (T1014), because they answer it the same way.
//
// Two rules per control, and they belong together:
//   hidden === true          -> the designer's eye toggle: gone for everyone
//   visibleTo / ownerOnly    -> the canonical role allowlist every other surface
//                               already speaks (canSeeByPerms), so a tab or a
//                               dropdown can be scoped to roles exactly like a
//                               view, a widget, a section or an action button.
//
// Before this file the FIRST rule was hand-copied into thirteen spots -- the
// useUserFilters hook plus Table, ListView, Gallery, Chart, Calendar and Kanban,
// each carrying its own `.filter((t) => t && t.hidden !== true)` for tabs and
// again for dropdowns. Adding the second rule inline would have doubled that.
// One hook per control instead: a new rule (or a fix to an old one) lands in
// every renderer at once.
//
// PRESENTATION gate, deliberately. A user who cannot see a control still reaches
// the same rows -- the WHERE is composed in the browser and the server never
// enforces it. This hides a control, it does not restrict data; per-role ROW
// restriction would be a different, server-side feature.
//
// !! Dropdowns carry defaultCondition/defaultValue, and useUserFilters seeds
// values and builds the WHERE from the VISIBLE dropdowns only. So a dropdown a
// user cannot see contributes NOTHING -- not even its default narrowing -- and
// that user sees MORE rows, not fewer. This is the long-standing behaviour of
// the eye toggle and the role gate deliberately matches it (the maintainer, 2026-08-12);
// UserFiltersTab states it in plain words next to the role chips, because
// "restrict this filter to a role" sounds like the opposite.
//
// Owner sees everything (canSeeByPerms bypasses), and because rolesOf() reads
// the View-As-adjusted role set, an owner previewing as a role sees exactly what
// that role sees.

import { useMemo } from 'react';
import { useAuth } from '../context/AuthContext';
import { canSeeByPerms } from '../utils/roles';

// The perms pair lives FLAT on the tab / dropdown object, the same shape
// canSeeByPerms reads off a widget config, so the entry is passed straight in.
// Absent keys = visible to everyone, which is what every control configured
// before T1012/T1014 is.
const visibleFor = (list, user) => (Array.isArray(list) ? list : [])
  .filter((e) => e && e.hidden !== true && canSeeByPerms(e, user));

export function useVisibleUserTabs(userTabs) {
  const auth = useAuth();
  const user = auth?.user ?? null;
  return useMemo(() => visibleFor(userTabs, user), [userTabs, user]);
}

export function useVisibleUserDropdowns(userDropdowns) {
  const auth = useAuth();
  const user = auth?.user ?? null;
  return useMemo(() => visibleFor(userDropdowns, user), [userDropdowns, user]);
}
