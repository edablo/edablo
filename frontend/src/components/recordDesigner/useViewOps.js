// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/useViewOps.js -- T684: the tabs of a record layout in
// the designer: add, rename, hide, duplicate, delete, reorder, and moving a section
// to another tab. The sibling of useSectionOps, which edits the sections INSIDE a tab.
//
// A layout without tabs still shows ONE tab here (FIRST_VIEW), so there is a place
// to press "Add view". It is written into the layout only by the first real edit.
import { useMemo, useState } from 'react';
import { FIRST_VIEW, sectionsIn, viewIdOf } from '../../utils/recordViews';
import { freshSection, rid } from '../../utils/recordInnerIds';
import { showToast } from '../../utils/toast';
import { newRecordSection } from './useSectionOps';

const idsOf = (secs) => secs.flatMap(s => (s.body?.grid ?? []).map(g => g.i));

export default function useViewOps({
  sections, sectionsRef, setSections, views, viewsRef, setViews,
  widgets, setWidgets, snapshot, setTouched, clearSelection,
}) {
  const [wanted, setWanted] = useState(null);
  const tabs = views.length ? views : [FIRST_VIEW];
  const activeId = tabs.some(v => v.id === wanted) ? wanted : tabs[0].id;

  // What useSectionOps needs to know about tabs (see WHOLE_LAYOUT there).
  const scope = useMemo(() => ({
    inView: (s) => sectionsIn(s, views, activeId),
    stamp: (sec) => (views.length ? { ...sec, viewId: activeId } : sec),
  }), [views, activeId]);
  const viewSections = useMemo(() => scope.inView(sections), [scope, sections]);

  const select = (id) => { if (id !== activeId) { setWanted(id); clearSelection(); } };

  // One undo step for tabs and sections together: a tab without its sections (or
  // the other way round) is a state no Ctrl+Z may land on. Every section is stamped,
  // so nothing depends on "no tab means the first one" once the tabs are written.
  const commit = (label, change) => {
    const vs = viewsRef.current.length ? viewsRef.current : [FIRST_VIEW];
    const next = change(vs, sectionsRef.current.map(s => ({ ...s, viewId: viewIdOf(s, vs) })));
    if (!next) return;
    snapshot('discrete', label);
    setViews(next.views ?? vs);
    if (next.sections) setSections(next.sections);
    if (next.widgets) setWidgets(next.widgets);
    setTouched(true);
  };

  const addView = () => {
    const id = rid('v_');
    commit('Add view', (vs, secs) => ({
      views: [...vs, { id, label: 'View ' + (vs.length + 1) }],
      sections: [...secs, { ...newRecordSection(), viewId: id }],
    }));
    select(id);
  };
  const updateView = (id, partial) => {
    if (partial.hidden && !tabs.some(v => v.id !== id && !v.hidden)) {
      showToast('At least one view must stay visible');
      return;
    }
    const label = 'hidden' in partial ? (partial.hidden ? 'Hide view' : 'Show view') : 'Rename view';
    commit(label, (vs, secs) => ({ views: vs.map(v => (v.id === id ? { ...v, ...partial } : v)), sections: secs }));
  };
  const reorderViews = (list) => commit('Reorder views', (vs, secs) => ({ views: list, sections: secs }));
  // Section, widget and button ids are all new: the designer keeps ONE flat widget
  // map for the whole layout, so a shared id would make two tabs edit one widget.
  const copyView = (id) => {
    const nid = rid('v_');
    commit('Duplicate view', (vs, secs) => {
      const i = vs.findIndex(v => v.id === id);
      if (i < 0) return null;
      const added = {};
      const copies = secs.filter(s => s.viewId === id).map((s) => {
        const own = Object.fromEntries((s.body?.grid ?? []).filter(g => widgets[g.i]).map(g => [g.i, widgets[g.i]]));
        const { body, ...rest } = freshSection(JSON.parse(JSON.stringify({ ...s, body: { ...s.body, widgets: own } })));
        Object.assign(added, body.widgets);
        return { ...rest, viewId: nid, body: { kind: 'composer', grid: body.grid } };
      });
      return {
        views: [...vs.slice(0, i + 1), { ...vs[i], id: nid, label: vs[i].label + ' (copy)' }, ...vs.slice(i + 1)],
        sections: [...secs, ...copies], widgets: (w) => ({ ...w, ...added }),
      };
    });
    select(nid);
  };
  const deleteView = (id) => {
    commit('Delete view', (vs, secs) => {
      if (vs.length <= 1) return null;
      const gone = new Set(idsOf(secs.filter(s => s.viewId === id)));
      return {
        views: vs.filter(v => v.id !== id), sections: secs.filter(s => s.viewId !== id),
        widgets: (w) => Object.fromEntries(Object.entries(w).filter(([k]) => !gone.has(k))),
      };
    });
    clearSelection();
  };
  // Refused for the last section of a tab (SectionInspector greys the picker out).
  const moveSectionToView = (secId, viewId) => {
    commit('Move section to view', (vs, secs) => {
      const sec = secs.find(s => s.id === secId);
      if (!sec || sec.viewId === viewId || !vs.some(v => v.id === viewId)
        || secs.filter(s => s.viewId === sec.viewId).length <= 1) return null;
      return { sections: [...secs.filter(s => s.id !== secId), { ...sec, viewId }] };
    });
    setWanted(viewId);
  };
  const showSection = (secId) => {
    const sec = sections.find(s => s.id === secId);
    if (sec && views.length) setWanted(viewIdOf(sec, views));
  };

  return {
    scope, viewSections, showSection, activeId, tabs,
    picker: { tabs, value: activeId, onMove: moveSectionToView, locked: viewSections.length <= 1 },
    tabProps: {
      views: tabs, activeId, onSelect: select, editMode: true, onAddView: addView,
      onUpdateView: updateView, onCopyView: copyView, onDeleteView: deleteView, onReorderViews: reorderViews,
    },
  };
}

/** The sections of the tab on screen, in the two shapes the canvas area needs. */
export function useCanvasSections(sections, widgets) {
  // Top jump-bar chips from section NAMES (section_header is absorbed into the
  // section header) -- any section with a non-empty title (S9b rule, parity with
  // pages; titleMode/header.visible no longer gate nav membership).
  const sectionNavItems = useMemo(() => sections
    .filter(s => String(s.header?.title ?? '').trim() !== '')
    .map(s => ({ id: s.id, config: { title: s.header.title, titleIcon: s.header.titleIcon } })), [sections]);
  // Adapt the flat widgets map + per-section grids into the shape SectionedCanvas
  // renders (body.layout[]) -- same machinery as the read engine (S6c).
  const sectionsView = useMemo(() => ({
    sections: sections.map(sec => ({
      id: sec.id, header: sec.header ?? {},
      body: { kind: 'composer', layout: (sec.body?.grid ?? []).map(g => ({
        id: g.i, type: widgets[g.i]?.type ?? '', config: widgets[g.i]?.config ?? {},
        x: g.x ?? 0, y: g.y ?? 0, w: g.w ?? 12, h: g.h ?? 2,
      })) },
    })),
  }), [sections, widgets]);
  return { sectionNavItems, sectionsView };
}
