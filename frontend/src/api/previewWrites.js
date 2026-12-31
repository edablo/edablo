// SPDX-License-Identifier: AGPL-3.0-or-later
// api/previewWrites.js -- T2601 S3: row changes kept in the MEMORY of one tab.
//
// The public demo page lets a visitor drag an appointment, edit a cell, change
// a status, add and delete a record. Nothing is sent anywhere: the change is
// applied to the sample rows held by api/previewData.js, the same rows every
// read is answered from, so tiles, charts and lists show it on their next read.
// A reload fetches the static data file again and the start is back.
//
// Only a dataset registered as WRITABLE comes here (setPreviewData(payload,
// { writable: true })). The template gallery inside the panel registers its
// preview read-only and keeps refusing every write, as before.
//
// SERVER TWIN: backend/router_baserow_write.py. Bodies are keyed by field TITLE
// and use the write formats (DOCS_backend.md): single select null / {id} / text,
// multiple select [{id}], link [1, 2, 3], date ISO or null. Answers have the
// server's shape, because the real widgets read them.

import { fieldKey } from './previewFilters';

const _isLink = (f) => /^Link/.test(f.uidt || '');
const _primary = (table) => table.fields.find(f => f.primary) || table.fields[0];
const _rowLabel = (table, row) => { const p = _primary(table); const v = p ? row[p.title] : ''; return v == null ? '' : String(v); };
const _idOf = (x) => (x && typeof x === 'object' ? x.id : x);

/** A value as it arrives in a write -> the shape a read returns. */
function toReadShape(tables, field, value) {
  if (value === undefined) return undefined;
  const uidt = field.uidt || '';
  if (uidt === 'SingleSelect') {
    if (value == null || value === '') return null;
    const opts = field.options || [];
    const hit = opts.find(o => String(o.id) === String(_idOf(value))) || opts.find(o => String(o.title) === String(value?.value ?? value));
    return hit ? hit.title : (typeof value === 'string' ? value : null);
  }
  if (uidt === 'MultiSelect') {
    const opts = field.options || [];
    return (Array.isArray(value) ? value : []).map(v => opts.find(o => String(o.id) === String(_idOf(v))) || opts.find(o => String(o.title) === String(v?.value ?? v)))
      .filter(Boolean).map(o => ({ id: o.id, value: o.title }));
  }
  if (_isLink(field)) {
    const target = tables[String(field.link_row_table_id)];
    return (Array.isArray(value) ? value : (value == null ? [] : [value])).map(_idOf).map(Number).filter(n => !Number.isNaN(n))
      .map(id => { const r = target && target.rows.find(x => Number(x.id) === id); return { id, value: r ? _rowLabel(target, r) : String(id) }; });
  }
  if (uidt === 'Checkbox') return value === true || value === 'true' || value === 1 || value === '1';
  if (/^(Number|Decimal|Currency|Percent|Rating)/.test(uidt)) {
    if (value === '' || value == null) return null;
    const n = Number(String(value).replace(',', '.'));
    return Number.isNaN(n) ? null : n;
  }
  return value === '' ? null : value;
}

function applyFields(tables, table, row, body) {
  const changed = [];
  for (const [key, value] of Object.entries(body || {})) {
    if (key.startsWith('__')) continue;
    const field = table.fields.find(f => f.title === key) || table.fields.find(f => f.id === fieldKey(key) && /^field_\d+$/.test(key));
    if (!field) continue;
    row[field.title] = toReadShape(tables, field, value);
    changed.push(field);
  }
  return changed;
}

// A renamed record shows its new name wherever another table links to it.
function relabelLinks(tables, table, row) {
  const touched = [];
  const label = _rowLabel(table, row);
  for (const other of Object.values(tables)) {
    for (const f of other.fields) {
      if (!_isLink(f) || String(f.link_row_table_id) !== String(table.id)) continue;
      let hit = false;
      for (const r of other.rows) {
        for (const cell of (Array.isArray(r[f.title]) ? r[f.title] : [])) {
          if (Number(cell.id) === Number(row.id) && cell.value !== label) { cell.value = label; hit = true; }
        }
      }
      if (hit) touched.push(String(other.id));
    }
  }
  return touched;
}

