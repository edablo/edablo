// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useUserFilterReorder.js
// T1015: the ONE answer to "may this session reorder the filter strip in place,
// and what does a drop write" -- for tabs and dropdowns, in every data renderer
// (Table, ListView, Kanban, Gallery, Calendar).
//
// Companion to useVisibleUserFilters, on purpose: that hook decides what the
// strip SHOWS, this one decides what a drag on it MEANS, and the pair has to
// agree. The bars report ids (activeId, overId) rather than a finished array
// precisely because they only ever see the visible subset -- the move is
// resolved here against the FULL config list (utils/userTabs), so a hidden or
// role-scoped entry can never be dropped by someone reordering around it.
//
// Two gates, both required:
//   canEditInterface(user, previewMode)  -- designer, not previewing, not View-As.
//                                           Same call the canvas uses for editMode,
//                                           so Live and View-As get null and the
//                                           bars mount zero drag machinery.
//   typeof onTypeConfigChange === 'function' -- the host can actually persist.
//                                           Hosts that cannot (the linked-record
//                                           widget, a standalone chart) simply
//                                           never pass it, and the strip stays
//                                           read-only instead of eating drops.
//
// Mirrors Kanban's canArrangeCols gate (T86), which is the same idea for the
// same writer.

import { useMemo } from 'react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';
import { moveById, reorderUserTabs } from '../utils/userTabs';

export default function useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange }) {
  const auth = useAuth();
  const user = auth?.user ?? null;
  const { previewMode } = usePreview();
  // T1755: the two gates were AND-ed into one flag, and "Add to page" needs them
  // apart. A designer whose host cannot persist must see the action PRESENT and
  // greyed with the reason (T1123) -- and that sentence can only be written by
  // somebody who knows which of the two gates said no. Reordering still needs
  // both, so its behaviour is unchanged.
  const canEditFilters = canEditInterface(user, previewMode);
  const allowed = typeof onTypeConfigChange === 'function' && canEditFilters;

  return useMemo(() => {
    if (!allowed) return { onReorderTabs: null, onReorderDropdowns: null, onAddTab: null, canEditFilters };
    return {
      canEditFilters,
      onReorderTabs: (activeId, overId) => {
        const next = reorderUserTabs(userTabs, activeId, overId);
        if (next) onTypeConfigChange({ userTabs: next });
      },
      onReorderDropdowns: (activeId, overId) => {
        const next = moveById(userDropdowns, activeId, overId);
        if (next) onTypeConfigChange({ userDropdowns: next });
      },
      // T1755 S3 "Add to page": the Operator's proposal, appended to the
      // DESIGNER'S curated tabs -- the same array the reorder above writes back,
      // through the same handler, so it inherits the host's `_rev` (usePageEditor
      // holds the only revRef), its debounce and its undo step.
      //
      // ⚠ Deliberately NOT routed through state/proposalApply, even though the
      // other two Operator actions name it. That module's job is an inverse for a
      // write that HAS no undo of its own (a row patch), and it records the
      // inverse on undoStore. A page-config write already pushes a page-history
      // step, and while the page editor is mounted it OVERRIDES undoStore's
      // routing (T862, usePageHistory) -- so a second recorded step would be an
      // entry Ctrl+Z can never reach. One write, one undo, one Ctrl+Z.
      onAddTab: (tab) => {
        if (!tab || !tab.label) return null;
        const entry = { id: 'tab_' + Math.random().toString(36).slice(2, 7), ...tab };
        onTypeConfigChange({ userTabs: [...(Array.isArray(userTabs) ? userTabs : []), entry] });
        return entry;
      },
    };
  }, [allowed, canEditFilters, userTabs, userDropdowns, onTypeConfigChange]);
}
