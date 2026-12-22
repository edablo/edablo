// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/filterPrefill.js
// T863: derive create-form seed values from the ACTIVE filter layers of a view
// widget, so a record created from a filtered view starts out matching the
// filter (without this it "vanishes" on save -- it does not satisfy the WHERE
// it was born under). The seed rides the existing T273b channel
// (edablo:open-record-form -> initialValues {fieldTitle: value}); the form-side
// gate (RecordFormModal seed effect) drops fields absent from the resolved form
// or not editable, and the user can overtype anything -- prefill, never a lock.
//
// Layer model: callers pass an array of INDEPENDENT layers (developer filter
// tree, active curated tab tree, dropdown conditions, ad-hoc user conditions,
// quick-filter conditions) -- layers are AND-ed with each other by
// construction. INSIDE a tree only the top AND level contributes: a tree whose
// logicalOperator is 'or' (with 2+ conditions) is ambiguous and yields nothing,
// and nested groups are skipped (v1) -- "part of an OR" never implies a value.
//
// Operator whitelist -- only conditions that pin a field to a concrete value:
//   equal                        text / number / rating / autonumber / uuid /
//                                singleSelect (value = option TITLE)
//   boolean                      checkbox true/false
//   date_is                      only when the sub-token resolves to a single
//                                day (exact_date, today, days_ago::N, ...);
//                                period tokens (this_week) are ranges -> skip
//   single_select_is_any_of      exactly ONE picked option
//   multiple_select_has          exactly ONE picked option (has any of)
//   multiselect_has_all_of /
//   multiselect_is_exactly       all picked options -- a MultiSelect draft is
//                                an array of option TITLES (MultiSelectControl:
//                                "value = array of option titles"), exactly
//                                what the select_multi picker stores
//   link_row_has                 exactly ONE picked record
//   link_row_has_all_of /
//   link_row_is_exactly          all picked records. TWO literal shapes exist:
//                                ConditionRow (developer tree) stores JSON
//                                [{id,label}] -- the form draft shape 1:1 --
//                                while the USER-DROPDOWN pill has no linked
//                                editor (SingleConditionRow falls through to a
//                                text input) and stores the raw option TITLE
//                                string; JSON arrays of titles/ids also pass.
//                                Titles/bare ids resolve to [{id,label}] via
//                                getBrLinkOptions (needs opts.tableId);
//                                unmatched or ambiguous titles drop the field.
//                                Dynamic refs ({kind:'field'|'self'})
//                                contribute nothing.
//   user_is                      exactly ONE user; user_is_exactly: all. The
//                                filter stores NAMES only (UserSelectPill) ->
//                                resolved to [{id,name}] via
//                                getBrWorkspaceUsers; any unresolved name drops
//                                its field (a name-only seed cannot submit).
// Everything else (contains, negations, empty/not_empty, comparisons, date
// ranges, count operators) contributes nothing. Two DIFFERENT surviving
// conditions on one field poison that field.

import { getFieldKind, resolveDateRange } from '../components/FilterControl/utils';
import { getBrWorkspaceUsers, getBrLinkOptions } from '../api/baserow';

const _parseJsonArr = (v) => {
  if (typeof v !== 'string' || !v.trim().startsWith('[')) return null;
  try { const a = JSON.parse(v); return Array.isArray(a) ? a : null; } catch { return null; }
};