// A link has two sides, as in the database: set on one record, it shows on the
// other. The demo file names the pairs (T2663). Without them a pair is taken only where
// it cannot be mistaken: ONE link column from this table to the other and ONE back.
function mirrorLinks(tables, table, row) {
  const touched = [];
  const links = table.fields.filter(_isLink);
  for (const f of links) {
    const other = tables[String(f.link_row_table_id)];
    if (!other) continue;
    const named = table.pairs && table.pairs[f.title];
    if (!named && (other === table || links.filter(x => String(x.link_row_table_id) === String(other.id)).length !== 1)) continue;
    const back = other.fields.filter(x => (named ? x.title === named : _isLink(x) && String(x.link_row_table_id) === String(table.id)));
    if (back.length !== 1) continue;
    const g = back[0];
    const mine = new Set((Array.isArray(row[f.title]) ? row[f.title] : []).map(c => Number(c.id)));
    let hit = false;
    for (const r of other.rows) {
      const cell = Array.isArray(r[g.title]) ? r[g.title] : [];
      const has = cell.some(c => Number(c.id) === Number(row.id));
      if (mine.has(Number(r.id)) && !has) { r[g.title] = [...cell, { id: row.id, value: _rowLabel(table, row) }]; hit = true; }
      else if (!mine.has(Number(r.id)) && has) { r[g.title] = cell.filter(c => Number(c.id) !== Number(row.id)); hit = true; }
    }
    if (hit) touched.push(String(other.id));
  }
  return touched;
}

function unlinkEverywhere(tables, table, ids) {
  const gone = new Set(ids.map(Number));
  const touched = [];
  for (const other of Object.values(tables)) {
    for (const f of other.fields) {
      if (!_isLink(f) || String(f.link_row_table_id) !== String(table.id)) continue;
      let hit = false;
      for (const r of other.rows) {
        const cell = r[f.title];
        if (Array.isArray(cell) && cell.some(c => gone.has(Number(c.id)))) { r[f.title] = cell.filter(c => !gone.has(Number(c.id))); hit = true; }
      }
      if (hit) touched.push(String(other.id));
    }
  }
  return touched;
}

const _nextId = (table) => table.rows.reduce((m, r) => Math.max(m, Number(r.id) || 0), 0) + 1;
const _emptyOf = (f) => (f.uidt === 'MultiSelect' || _isLink(f) ? [] : (f.uidt === 'Checkbox' ? false : null));

function createRow(tables, table, body) {
  const id = _nextId(table);
  const row = { Id: id, id, _lmb: null };
  for (const f of table.fields) row[f.title] = _emptyOf(f);
  applyFields(tables, table, row, body);
  const before = body && body.__before_id != null ? table.rows.findIndex(r => Number(r.id) === Number(body.__before_id)) : -1;
  if (before >= 0) table.rows.splice(before, 0, row); else table.rows.push(row);
  return row;
}

const _copy = (row) => JSON.parse(JSON.stringify(row));

/**
 * One write against the tables in memory. Returns null when `rest` is not a
 * write this module knows (the caller then refuses it), else
 * { status, body, tables: [ids whose rows changed] }.
 */
