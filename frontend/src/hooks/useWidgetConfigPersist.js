// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useWidgetConfigPersist.js
// T1372 S2: lets a widget BODY persist a fragment of its own config, with no
// settings panel involved. Built for the route map, which saves the stop order
// the planner dragged so tomorrow's run opens on yesterday's plan instead of a
// fresh solve -- but nothing here is route-specific.
//
// An event rather than a prop threaded down through InterfaceCanvas: that is the
// idiom the other widget->page signals already use (edablo:open-record,
// edablo:chart-drill, edablo:stat-click), and it keeps two heavily shared files out
// of every such diff. It also lives in its own file rather than inside
// InterfacePage because that file sits four lines under the size ratchet.
//
// Two things the widget cannot know and this hook does:
//   * WHICH SECTION holds it -- resolved from the active view's layout here,
//     with patchWidget as the pre-v3 fallback.
//   * WHETHER THE SAVE IS ALLOWED -- interface config is designer-writable only,
//     so a Live user's widget must not start a save the server would refuse.
//     Gated on editMode, in one place, rather than trusted to each caller.
//
// The patch is MERGED into config, so a widget persists one key without having
// to know (or clobber) the rest of its own settings.
import { useEffect } from 'react';

export const PERSIST_EVENT = 'edablo:persist-widget-config';

export default function useWidgetConfigPersist({ editMode, sections, onSectionPatchWidget, patchWidget }) {
  useEffect(() => {
    if (!editMode) return undefined;
    const h = (e) => {
      const { widgetId: id, patch } = e.detail || {};
      if (!id || !patch || typeof patch !== 'object' || Array.isArray(patch)) return;
      const merge = (w) => ({ ...w, config: { ...(w.config ?? {}), ...patch } });
      const secId = (sections ?? [])
        .find(sec => (sec?.body?.layout ?? []).some(w => w?.id === id))?.id ?? null;
      if (secId) onSectionPatchWidget?.(secId, id, merge);
      else patchWidget?.(id, merge);
    };
    window.addEventListener(PERSIST_EVENT, h);
    return () => window.removeEventListener(PERSIST_EVENT, h);
  }, [editMode, sections, onSectionPatchWidget, patchWidget]);
}
