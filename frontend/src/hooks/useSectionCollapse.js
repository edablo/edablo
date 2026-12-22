// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSectionCollapse.js
// Manages collapsed state per SectionHeader widget.
// Returns: collapsed map, toggle fn, visibleWidgets (filtered by collapse).
import { useState, useEffect, useMemo, useCallback } from 'react';

export function useSectionCollapse(widgetLayout) {
  // Init from defaultCollapsed in each section header’s config
  const [collapsed, setCollapsed] = useState(() => {
    const m = {};
    (widgetLayout ?? []).forEach(w => {
      if (w.type === 'section_header') m[w.id] = !!(w.config?.defaultCollapsed);
    });
    return m;
  });

  // Add newly inserted section headers
  useEffect(() => {
    setCollapsed(prev => {
      let changed = false;
      const next = { ...prev };
      (widgetLayout ?? []).forEach(w => {
        if (w.type === 'section_header' && !(w.id in next)) {
          next[w.id] = !!(w.config?.defaultCollapsed);
          changed = true;
        }
      });
      return changed ? next : prev;
    });
  }, [widgetLayout]);

  const toggle = useCallback((id) => {
    setCollapsed(prev => ({ ...prev, [id]: !prev[id] }));
  }, []);

  // T248: idempotent expand (deep-link "open at section" must never re-collapse
  // an already-open section the way toggle would).
  const expand = useCallback((id) => {
    if (id) setCollapsed(prev => (prev[id] ? { ...prev, [id]: false } : prev));
  }, []);

  // Derive visible widgets: hide content of collapsed sections
  const visibleWidgets = useMemo(() => {
    const sorted = [...(widgetLayout ?? [])].sort((a, b) => a.y - b.y || a.x - b.x);
    const visible = [];
    let activeSectionId = null;
    for (const w of sorted) {
      if (w.type === 'section_header') {
        activeSectionId = w.id;
        visible.push(w); // header always visible
      } else {
        // visible if: not in any section OR section is expanded
        if (!activeSectionId || !collapsed[activeSectionId]) visible.push(w);
      }
    }
    return visible;
  }, [widgetLayout, collapsed]);

  const collapseAll = useCallback(() => {
    const m = {};
    (widgetLayout ?? []).forEach(w => {
      if (w.type === 'section_header') m[w.id] = true;
    });
    setCollapsed(prev => ({ ...prev, ...m }));
  }, [widgetLayout]);

  const expandAll = useCallback(() => {
    const m = {};
    (widgetLayout ?? []).forEach(w => {
      if (w.type === 'section_header') m[w.id] = false;
    });
    setCollapsed(prev => ({ ...prev, ...m }));
  }, [widgetLayout]);

  return { collapsed, toggle, expand, collapseAll, expandAll, visibleWidgets };
}

// T44 (v3): collapse state for sections-mode pages. Keys off the v3
// activeView.sections[] (each {id, header:{defaultCollapsed}}) rather than
// section_header widgets. SectionedCanvas is the controlled consumer (collapsed
// + onToggleCollapse) and SectionNav drives navigate / collapse-all / expand-all.
export function useV3SectionCollapse(sections) {
  const [collapsed, setCollapsed] = useState(() => {
    const m = {};
    (sections ?? []).forEach(s => { if (s?.id) m[s.id] = !!(s.header?.defaultCollapsed); });
    return m;
  });
  useEffect(() => {
    setCollapsed(prev => {
      let changed = false;
      const next = { ...prev };
      (sections ?? []).forEach(s => {
        if (s?.id && !(s.id in next)) { next[s.id] = !!(s.header?.defaultCollapsed); changed = true; }
      });
      return changed ? next : prev;
    });
  }, [sections]);
  const toggle = useCallback((id) => { if (id) setCollapsed(p => ({ ...p, [id]: !p[id] })); }, []);
  // T248: idempotent expand for the "open at section" deep-link path.
  const expand = useCallback((id) => { if (id) setCollapsed(p => (p[id] ? { ...p, [id]: false } : p)); }, []);
  const collapseAll = useCallback(() => {
    setCollapsed(prev => { const m = { ...prev }; (sections ?? []).forEach(s => { if (s?.id) m[s.id] = true; }); return m; });
  }, [sections]);
  const expandAll = useCallback(() => {
    setCollapsed(prev => { const m = { ...prev }; (sections ?? []).forEach(s => { if (s?.id) m[s.id] = false; }); return m; });
  }, [sections]);
  return { collapsed, toggle, expand, collapseAll, expandAll };
}
