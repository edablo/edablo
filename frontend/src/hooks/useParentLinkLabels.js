// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useParentLinkLabels.js -- T51 S3c / T1933: name the parent link chips
// of a record create form.
//
// The form seed (utils/formDefaults) links a field back to the record the form
// was opened from by ID, with an empty label -- the id is what gets submitted.
// This hook fetches the link options and patches the human label in, so the
// chip is not blank. Best-effort: on any failure (or if the parent is outside
// the options page) the id-only link still submits and works.
//
// Moved out of RecordFormModal in T1933 together with its fix: it used to stop
// at the FIRST link to the parent table, so a second one stood as a chip with
// no name. It reads only the form's widgets, the schema and the parent, and
// writes only the draft and the seed ref -- which is why it is a seam and not
// a fragment of the modal.
//
// Returns `rearm()`: Preview resets the form to its first-open state and must
// let the labels be fetched again.
import { useEffect, useRef, useCallback } from 'react';
import { getBrLinkOptions } from '../api/baserow';
import { hasExplicitDefault } from '../utils/formDefaults';
import { linksOfParent } from '../utils/parentLinks';

export default function useParentLinkLabels({ formWidgets, schemaMap, tableId, parentCtx, seedRef, setDraft }) {
  const parentLabelDoneRef = useRef(false); // at most once per open
  const rearm = useCallback(() => { parentLabelDoneRef.current = false; }, []);
  useEffect(() => {
    if (parentLabelDoneRef.current) return;
    if (parentCtx?.rowId == null) return;
    if (!Object.keys(formWidgets).length || !Object.keys(schemaMap).length) return;
    // T1933: EVERY link the seed pointed at the parent, not just the first. With
    // two unconfigured links to the parent table both get the parent row, and
    // stopping at the first left the second as a chip with no name -- a value
    // nobody can read and everybody can submit.
    const targets = [];
    const others = [];   // T2602: "Parent record" on a link to another table
    for (const widget of Object.values(formWidgets)) {
      if (widget?.type !== 'field') continue;
      const cfg = widget.config || {};
      const fs = schemaMap[cfg.fieldId];
      if (fs?.title && fs.link_row_table_id == null && cfg.defaultMode === 'dynamic' && cfg.dynamicSource === 'parentField' && cfg.parentFieldId) {   // T2742
        others.push({ title: fs.title, from: cfg.parentFieldId, uidt: fs.uidt, options: fs.options });
        continue;
      }
      // T915: the seed may come from the explicit parentRecord source OR from
      // the inferred fill on an unconfigured link field -- the chip needs its
      // label either way, so match the same shape formDefaults produced rather
      // than the config that asked for it. An explicit non-parent default (or
      // 'none') claimed the field there, so it is skipped here too.
      if (!fs?.title || fs?.link_row_table_id == null) continue;
      const isExplicitParent = cfg.defaultMode === 'dynamic' && cfg.dynamicSource === 'parentRecord';
      if (Number(fs.link_row_table_id) !== Number(parentCtx.tableId)) {
        if (isExplicitParent && parentCtx.tableId != null) others.push({ title: fs.title, target: fs.link_row_table_id });
        continue;
      }
      if (!isExplicitParent && hasExplicitDefault(cfg)) continue;
      targets.push({ fid: cfg.fieldId, title: fs.title });
    }
    parentLabelDoneRef.current = true;
    if (!targets.length && !others.length) return;
    let alive = true;
    if (others.length) linksOfParent(parentCtx, others).then(found => {
      if (!alive) return;
      const was = seedRef.current || {};
      seedRef.current = { ...was, ...found };
      // Only a field nobody has touched: empty, or still what the form opened with.
      setDraft(d => ({ ...d, ...Object.fromEntries(Object.entries(found).filter(([k]) => d[k] == null || d[k].length === 0 || d[k] === was[k])) }));
    }).catch(() => { /* not readable for this person: the field stays empty, picked by hand */ });
    // T915 follow-up: NUMBER once, here. Everything below compared with Number()
    // and then wrote parentCtx.rowId back raw -- and the parent id is a STRING
    // whenever the record came from a URL (/r/{tableId}/{rowId}), so this effect
    // re-broke the very value formDefaults had just normalised, and the submit
    // came back 422 "The provided text value '3' doesn't match any row in the
    // linked table." The chip looked right the whole time, because only the save
    // path cares about the type.
    const parentRowId = Number(parentCtx.rowId);
    // Options are fetched per FIELD: each link may carry its own picker filter.
    targets.forEach(({ fid, title }) => {
      // T2053: `keep` the parent. A link field whose picker is filtered (e.g.
      // Serwis - wydatki -> only OPEN services) does not list a parent outside
      // that filter, the label lookup missed, and the chip stood empty while the
      // id still submitted -- a record added to a finished service showed no
      // service at all. The filter is about what one may PICK; the parent is
      // already chosen by where the form was opened.
      getBrLinkOptions(tableId, fid, '', { keep: [parentRowId] }).then(opts => {
        if (!alive) return;
        const opt = (Array.isArray(opts) ? opts : []).find(o => Number(o.id) === parentRowId);
        if (!opt || !opt.label) return;
        // T900: patch the SEED too -- otherwise "Clear form" would restore the bare
        // id-only link and the chip would lose its label.
        const seeded_ = seedRef.current?.[title];
        if (Array.isArray(seeded_) && seeded_.length === 1 && Number(seeded_[0]?.id) === parentRowId) {
          seedRef.current = { ...seedRef.current, [title]: [{ id: parentRowId, label: opt.label }] };
        }
        setDraft(d => {
          const cur = d[title];
          // Patch only if the field still holds exactly the bare parent link we seeded.
          if (Array.isArray(cur) && cur.length === 1 && Number(cur[0]?.id) === parentRowId) {
            return { ...d, [title]: [{ id: parentRowId, label: opt.label }] };
          }
          return d;
        });
      }).catch(() => {});
    });
    return () => { alive = false; };
  }, [formWidgets, schemaMap, tableId, parentCtx, seedRef, setDraft]);
  return rearm;
}
