// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/useFieldEditorLoaders.js — T215 (split stage 2): the
// field editor's lazy data loaders, extracted verbatim from FieldEditorModal.jsx.
// This hook OWNS the states that only its own effects write (table list, link
// views, conversion previews, computed-source chains, the AI field list) and
// returns them; states the prefill also seeds (linkTableId, linkViewId,
// throughFieldId, options, dvLink, ...) stay in the orchestrator and arrive
// here as parameters. Dep arrays and their eslint-disable markers are
// byte-for-byte from the monolith — zero behavior change.
import { useState, useEffect } from 'react';
import { apiGet } from '../../api/client';
import { getBrFields } from '../../api/baserow';
import { getRecordForms } from '../../api/builder';
import {
  COMPUTED_TYPES, OPTION_COLORS, _optKey, _PRESERVABLE_SELECT_SRC, _RELATIONAL_SELECT_SRC,
} from './catalog';

export default function useFieldEditorLoaders({
  isEdit, tableId, fieldId, type, orig,
  options, setOptions, dvLink, setDvLink,
  linkTableId, linkMulti, throughFieldId,
  canRoleAccess, _isSelectToLinkConv,
}) {
  const [tables, setTables] = useState(null);   // link_row target picker (lazy)
  const [optPrefillNote,  setOptPrefillNote]  = useState(null); // {created, truncated, cap} when the options editor was pre-filled with the conversion preview
  const [selectConvStrategy, setSelectConvStrategy] = useState(undefined); // endpoint strategy for the current ->select conversion: 'direct'/'twostep' preservable, null not, undefined unknown
  const [relConv, setRelConv] = useState(null); // T89 S3: relational->select preview meta {kind, reason, multiCells, rows, truncated, cap}; null until fetched / not a relational conversion
  const [selLinkPrev, setSelLinkPrev] = useState(null); // T89 S6: select->link_row by-name match preview {rows, matchedRows, unmatchedCount, unmatchedValues, ambiguous, blockers}; null until fetched / not that conversion
  const [linkViews,         setLinkViews]         = useState(null);          // null=loading, []=loaded
  const [singleLinkImpact,  setSingleLinkImpact]  = useState(null);          // multi->single flip: #rows with >1 link (null=loading/unknown -> generic warn)
  const [relatedFieldName,  setRelatedFieldName]  = useState(null);          // T180: name of the auto-created reciprocal link_row field on the target table (EDIT only, read-only display)
  const [addNewForms,       setAddNewForms]       = useState(null);          // T101: forms of target table (lazy; null=loading)
  const [linkDisplayFields, setLinkDisplayFields] = useState(null);          // null=loading; scalar fields of the related table
  const [linkFields,     setLinkFields]     = useState(null);  // null=loading; link_row fields of THIS table
  const [targetTableId, setTargetTableId] = useState(null);  // linked table resolved from the through field (source of the rollup/lookup/count)
  const [targetFields,  setTargetFields]  = useState(null);  // null=loading; fields of the linked table
  const [aiFields,        setAiFields]        = useState(null);          // this table's fields (lazy, owner) [{id,title,uidt}]

  // ── Lazy table list for the link_row picker ──────────────────
  useEffect(() => {
    if (tables !== null) return;
    if (type !== 'link_row' && !COMPUTED_TYPES.has(type)) return;
    apiGet('/api/raw/tables')
      .then(d => setTables(Array.isArray(d) ? d : []))
      .catch(() => setTables([]));
  }, [type]); // eslint-disable-line

  // T52: resolve display labels for a stored link_row default (field_meta keeps
  // only ids). Best-effort via the same options endpoint the picker uses; any id
  // not in the returned set keeps a "#id" placeholder so the chip is never blank.
  useEffect(() => {
    if (!isEdit || type !== 'link_row' || !fieldId) return;
    if (!dvLink.length || !dvLink.some(l => !l.label)) return;
    let alive = true;
    fetch(`/api/baserow/tables/${tableId}/links/${fieldId}/options`, { credentials: 'include' })
      .then(r => (r.ok ? r.json() : []))
      .then(opts => {
        if (!alive) return;
        const m = {}; (Array.isArray(opts) ? opts : []).forEach(o => { m[o.id] = o.label; });
        setDvLink(prev => prev.map(l => ({ ...l, label: m[l.id] || l.label || ('#' + l.id) })));
      })
      .catch(() => { if (alive) setDvLink(prev => prev.map(l => ({ ...l, label: l.label || ('#' + l.id) }))); });
    return () => { alive = false; };
  }, [isEdit, type, fieldId]); // eslint-disable-line

  // Value-preserving select conversion (data-loss fix): converting a scalar field
  // to single/multiple select with NO options makes Baserow wipe every cell (it
  // maps values to options by exact string -> empty set matches nothing). The
  // distinct-values endpoint returns the EXACT options that will be created for any
  // preservable scalar (raw ::text for non-dates, to_char display for dates), so we
  // pre-fill the options editor with an accurate, editable preview -- each value
  // maps to an option and survives the conversion. `options` is deliberately NOT in
  // deps (we set it here -> would re-fire); it's read via the guard.
  useEffect(() => {
    if (!isEdit || fieldId == null) return;
    if (type !== 'single_select' && type !== 'multiple_select') { setOptPrefillNote(null); setSelectConvStrategy(undefined); return; }
    if (!_PRESERVABLE_SELECT_SRC.has(orig.type)) { setSelectConvStrategy(null); return; }
    let alive = true;
    apiGet(`/api/raw/tables/${tableId}/fields/${fieldId}/distinct-values`)
      .then(d => {
        if (!alive) return;
        setSelectConvStrategy(d?.strategy ?? null);   // null -> result not preservable (e.g. array formula)
        if (options.length > 0) return;   // user already has / added options -> don't clobber
        const vals = Array.isArray(d?.values) ? d.values : [];
        if (!vals.length) return;
        setOptions(vals.map((v, i) => ({ _key: _optKey(), value: v, color: OPTION_COLORS[(i * 2) % OPTION_COLORS.length] })));
        setOptPrefillNote({ created: vals.length, truncated: !!d?.truncated, cap: d?.cap ?? vals.length });
      })
      .catch(() => { /* non-fatal: user can still add options manually */ });
    return () => { alive = false; };
  }, [isEdit, type, orig.type, fieldId, tableId]); // eslint-disable-line

  // T89 S3: relational (link_row / lookup) -> select preview. The relational-values
  // endpoint resolves the DISPLAYED names (junction JOIN / lookup array) and reports
  // multiCells + truncation, so the options editor pre-fills exactly what the
  // migration will create and the single-vs-multiple decision is steered up front.
  // Mirrors the scalar distinct-values effect above (options read via guard, not deps).
  // optPrefillNote.truncated stays false on purpose: the scalar copy says "values
  // beyond the cap are cleared", but the relational conversion is BLOCKED instead --
  // RelationalConvertNotice carries that message.
  useEffect(() => {
    if (!isEdit || fieldId == null || !_RELATIONAL_SELECT_SRC.has(orig.type)
        || (type !== 'single_select' && type !== 'multiple_select'
            && type !== 'text' && type !== 'long_text')) { setRelConv(null); return; }
    const _toSelect = type === 'single_select' || type === 'multiple_select';
    let alive = true;
    apiGet(`/api/raw/tables/${tableId}/fields/${fieldId}/relational-values`)
      .then(d => {
        if (!alive) return;
        setRelConv({ kind: d?.kind ?? null, reason: d?.reason || null,
                     multiCells: d?.multiCells || 0, rows: d?.rows || 0,
                     truncated: !!d?.truncated, cap: d?.cap ?? 200,
                     blockers: Array.isArray(d?.blockers) ? d.blockers : [] });
        if (!_toSelect) return;           // S7: text target keeps values verbatim -- no option prefill
        if (options.length > 0) return;   // user already has / added options -> don't clobber
        const vals = Array.isArray(d?.values) ? d.values : [];
        if (!vals.length) return;
        setOptions(vals.map((v, i) => ({ _key: _optKey(), value: v, color: OPTION_COLORS[(i * 2) % OPTION_COLORS.length] })));
        setOptPrefillNote({ created: vals.length, truncated: false, cap: d?.cap ?? vals.length });
      })
      .catch(() => { /* non-fatal: the convert endpoint gates everything server-side */ });
    return () => { alive = false; };
  }, [isEdit, type, orig.type, fieldId, tableId]); // eslint-disable-line

  // T89 S6: select -> link_row match preview. Once a target table is picked,
  // the server dry-runs the by-name re-link (trimmed, exact vs the target
  // primary) so the notice can say how many rows will link and which values
  // would be dropped; the Save gate mirrors the hard blocks. Server-authoritative
  // either way -- a failed preview just leaves the notice generic.
  useEffect(() => {
    if (!isEdit || fieldId == null || !_isSelectToLinkConv || !linkTableId) { setSelLinkPrev(null); return; }
    let alive = true;
    apiGet(`/api/raw/tables/${tableId}/fields/${fieldId}/select-to-link-preview?target_table_id=${linkTableId}`)
      .then(d => { if (alive) setSelLinkPrev(d || null); })
      .catch(() => { if (alive) setSelLinkPrev(null); });
    return () => { alive = false; };
  }, [isEdit, type, orig.type, fieldId, tableId, linkTableId]); // eslint-disable-line

  // Lazy views list for the link_row limit-to-view picker (S1b).
  // Fires whenever the linked table changes so the view picker always matches
  // the selected table. linkViewId is NOT reset here — that happens in the
  // table onChange handler so an existing viewId survives initial hydration.
  useEffect(() => {
    if (type !== 'link_row' || !linkTableId) { setLinkViews(null); return; }
    let alive = true;
    setLinkViews(null);
    apiGet(`/api/raw/tables/${linkTableId}/views`)
      .then(d => { if (alive) setLinkViews(Array.isArray(d) ? d : []); })
      .catch(() => { if (alive) setLinkViews([]); });
    return () => { alive = false; };
  }, [type, linkTableId]);

  // Multi -> single link flip: preview how many rows currently hold >1 link, so
  // the warning can show the real count BEFORE the flip is committed (read-only
  // -- nothing is written until Save). null while loading OR on error (warning
  // falls back to generic wording); a number once known: 0 -> no warning (nothing
  // would be trimmed), >0 -> "N rows ... keep only the first".
  useEffect(() => {
    if (!(isEdit && type === 'link_row' && orig.linkMulti && !linkMulti)) {
      setSingleLinkImpact(null);
      return;
    }
    let alive = true;
    setSingleLinkImpact(null);
    apiGet(`/api/raw/tables/${tableId}/fields/${fieldId}/link-single-preview`)
      .then(d => { if (alive) setSingleLinkImpact(Number(d?.multi_row_count) || 0); })
      .catch(() => { if (alive) setSingleLinkImpact(null); });
    return () => { alive = false; };
  }, [isEdit, type, orig.linkMulti, linkMulti, tableId, fieldId]);

  // T180: reciprocal link_row field name on the target table -- EDIT only
  // (the field doesn't exist yet on CREATE, before the first save). Reuses
  // the existing read-only dependencies endpoint (same data the "Show
  // dependencies" modal renders) instead of a new backend route.
  useEffect(() => {
    if (!(isEdit && type === 'link_row' && fieldId)) { setRelatedFieldName(null); return; }
    let alive = true;
    setRelatedFieldName(null);
    apiGet(`/api/raw/tables/${tableId}/fields/${fieldId}/dependencies`)
      .then(d => { if (alive) setRelatedFieldName(d?.data?.link?.related_field?.name ?? null); })
      .catch(() => { if (alive) setRelatedFieldName(null); });
    return () => { alive = false; };
  }, [isEdit, type, fieldId, tableId]);

  // T101 — forms of the TARGET table for the "+New record" form picker (link_row
  // only). Mirrors the per-widget form select that used to live in the column
  // settings popover; now a GLOBAL field property.
  useEffect(() => {
    if (type !== 'link_row' || !linkTableId) { setAddNewForms(null); return; }
    let alive = true;
    setAddNewForms(null);
    getRecordForms(linkTableId)
      .then(r => { if (alive) setAddNewForms(Array.isArray(r?.forms) ? r.forms : []); })
      .catch(() => { if (alive) setAddNewForms([]); });
    return () => { alive = false; };
  }, [type, linkTableId]);

  // T22 — scalar fields of the related table for the "Display field" picker.
  // Fires whenever the linked table changes. Only "scalar" uidts are offered
  // (single/multi-select, links, collaborators, files, booleans excluded so the
  // chip text and the picker search stay correct); the primary is excluded
  // because the "— Primary field —" default already covers it.
  useEffect(() => {
    if (type !== 'link_row' || !linkTableId) { setLinkDisplayFields(null); return; }
    let alive = true;
    setLinkDisplayFields(null);
    const _OK = new Set(['SingleLineText', 'LongText', 'Decimal', 'Date', 'Email',
      'URL', 'PhoneNumber', 'Rating', 'AutoNumber', 'Duration', 'UUID',
      'Formula', 'FormulaNumber', 'FormulaDate', 'Count', 'Rollup',
      'CreatedTime', 'LastModifiedTime']);
    apiGet(`/api/baserow/tables/${linkTableId}/fields`)
      .then(d => { if (alive) setLinkDisplayFields(
        (d?.fields || []).filter(f => !f.primary && _OK.has(f.uidt))); })
      .catch(() => { if (alive) setLinkDisplayFields([]); });
    return () => { alive = false; };
  }, [type, linkTableId]);

  // S2b — link_row fields of THIS table for the through-field picker
  // (count/rollup/lookup). Fetched once when a computed type is selected — in
  // CREATE for the picker, and in EDIT (locked) to resolve the through field's
  // name for the read-only summary.
  useEffect(() => {
    if (!COMPUTED_TYPES.has(type) || linkFields !== null) return;
    apiGet(`/api/raw/tables/${tableId}/schema`)
      // The schema endpoint returns the Django model name as `type`
      // (linkrowfield), NOT the Baserow REST type string (link_row) — match the
      // model name; tolerate the REST string too so this can't silently regress.
      .then(d => setLinkFields((d?.fields || []).filter(f => f.type === 'linkrowfield' || f.type === 'link_row')))
      .catch(() => setLinkFields([]));
  }, [type]); // eslint-disable-line

  // S2b — resolve the linked (source) table from the chosen through field, then
  // load its fields for the target picker (rollup/lookup). Mirrors the
  // link_row→views lazy chain: GET the through field's full REST object for
  // link_row_table_id, then GET that table's schema. Runs for ALL computed
  // types (count too, to name the source table) and in EDIT as well (read-only
  // summary). No backend change — both endpoints exist.
  useEffect(() => {
    if (!COMPUTED_TYPES.has(type) || !throughFieldId) {
      setTargetTableId(null); setTargetFields(null); return;
    }
    let alive = true;
    setTargetFields(null);
    apiGet(`/api/raw/tables/${tableId}/fields/${throughFieldId}`)
      .then(f => {
        if (!alive) return;
        const tid = f?.link_row_table_id ?? null;
        setTargetTableId(tid);
        if (!tid || (type !== 'rollup' && type !== 'lookup')) { setTargetFields([]); return; }
        return apiGet(`/api/raw/tables/${tid}/schema`)
          .then(d => { if (alive) setTargetFields(d?.fields || []); });
      })
      .catch(() => { if (alive) { setTargetTableId(null); setTargetFields([]); } });
    return () => { alive = false; };
  }, [type, throughFieldId]); // eslint-disable-line

  // T24: lazy-load this table's fields for the AI-fill source pickers (owner
  // only -- the section is owner-gated). Fetched once; the list is stable for
  // the modal's lifetime. file fields seed the attachment-source dropdown;
  // scalar fields seed the {field_XXXX} insert chips for the "from fields" mode.
  useEffect(() => {
    if (!canRoleAccess || !tableId || aiFields !== null) return;
    let alive = true;
    getBrFields(tableId)
      .then(r => { if (alive) setAiFields(r?.fields ?? []); })
      .catch(() => { if (alive) setAiFields([]); });
    return () => { alive = false; };
  }, [canRoleAccess, tableId]); // eslint-disable-line

  return {
    tables, optPrefillNote, selectConvStrategy, relConv, selLinkPrev,
    linkViews, setLinkViews, singleLinkImpact, relatedFieldName,
    addNewForms, linkDisplayFields, linkFields, targetTableId, targetFields, aiFields,
  };
}