// One condition -> { value } | { userNames: [...] } | null (no contribution).
function _condValue(c, field) {
  const uidt = field?.uidt ?? c.fieldUidt ?? '';
  const kind = getFieldKind(uidt);
  const op   = c.operator;
  const val  = c.value;

  if (op === 'equal') {
    if (kind === 'singleSelect') {
      const s = typeof val === 'string' ? val : '';
      return s ? { value: s } : null;
    }
    if (kind === 'number' || kind === 'rating') {
      if (val == null || String(val).trim() === '') return null;
      const n = Number(val);
      return Number.isFinite(n) ? { value: n } : null;
    }
    if (kind === 'text' || kind === 'autonumber' || kind === 'uuid') {
      const s = typeof val === 'string' ? val : (val != null ? String(val) : '');
      return s ? { value: s } : null;
    }
    return null; // formula/lookup and friends -- not settable on create anyway
  }
  if (op === 'boolean' && kind === 'boolean') {
    return { value: String(val ?? 'true') !== 'false' };
  }
  if (op === 'date_is' && kind === 'date') {
    const [s, e] = resolveDateRange(typeof val === 'string' && val ? val : 'today');
    return (s && e && s === e) ? { value: s } : null;
  }
  if (op === 'single_select_is_any_of' && kind === 'singleSelect') {
    const arr = _parseJsonArr(val);
    const titles = (arr ?? [])
      .map(x => (typeof x === 'string' ? x : (x?.label ?? x?.title ?? '')))
      .filter(Boolean);
    return titles.length === 1 ? { value: titles[0] } : null;
  }
  if (kind === 'multiSelect' && (op === 'multiple_select_has' || op === 'multiselect_has_all_of' || op === 'multiselect_is_exactly')) {
    // MultiSelect drafts are arrays of option TITLES (MultiSelectControl) --
    // the select_multi picker stores exactly that, so titles pass through. A
    // bare scalar (dropdown storage) counts as one title; a malformed '['
    // string is NOT wrapped -- it would prefill a garbage chip.
    const arr = _parseJsonArr(val)
      ?? (typeof val === 'string' && val && !val.trim().startsWith('[') ? [val] : null);
    const titles = (arr ?? [])
      .map(x => (typeof x === 'string' ? x : (x?.label ?? x?.title ?? '')))
      .filter(Boolean);
    if (!titles.length) return null;
    if (op === 'multiple_select_has' && titles.length !== 1) return null;
    return { value: titles };
  }
  // T934 follow-up: gate on the OPERATOR, not on getFieldKind(uidt). Server
  // access log proved the resolution below never fired for a live link
  // dropdown (zero /links/*/options calls without index= during the repro
  // window) while the SAME condition filtered rows fine -- so the condition
  // reached this function and died on the kind gate. The view's schemaMap is
  // assembled elsewhere than getBrFields and its uidt spelling is not
  // guaranteed ('link_row' / empty map to kind 'text'). A link_row_* pin
  // operator can only be produced for a link field (PICKER_DEF / OPERATORS),
  // so the operator IS the type signal; the resolution against real link
  // options stays the safety net for anything malformed.
  if (op === 'link_row_has' || op === 'link_row_has_all_of' || op === 'link_row_is_exactly') {
    const arr = _parseJsonArr(val);   // dynamic refs are stored as objects -> null here
    if (arr && arr.length) {
      // ConditionRow literal: [{id,label}] -- the form draft shape 1:1.
      if (arr.every(x => x && typeof x === 'object' && x.id != null)) {
        const recs = arr.map(x => ({ id: x.id, label: x.label ?? x.title ?? '' }));
        if (op === 'link_row_has' && recs.length !== 1) return null;
        return { value: recs };
      }
      // T934: the user-dropdown pill can persist JSON arrays of scalars.
      // Numbers = row ids (labels resolved later); strings = titles.
      if (arr.every(x => typeof x === 'number')) {
        if (op === 'link_row_has' && arr.length !== 1) return null;
        return { linkIds: arr };
      }
      if (arr.every(x => typeof x === 'string' && x.trim())) {
        if (op === 'link_row_has' && arr.length !== 1) return null;
        return { linkTitles: arr.map(s => s.trim()) };
      }
      return null;   // mixed / malformed -- do not guess
    }
    // T934: the shape the user-dropdown pill ACTUALLY stores. SingleConditionRow
    // has no editor branch for valueType 'linked', so a link dropdown falls
    // through to the plain text input and persists the raw option TITLE
    // ("Bridge Saw") -- designer default and hand-typed pill alike. The server
    // WHERE matches links by title, so FILTERING worked while this derivation
    // silently dropped the field. One string = one title (titles may contain
    // commas, so no splitting); resolved to a real row id below, same pattern
    // as userNames -- a title-only seed cannot submit.
    // T934c: the pill can also persist a bare scalar or a REAL array (a
    // segment/options picker stores the picked option's value, not a JSON
    // string). A number is a row id; an array follows the same string=title /
    // number=id rules as the JSON shapes above. An all-digits STRING is
    // ambiguous (a title may be numeric), so it rides as a title with an id
    // fallback the resolution tries second.
    if (typeof val === 'number' && Number.isFinite(val)) {
      return { linkIds: [val] };
    }
    if (Array.isArray(val) && val.length) {
      if (val.every(x => typeof x === 'number')) {
        if (op === 'link_row_has' && val.length !== 1) return null;
        return { linkIds: val };
      }
      if (val.every(x => typeof x === 'string' && x.trim())) {
        if (op === 'link_row_has' && val.length !== 1) return null;
        return { linkTitles: val.map(s => s.trim()) };
      }
      return null;
    }
    if (typeof val === 'string' && val.trim()) {
      const s = val.trim();
      return /^\d+$/.test(s)
        ? { linkTitles: [s], linkIdFallback: Number(s) }
        : { linkTitles: [s] };
    }
    return null;
  }
  if (kind === 'collaborators' && (op === 'user_is' || op === 'user_is_exactly')) {
    const arr = _parseJsonArr(val);
    const names = (arr ?? (typeof val === 'string' && val ? [val] : []))
      .map(x => (typeof x === 'string' ? x : (x?.label ?? x?.title ?? '')))
      .filter(Boolean);
    if (!names.length) return null;
    if (op === 'user_is' && names.length !== 1) return null;
    return { userNames: names };
  }
  return null;
}

