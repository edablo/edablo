// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/setupIssueRefs.js
// T1276: which SETUP CHAPTER each field reference of a widget belongs to.
//
// the maintainer, 2026-08-30, after losing half an hour to a pivot: "jak już wejdę w setup,
// to chcę wiedzieć, w którym miejscu mam szukać tych błędów". He had fixed the row
// AXIS, the chapter that shows a field picker, while the broken setting was the row
// GROUPING one chapter down -- and the panel looked identical either way.
//
// The integrity check already answers "is this reference dead"; what it could not
// answer is WHERE IN THE PANEL the dead one lives. Its request carries a free-text
// `source` per reference and echoes it back on every issue, so this module puts the
// CHAPTER ID in that slot and the rail can group the answers by tab. No second
// detector, no second request: one call, tagged.
//
// Import-free on purpose -- the regression test extracts these functions from the
// source the way test_levels_chain.cjs does.
//
// WHAT IS DELIBERATELY NOT COLLECTED: columns. Measured on northwind (T1277): of 264
// dead references, 261 were a dead id left in a column list -- which shows nothing,
// breaks nothing and is swept up in Raw Data. A dot on Columns for every one of
// those would be a permanent dot, and a permanent dot is furniture.

// The kinds that decide what is SHOWN, mirrored from health_scan._BREAKING_KINDS.
// Two lists, one rule -- if they drift, the badge and the Health Center disagree
// about the same widget, which is worse than either being wrong alone.

const _fieldTok = (v) => {
  if (v == null || v === '') return null;
  const s = String(v);
  return s.startsWith('field_') ? s : 'field_' + s;
};

const _pushRef = (out, chapter, value, label) => {
  const f = _fieldTok(value);
  if (!f) return;
  out.push({ source: chapter, refId: `${chapter}:${f}`, field: f, role: chapter,
             lastKnownLabel: label || null });
};

/**
 * collectSetupRefs(cfg) -> { trees, refs } for useConfigIntegrity, with the
 * CHAPTER id in every `source`. `cfg` is the flat panel config the chapters read
 * (viewToFlat / flattenForPanel), so this sees exactly what the editors edit.
 */
export function collectSetupRefs(cfg) {
  const c = cfg || {};
  const trees = [];
  const refs = [];

  // Filters chapter -- the developer filter tree.
  if (c.filters && Array.isArray(c.filters.conditions) && c.filters.conditions.length) {
    trees.push({ source: 'filters', tree: c.filters });
  }
  // Visible chapter -- the condition that decides whether the widget renders.
  if (c.visibleWhen && Array.isArray(c.visibleWhen.conditions) && c.visibleWhen.conditions.length) {
    trees.push({ source: 'visible_when', tree: c.visibleWhen });
  }
  // Sort chapter.
  for (const s of (Array.isArray(c.setupSort) ? c.setupSort : [])) {
    _pushRef(refs, 'sort', typeof s === 'string' ? s : (s && (s.id ?? s.fieldId)), s && s.fieldName);
  }
  // Grouping chapter -- the list on a table/list widget AND both pivot dimensions.
  // The pivot's parent group is the reference that started this ticket: it lives
  // under rows.group, one level below the axis, and nothing said so.
  for (const g of (Array.isArray(c.grouping) ? c.grouping : [])) {
    _pushRef(refs, 'grouping', g && (g.fieldId ?? g.id), g && g.fieldName);
  }
  if (c.rows && typeof c.rows === 'object') {
    _pushRef(refs, 'metrics', c.rows.fieldId, c.rows.fieldLabel);          // pivot row axis lives in Metrics
    if (c.rows.group) _pushRef(refs, 'grouping', c.rows.group.fieldId, c.rows.group.fieldLabel);
  }
  // Metrics chapter -- pivot columns.
  for (const m of (Array.isArray(c.metrics) ? c.metrics : [])) {
    _pushRef(refs, 'metrics', m && m.fieldId, m && (m.label ?? m.fieldLabel));
  }
  // Colors chapter -- the field a colour rule reads.
  const cr = c.colorRules || {};
  _pushRef(refs, 'colors', cr.backgroundField, 'Background');
  _pushRef(refs, 'colors', cr.leftBorderField, 'Left border');
  // Display chapter -- what a CARD shows, and what a kanban stacks by.
  _pushRef(refs, 'display', c.stackFieldId, 'Stack by');
  _pushRef(refs, 'display', c.photoFieldId, 'Card photo');
  for (const l of (Array.isArray(c.lines) ? c.lines : [])) {
    _pushRef(refs, 'display', l && (l.fieldId ?? l), l && l.label);
  }
  return { trees, refs };
}

/**
 * issuesByChapter(issues) -> { chapterId: [issue] }. The endpoint echoes `source`
 * back on every issue, so the grouping is the tag we sent, not a guess.
 */
export function issuesByChapter(issues) {
  const by = {};
  for (const i of (Array.isArray(issues) ? issues : [])) {
    const ch = i && i.source;
    if (!ch) continue;
    (by[ch] = by[ch] || []).push(i);
  }
  return by;
}

/**
 * The sentence a marked chapter shows on hover. It lives here because TWO rails
 * draw this dot -- the shared ConfigNavRail and the record designer's hand-rolled
 * twin -- and a marker that words itself differently in the two panels is the same
 * drift that let the twin lose its help tooltips (T1141 S8).
 */
export function chapterIssueText(label, issues) {
  // T1464: takes the ISSUE LIST now, not just a count, because a chapter can be
  // marked for a second reason: a setting that is switched ON while the thing it
  // needs was never picked. That is not a broken reference -- nothing points at a
  // deleted field -- so the old sentence would have been a lie. An issue carrying
  // its own `text` says its own sentence; the rest keep the original wording.
  // A plain number still works, so the record designer's rail is unaffected.
  const list = Array.isArray(issues) ? issues : null;
  const count = list ? list.length : (issues || 0);
  if (!count) return null;
  const own = list ? list.map(i => i && i.text).filter(Boolean) : [];
  const broken = count - own.length;
  const parts = [];
  if (broken > 0) {
    const what = broken === 1 ? 'a setting points' : `${broken} settings point`;
    parts.push(`${what} at a field that no longer exists`);
  }
  parts.push(...own);
  return `${label}: ${parts.join('; ')}`;
}
