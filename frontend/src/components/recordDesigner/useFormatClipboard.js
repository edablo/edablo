// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/useFormatClipboard.js
// T1479 action (5), second seam: the FORMAT clipboard of the record designer.
//
// Copy a field widget's presentation -- and only its presentation, never the
// fieldId, the label or the text -- and paste it onto another widget of the same
// type. Universal presentation always pastes; field-type-specific format
// (number / select / attachment) only when the target field's TYPE matches the
// source's, which is why `applyableFieldFormat` takes both uidts and returns a
// partial rather than the whole thing.
//
// It owns `fmtClip` for the same reason useMultiSelect owns its selection:
// nothing outside reads it except the render, which gets it back from here.
//
// TWO PROPERTIES THAT LOOK LIKE DETAILS AND ARE NOT:
//  * the SIZE travels with the format. Copying a format copies the source's grid
//    box, so a paste resizes the target -- and that resize is folded into the
//    same undo step as the config write ('config'-kind coalescing), because two
//    undo steps for one paste is worse than none.
//  * a paste onto a widget that is part of a 2+ MULTI-SELECTION applies to every
//    selected same-type widget, not just the one under the cursor. That is why
//    this hook takes `multiSel` -- the two clipboards are separate subjects that
//    meet at exactly one point, and this is it.

import { useState } from 'react';
import { pickFieldFormat, applyableFieldFormat } from '../../utils/fieldFormat';
import { pickWidgetFormat, applyableWidgetFormat, UNIVERSAL_FMT_KEYS as VIEW_UNIVERSAL_KEYS } from '../../utils/widgetFormat';

// T2209: a linked-records widget on a record card keeps its CHART view (the Progress
// bar's home, T2169 S2) in config.envelope.views[i].typeConfig. The field-format
// path above reads only the widget's flat config, so nothing of the bar -- No data,
// thickness, label, legend -- ever travelled. The view's look is picked and applied
// with the page canvas' own allow-list (utils/widgetFormat.js), for the DEFAULT view
// only, and only for a chart view.
const _chartViewOf = (w) => {
  const env = w?.config?.envelope;
  const views = Array.isArray(env?.views) ? env.views : [];
  if (!views.length) return null;
  const found = views.findIndex((v) => v?.viewId != null && v.viewId === env.viewAccess?.defaultViewId);
  const i = found >= 0 ? found : 0;
  return views[i]?.type === 'chart' ? { env, i, tc: views[i].typeConfig ?? {} } : null;
};

export default function useFormatClipboard({
  schemaMap, snapshot, patchConfig, multiSel,
  _widgetById, _geomById, _resizeById,
}) {
  // T18 record-detail: ephemeral copied field formatting {widgetType, uidt, fmt, size}
  const [fmtClip, setFmtClip] = useState(null);

const handleCopyFormat = (id) => {
  const w = _widgetById(id);
  if (!w) return;
  const uidt = schemaMap?.[w.config?.fieldId]?.uidt ?? null;
  // Capture the grid box too -- pastes the source's w/h onto the target.
  const g = _geomById(id);
  const size = (g && typeof g.w === 'number' && typeof g.h === 'number') ? { w: g.w, h: g.h } : null;
  const cv = _chartViewOf(w);   // T2209: the chart view's look, null for any other widget
  setFmtClip({ widgetType: w.type, uidt, fmt: pickFieldFormat(w.config ?? {}, uidt), size, chartFmt: cv ? pickWidgetFormat(cv.tc, 'chart') : null });
};
// Apply the format clipboard to a single target (same-type only). Returns true
// when the target matched and was written. patchConfig snapshots 'config', and
// 'config'-kind coalescing folds every target + the resize into one undo step.
const _applyFormatTo = (id) => {
  const w = _widgetById(id);
  if (!w || w.type !== fmtClip.widgetType) return false;
  const targetUidt = schemaMap?.[w.config?.fieldId]?.uidt ?? null;
  const partial = applyableFieldFormat(fmtClip.fmt, fmtClip.uidt, targetUidt);
  // T2209: chart view -> chart view. The universal keys of widgetFormat.js are the
  // PAGE widget's (titleMode, frameStyle...); on a card the field-format keys above
  // own those, so only the view's type-specific and nested keys are written. One
  // patch, so the paste stays one undo step.
  const tv = fmtClip.chartFmt ? _chartViewOf(w) : null;
  if (tv) {
    const vf = applyableWidgetFormat(fmtClip.chartFmt, 'chart', 'chart', tv.tc);
    for (const k of VIEW_UNIVERSAL_KEYS) delete vf[k];
    partial.envelope = { ...tv.env, views: tv.env.views.map((v, i) => (i === tv.i ? { ...v, typeConfig: { ...(v.typeConfig ?? {}), ...vf } } : v)) };
  }
  const willFmt = Object.keys(partial).length > 0;
  if (willFmt) patchConfig(id, partial);
  // Size rides along with formatting. For a size-only paste (no applyable format)
  // take a snapshot first so undo stays one clean step. RGL compacts any overlap
  // from a grown widget on render.
  if (fmtClip.size) {
    if (!willFmt) snapshot('config', 'Paste size');
    _resizeById(id, fmtClip.size.w, fmtClip.size.h);
  }
  return true;
};
const handlePasteFormat = (id) => {
  if (!fmtClip) return;
  // T18 multi: if the pasted-onto widget is part of a 2+ selection, apply to every
  // selected same-type widget; otherwise just the one right-clicked.
  const targets = (multiSel.ids.has(id) && multiSel.ids.size >= 2) ? [...multiSel.ids] : [id];
  targets.forEach(_applyFormatTo);
};
  return { fmtClip, handleCopyFormat, handlePasteFormat };
}