export function previewWrite(tables, table, rest, method, body, url) {
  const tid = String(table.id);
  const done = (data, also = [], status = 200) => ({ status, body: data, tables: [...new Set([tid, ...also])] });
  const missing = () => ({ status: 404, body: { detail: 'Not found' }, tables: [] });
  const find = (id) => table.rows.find(r => Number(r.id) === Number(id));
  let m;

  if ((m = rest.match(/^data\/(\d+)$/)) && method === 'PATCH') {
    const row = find(m[1]);
    if (!row) return missing();
    const changed = applyFields(tables, table, row, body);
    const also = changed.some(f => f.primary) ? relabelLinks(tables, table, row) : [];
    return done(_copy(row), also.concat(changed.some(_isLink) ? mirrorLinks(tables, table, row) : []));
  }
  if (rest === 'rows' && method === 'POST') { const row = createRow(tables, table, body); return done(_copy(row), mirrorLinks(tables, table, row)); }
  if ((m = rest.match(/^rows\/(\d+)$/)) && method === 'DELETE') {
    if (!find(m[1])) return missing();
    table.rows = table.rows.filter(r => Number(r.id) !== Number(m[1]));
    return done({ deleted: true, id: Number(m[1]) }, unlinkEverywhere(tables, table, [m[1]]));
  }
  if (rest === 'rows/bulk-delete' && method === 'POST') {
    const ids = (Array.isArray(body?.ids) ? body.ids : []).map(Number);
    const before = table.rows.length;
    table.rows = table.rows.filter(r => !ids.includes(Number(r.id)));
    return done({ deleted: before - table.rows.length, errors: [] }, unlinkEverywhere(tables, table, ids));
  }
  if ((m = rest.match(/^rows\/(\d+)\/duplicate$/)) && method === 'POST') {
    const src = find(m[1]);
    if (!src) return missing();
    const row = { ..._copy(src), id: _nextId(table) }; row.Id = row.id;
    table.rows.splice(table.rows.indexOf(src) + 1, 0, row);
    return done(_copy(row));
  }
  if (rest === 'rows/bulk-duplicate' && method === 'POST') {
    const items = [];
    for (const id of Array.isArray(body?.ids) ? body.ids : []) {
      const src = find(id);
      if (!src) continue;
      const row = { ..._copy(src), id: _nextId(table) }; row.Id = row.id;
      table.rows.push(row); items.push(_copy(row));
    }
    return done({ items, errors: [] });
  }
  if (rest === 'rows/bulk-patch' && method === 'POST') {
    const items = [];
    let also = [];
    for (const it of Array.isArray(body?.items) ? body.items : []) {
      const row = it && find(it.id);
      if (!row) continue;
      const { id: _id, ...fields } = it;
      const ch = applyFields(tables, table, row, fields);
      if (ch.some(f => f.primary)) also = also.concat(relabelLinks(tables, table, row));
      if (ch.some(_isLink)) also = also.concat(mirrorLinks(tables, table, row));
      items.push(_copy(row));
    }
    return done({ items, errors: [] }, also);
  }
  if (rest === 'rows/patch-each' && method === 'POST') {   // T2728
    let also = [];
    const rows = (Array.isArray(body?.rows) ? body.rows : []).map((it) => {
      const row = find(it?.id);
      if (!row) return { id: it?.id, status: 'refused', code: 404, detail: 'Row not found' };
      const ch = applyFields(tables, table, row, it.values);
      if (ch.some(f => f.primary)) also = also.concat(relabelLinks(tables, table, row));
      if (ch.some(_isLink)) also = also.concat(mirrorLinks(tables, table, row));
      return { id: it.id, status: 'ok' };
    });
    return done({ rows, stopped: null }, also);
  }
  if (rest === 'rows/bulk-create' && method === 'POST') {
    const created = (Array.isArray(body?.rows) ? body.rows : Array.isArray(body?.items) ? body.items : []).map(r => createRow(tables, table, r));
    const also = created.flatMap(r => mirrorLinks(tables, table, r));
    return done({ created: created.map(r => r.id), created_index: created.map((_r, i) => i), failures: [], updated: [], skipped: [] }, also);
  }
  if ((m = rest.match(/^rows\/(\d+)\/move$/)) && method === 'PATCH') {
    const row = find(m[1]);
    if (!row) return missing();
    table.rows = table.rows.filter(r => r !== row);
    const at = body?.beforeId != null ? table.rows.findIndex(r => Number(r.id) === Number(body.beforeId)) : -1;
    if (at >= 0) table.rows.splice(at, 0, row); else table.rows.push(row);
    return done({ ok: true, id: row.id, order: null });
  }
  if ((m = rest.match(/^links\/(?:field_)?(\d+)\/(\d+)(\/batch)?$/)) && (method === 'POST' || method === 'DELETE')) {
    const field = table.fields.find(f => f.id === `field_${m[1]}`);
    const row = find(m[2]);
    if (!field || !row || !_isLink(field)) return missing();
    const have = (Array.isArray(row[field.title]) ? row[field.title] : []).map(c => Number(c.id));
    const add = (m[3] ? (body?.add || body?.targetIds || []) : (method === 'POST' ? [body?.targetId] : [])).map(Number).filter(n => !Number.isNaN(n));
    const remove = (m[3] ? (body?.remove || []) : (method === 'DELETE' ? [body?.targetId] : [])).map(Number);
    const next = [...new Set(have.filter(id => !remove.includes(id)).concat(add))];
    row[field.title] = toReadShape(tables, field, next);
    return done({ ok: true, row: _copy(row) }, mirrorLinks(tables, table, row));
  }
  void url;
  return null;
}
