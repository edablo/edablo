// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/useWidgetGate.js -- whether a widget of a record layout is
// drawn for THIS record. Lifted out of RecordLayoutEngine (T2169 S4) because the
// gate grew a second question and the engine is at its size limit.
//
// 1. `config.visibleWhen` (T1141 S2/S3): the same perpendicular gate a section has,
//    one level down. A widget carries `config.visibleWhen` exactly as a section
//    header does, and it is evaluated by the SAME evaluator (evalNode) against the
//    SAME mounted record -- a third TARGET, not a third mechanism. Two evaluators
//    already exist and are deliberate (form fields answer at submit and are
//    security-bearing; sections and widgets answer on screen and are decoration),
//    so the rule this respects is "no THIRD one", not "collapse to one".
//    FAIL-OPEN, for the reasons sectionCondition spells out in the engine: a widget
//    that vanishes because its controller field was deleted or stripped by
//    field_meta.roleAccess looks like a bug and looks like security while being
//    neither. No stat arm and no collapse outcome, unlike a section: a widget in a
//    record layout is always anchored to a row, and it has no header to fold into.
//
// 2. "Hide when empty" (T2169 S4, the maintainer 2026-11-11: "jak nie ma malowania, to nie
//    pokazujemy tego paska"). A linked widget whose active view carries
//    `typeConfig.hideWhenEmpty` is dropped when it has nothing to show:
//      - nothing is linked at all -> answered here, from the record, no fetch;
//      - rows are linked but the view's own filter leaves none -> the view says so
//        through EmptyReportContext once its data is in (the chart does, from
//        useReportChartHeight).
//    The report is remembered PER ROW: a dropped widget is unmounted and cannot
//    take its answer back, so a row switch starts from "visible" again. A view
//    that never reports is never hidden by the second arm (fail-open as well).
//
// 3. A "Buttons" widget whose buttons are all switched off by their own rules for this
//    record (T2747). Without this the card said "No buttons" to somebody who can do
//    nothing about it; a widget that has no buttons at all still says so.
//
// None applies while `editing` -- a widget that is gone from the designer canvas
// cannot be configured. View-As is not editing, so there it hides.
import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { evalNode } from '../../utils/conditionEval';
import { filterButtonsForRecord } from '../../utils/buttonCondition';

export const EmptyReportContext = createContext(null);

/** Called by an embedded view: `empty` true/false once known, null while it is not. */
export function useReportEmpty(widgetId, empty) {
  const report = useContext(EmptyReportContext);
  useEffect(() => {
    if (report && widgetId != null && empty != null) report(String(widgetId), !!empty);
  }, [report, widgetId, empty]);
}

export function wantsHideWhenEmpty(w) {
  const env = w?.config?.envelope;
  const views = Array.isArray(env?.views) ? env.views : null;
  if (!views || !views.length) return false;
  const v = views.find((x) => x?.viewId === env.viewAccess?.defaultViewId) ?? views[0];
  return v?.typeConfig?.hideWhenEmpty === true;
}

/** Every button of a "Buttons" widget is hidden by its own rule for this record. */
export function allButtonsOff(w, record, schemaMap, verdicts = null) {
  const list = w?.type === 'buttons' ? w.config?.buttons : null;
  return Array.isArray(list) && list.length > 0 && filterButtonsForRecord(list, record, schemaMap, verdicts).length === 0;
}

export default function useWidgetGate({ editing, record, schemaMap, rowId, verdicts = null }) {
  const [reported, setReported] = useState({ rowId: null, ids: {} });
  const reportEmpty = useCallback((id, empty) => setReported((prev) => {
    const ids = prev.rowId === rowId ? prev.ids : {};
    if (prev.rowId === rowId && !!ids[id] === empty) return prev;
    return { rowId, ids: { ...ids, [id]: empty } };
  }), [rowId]);

  const widgetCondition = useCallback((w, id) => {
    if (editing) return true;
    if (record && wantsHideWhenEmpty(w)) {
      const title = schemaMap?.[w.config?.fieldId]?.title;
      const linked = title ? record[title] : null;
      if (Array.isArray(linked) && linked.length === 0) return false;
      if (reported.rowId === rowId && reported.ids[id]) return false;
    }
    if (allButtonsOff(w, record, schemaMap, verdicts)) return false;
    const vw = w?.config?.visibleWhen;
    if (!vw || !record) return true;
    const hit = evalNode(vw, record, schemaMap);
    return hit === null || hit === undefined || !!hit;
  }, [editing, record, schemaMap, rowId, reported, verdicts]);

  return { widgetCondition, reportEmpty };
}