// layers: array of (null | { logicalOperator?, conditions: [...] }). schemaMap
// is keyed by field id (field_XXXX); conditions address fields by id OR by
// legacy title (stampFieldLabels precedent), so both maps are consulted.
// Returns { fieldTitle: value } -- empty object when nothing survives.
export async function deriveFilterPrefill(layers, schemaMap, opts = {}) {
  const linkTableId = opts.tableId ?? null;   // T934: needed to resolve link titles -> row ids
  const byId = {}, byTitle = {};
  Object.values(schemaMap ?? {}).forEach(f => {
    if (!f) return;
    if (f.id != null) byId[f.id] = f;
    if (f.title) byTitle[f.title] = f;
  });

  const out = {};             // title -> { value } | { userNames }
  const poisoned = new Set(); // titles with two DIFFERENT surviving conditions
  for (const layer of layers ?? []) {
    if (!layer || !Array.isArray(layer.conditions) || !layer.conditions.length) continue;
    if ((layer.logicalOperator ?? 'and') !== 'and' && layer.conditions.length > 1) continue;
    for (const c of layer.conditions) {
      if (!c || c.type === 'group' || !c.field || !c.operator) continue;
      const field = byId[c.field] ?? byTitle[c.field];
      if (!field?.title) continue;
      const hit = _condValue(c, field);
      if (!hit) continue;
      if (hit.linkTitles || hit.linkIds) hit.fieldId = field.id;   // T934: getBrLinkOptions needs the field
      const t = field.title;
      if (poisoned.has(t)) continue;
      const prev = out[t];
      if (prev && JSON.stringify(prev) !== JSON.stringify(hit)) {
        poisoned.add(t);
        delete out[t];
        continue;
      }
      out[t] = hit;
    }
  }

  // T934: resolve link TITLES / bare ids -> [{id,label}] (the draft/create
  // shape), mirroring the userNames block below: one options fetch per field,
  // only when a link condition actually survived. Titles match trimmed and
  // case-insensitive (the pill is a free-text input, see _condValue); an
  // unmatched or AMBIGUOUS title (two options sharing it) drops that field --
  // guessing between two rows would link the wrong record silently. No
  // opts.tableId (a caller not yet migrated) also drops them: the old
  // behaviour, never a crash.
  const linkEntries = Object.entries(out).filter(([, v]) => v && (v.linkTitles || v.linkIds));
  if (linkEntries.length) {
    for (const [t, v] of linkEntries) {
      let resolved = null;
      if (linkTableId != null && v.fieldId != null) {
        let options = [];
        try {
          const res = await getBrLinkOptions(linkTableId, v.fieldId);
          options = Array.isArray(res) ? res : [];
        } catch { options = []; }
        if (v.linkIds) {
          const recs = v.linkIds.map(id => {
            const o = options.find(x => Number(x.id) === Number(id));
            return { id, label: o?.label ?? '' };
          });
          resolved = recs;   // ids are authoritative even without a label
        } else {
          const byTitle = new Map();
          options.forEach(o => {
            const k = String(o?.label ?? '').trim().toLowerCase();
            if (!k) return;
            byTitle.set(k, byTitle.has(k) ? 'AMBIG' : o);
          });
          const recs = v.linkTitles.map(title => {
            const o = byTitle.get(title.toLowerCase());
            return (o && o !== 'AMBIG' && o.id != null) ? { id: o.id, label: o.label ?? title } : null;
          });
          resolved = recs.every(Boolean) ? recs : null;
          // T934c: an all-digits "title" that matched nothing is most likely a
          // stringified row id from an options picker -- try the id second.
          if (!resolved && v.linkIdFallback != null) {
            const o = options.find(x => Number(x.id) === Number(v.linkIdFallback));
            resolved = (o && o.id != null) ? [{ id: o.id, label: o.label ?? '' }] : null;
          }
        }
      }
      if (resolved && resolved.length) out[t] = { value: resolved };
      else delete out[t];
    }
  }

  // Resolve collaborator NAMES -> [{id,name}] (the draft/create shape;
  // create_table_row keeps only .id). One fetch, only when a user condition
  // actually survived; failure or an unknown name drops that field.
  const needUsers = Object.values(out).some(v => v && v.userNames);
  if (needUsers) {
    let users = [];
    try {
      const res = await getBrWorkspaceUsers();
      users = Array.isArray(res) ? res : (res?.users ?? []);
    } catch { users = []; }
    const byName = {};
    users.forEach(u => {
      // Same label construction as UserSelectPill's option titles.
      const label = u?.name ?? u?.email ?? (u?.id != null ? String(u.id) : '');
      if (label && u?.id != null && !(label in byName)) byName[label] = u;
    });
    Object.entries(out).forEach(([t, v]) => {
      if (!v?.userNames) return;
      const matched = v.userNames.map(n => byName[n]).filter(Boolean);
      if (matched.length === v.userNames.length) {
        out[t] = { value: matched.map(u => ({ id: u.id, name: u.name ?? u.email ?? '' })) };
      } else {
        delete out[t];
      }
    });
  }

  const seed = {};
  Object.entries(out).forEach(([t, v]) => { if (v && 'value' in v) seed[t] = v.value; });
  return seed;
}
