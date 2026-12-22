// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/navAvailability.js
// T823: ONE answer to "which nav-rail sections does THIS widget offer right now".
//
// There were two, and they disagreed. The rail in WidgetInspector resolves a
// linked widget per ACTIVE view (T273: a calendar has no Columns, a
// record_detail has no Colors), while the designer effect that decides which
// section survives a selection change asked the STATIC REC_NAV_AVAILABLE.linked
// SUPERSET. Keeping a tab the coarse list allows but the rail greys out means
// one tab's content under another tab's highlight -- the exact mismatch T273
// removed from the rail. Both callers now ask this function.
import { REC_NAV_AVAILABLE } from './constants';
import { LINKED_VIEW_NAV } from '../widgetConfig/LinkedWidgetConfig';

/**
 * Nav-rail sections a record-layout widget offers right now.
 *
 * @param {object|null} widget      the widget ({ type, config }); null -> Display only
 * @param {string|null} editViewId  linked widget: the view being edited (null = first)
 * @param {object|null} schemaMap   T1080: field id -> field, so this can answer
 *   whether a `field` widget HOLDS A LINK. A field that does gets the Views tab,
 *   because picking a view there is what converts it into a `linked` widget
 *   (T750) -- without it that conversion has no home once the views bar becomes
 *   a tab. Both callers (WidgetInspector's rail, RecordLayoutDesigner's
 *   keep-the-tab effect) pass it, so the two never disagree -- the whole point
 *   of this module since T823.
 * @returns {string[]} available section ids
 */
export function recNavAvailable(widget, editViewId = null, schemaMap = null, isForm = false) {
  if (!widget) return ['display'];
  // T1221: a FORM has no mounted record and no views, so two tabs that exist for
  // a record layout have nothing to answer here. `views` was already dead --
  // WidgetInspector guards its render on `!isForm`, so the tab opened EMPTY --
  // and `visible_when` was worse than dead: it mounted the record/stat condition
  // editor over `config.visibleWhen`, the very key the form's own builder writes,
  // in a vocabulary (aggregate over linked rows) a form cannot execute. On a form
  // the key has exactly one editor, and it is the form one.
  const drop = isForm ? (id) => id !== 'views' && !(id === 'visible_when' && widget.type !== 'field') : () => true;
  if (widget.type !== 'linked') {
    const base = REC_NAV_AVAILABLE[widget.type] ?? ['display'];
    if (widget.type === 'field' && schemaMap) {
      const f = schemaMap[widget.config?.fieldId];
      const holdsLink = ['LinkToAnotherRecord', 'Links'].includes(f?.uidt) || f?.lookup_link === true;
      if (holdsLink) return [...base, 'views'].filter(drop);
    }
    return base.filter(drop);
  }
  const cfg = widget.config ?? {};
  const views = Array.isArray(cfg.envelope?.views) ? cfg.envelope.views : [];
  // Same resolution LinkedWidgetConfig does: the explicit edit view, else the
  // first one, else (fresh widget, no envelope yet) the configured default type.
  const ev = views.find((v) => v.viewId === editViewId) ?? views[0] ?? null;
  const vt = ev?.type || cfg.defaultViewType || 'table';
  // T1130 S2: Grouping is no longer dropped while levels are on -- it stays in
  // the rail and explains inside the tab why it is not in force. Both rails
  // change together (see LinkedWidgetConfig / WidgetConfigPanel); this module
  // exists precisely so the rail and the keep-the-tab effect cannot disagree.
  const perView = LINKED_VIEW_NAV[vt] ?? ['display'];
  // Shared sections (views / data / filters / display / visibility / visible_when)
  // are always on.
  // T1078: 'data' was 'linked_field' -- same tab, same picker, the id the page
  // panel already uses for "where do the rows come from".
  // T1080: 'views' joins them -- the view list is a tab now, not a strip.
  // T1262: 'visible_when' was MISSING here while REC_NAV_AVAILABLE.linked listed
  // it, so a linked widget was the one record widget whose condition could be
  // stored and evaluated (RecordLayoutEngine.widgetCondition reads every widget's
  // config.visibleWhen, and WidgetInspector mounts the editor for every type) but
  // never opened -- the rail greyed the only door to it. T1141 S2 added the gate
  // to the map and did not touch this file, which is the exact divergence this
  // module was written to end: the linked branch does not read the map at all.
  return ['views', 'data', 'filters', 'display', 'visibility', 'visible_when', ...perView].filter(drop);
}
