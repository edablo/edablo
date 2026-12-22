// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/rowFieldsParam.js
// T1378 — build the `fields=` narrowing for getBrTableData.
//
// The row endpoint matches this list against `field_<id>` (router_baserow.py:
// `requested = set(fields.split(","))`, compared to `col = f"field_{fid}"`), so
// it takes field IDS in the shape the schema endpoint already returns them.
// Field NAMES silently match nothing and the response comes back as an empty
// list -- no error, no hint. That trap is why this lives in one function.
//
// Why it exists at all: the T1234 widgets each asked for EVERY column of every
// row while using three or four of them. Measured on northwind's BOM (4351 rows x
// 234 columns): 141 MB in 28.4 s against a 15 s DEFAULT_TIMEOUT_MS, so the
// client aborted and the widget said only "Failed to load rows". The same
// request narrowed to the fields actually read: 2.6 MB in 0.59 s.
//
// The primary field is ALWAYS included: every one of these widgets falls back
// to it for a row's label when no label field is configured, and it is not
// added automatically by the endpoint.
//
// Returns '' when nothing can be resolved (empty schema, no primary, no valid
// id) -- '' means "every column", i.e. the previous behaviour. That is the
// deliberate choice: a widget with a broken setup shows its setup message, and
// this helper must never be the thing that silently empties a working one.

// T1382: normalise before matching. getBrFields returns ids ALREADY prefixed
// ('field_11714'), so the natural-looking `'field_' + f.id` builds
// `field_field_11714` -- which fails exactly like a field NAME does: HTTP 200
// with an empty list and no error. A parallel session hit that shape for real
// while narrowing the Timer's picker. Accepting a bare number and collapsing a
// doubled prefix costs one regex and removes the whole class: a widget whose
// config ever holds `8658` instead of `field_8658` would otherwise have every
// id dropped, narrow to the primary alone, and render a tree with no hierarchy
// -- broken in a way that looks like missing DATA, not like a bad request.
function normaliseId(raw) {
  const s = String(raw ?? '').trim();
  if (!s) return '';
  const m = /^(?:field_)*(\d+)$/.exec(s);
  return m ? `field_${m[1]}` : '';
}

export function rowFieldsParam(schemaFields, ids = []) {
  const list = Array.isArray(schemaFields) ? schemaFields : [];
  if (!list.length) return '';
  const known = new Set(list.map(f => normaliseId(f.id)).filter(Boolean));
  const want = new Set();
  for (const id of ids) {
    const s = normaliseId(id);
    if (s && known.has(s)) want.add(s);
  }
  const prim = list.find(f => f.primary);
  const primId = prim ? normaliseId(prim.id) : '';
  if (primId) want.add(primId);
  return want.size ? [...want].join(',') : '';
}
