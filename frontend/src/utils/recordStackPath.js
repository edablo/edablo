// SPDX-License-Identifier: AGPL-3.0-or-later
// Where the record/panel stack lives: the URL. One parser, one builder, shared by
// the host that RENDERS the stack (RecordHostStack) and by any surface that has to
// TRUNCATE it without rendering it (master-detail tile selection, T1201 S3).
// Extracted from RecordHostStack in T1201 -- a second copy of this parse is a
// second definition of what a deep link means.

const MARKERS = new Set(['r', 'sp', 'cd']);

// T1940: a record segment may carry the record LAYOUT it was opened with --
// "/r/865/12/rl_default". Without it a pasted link has no intent to open with
// (the widget that asked lives only in memory), and a table with no row-click
// pin drops the record in silence, so a copied link to a nested card reopened
// nothing below the page. Only ids of the backend's own shape are written or
// read (recordlayout_schema normalises every layout id to `rl_...`), so the
// segment can never be mistaken for a marker or a row id.
const LAYOUT_SEG = /^rl_[A-Za-z0-9_-]+$/;

// "/oferty/r/865/12/sp/w3" ->
//   { basePath:"/oferty", items:[{kind:'record',tableId,rowId},{kind:'stat',widgetId}] }
function parseStack(pathname) {
  const segs = (pathname || '').split('/').filter(Boolean);
  let firstMarker = -1;
  for (let k = 0; k < segs.length; k++) {
    if (MARKERS.has(segs[k])) { firstMarker = k; break; }
  }
  const baseSegs = firstMarker === -1 ? segs : segs.slice(0, firstMarker);
  const basePath = '/' + baseSegs.join('/');
  const items = [];
  let j = firstMarker === -1 ? segs.length : firstMarker;
  while (j < segs.length) {
    const m = segs[j];
    if (m === 'r' && segs[j + 1] != null && segs[j + 2] != null) {
      const lay = segs[j + 3] != null && LAYOUT_SEG.test(segs[j + 3]) ? segs[j + 3] : null;
      items.push(lay ? { kind: 'record', tableId: segs[j + 1], rowId: segs[j + 2], layoutId: lay }
                     : { kind: 'record', tableId: segs[j + 1], rowId: segs[j + 2] });
      j += lay ? 4 : 3;
    } else if (m === 'sp' && segs[j + 1] != null) {
      items.push({ kind: 'stat', widgetId: segs[j + 1] });
      j += 2;
    } else if (m === 'cd' && segs[j + 1] != null) {
      items.push({ kind: 'chart', widgetId: segs[j + 1] });
      j += 2;
    } else break;
  }
  return { basePath, items };
}

function buildPath(basePath, items) {
  const base = basePath === '/' ? '' : basePath;
  const tail = items.map(it =>
    it.kind === 'record' ? `/r/${it.tableId}/${it.rowId}` + (it.layoutId && LAYOUT_SEG.test(it.layoutId) ? `/${it.layoutId}` : '')
      : it.kind === 'stat' ? `/sp/${it.widgetId}`
        : `/cd/${it.widgetId}`
  ).join('');
  return (base + tail) || '/';
}

// T1940: the pathname with record segment `index` carrying `layoutId`, or null
// when nothing would change (not a record, already carries it, or no layout).
function withSegmentLayout(pathname, index, layoutId) {
  const { basePath, items } = parseStack(pathname);
  if (!layoutId || !LAYOUT_SEG.test(layoutId) || index < 0 || items[index]?.kind !== 'record') return null;
  if (items[index].layoutId === layoutId) return null;
  return buildPath(basePath, items.map((it, n) => (n === index ? { ...it, layoutId } : it)));
}

// T1956: "?section=<id>" on a link opens the TOP record of the stack at that
// section (the T248 open-at-section machinery). Only an id of the layout's own
// shape is accepted, so the param can never smuggle anything else in.
function sectionFromSearch(search) {
  try {
    const s = new URLSearchParams(search || '').get('section');
    return s && /^[A-Za-z0-9_-]{1,80}$/.test(s) ? s : null;
  } catch { return null; }
}

export { MARKERS, parseStack, buildPath, withSegmentLayout, sectionFromSearch };
