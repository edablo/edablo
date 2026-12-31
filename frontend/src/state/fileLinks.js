// SPDX-License-Identifier: AGPL-3.0-or-later
// state/fileLinks.js -- T2615: the newest signed link of every file this tab was served.
//
// A link to a file (sig/exp, backend/file_tokens.py) lives at most one hour, a page stays
// open for days. So every answer that carries links is noted here, together with the
// request it came from; state/fileLinkRenewal.js repeats those requests before the links
// run out, and every file URL is built from the newest link (freshLink / freshFileUrl).
//
// Repeating the ORIGINAL request is the point: the server checks access to the record
// again, so whoever lost the record gets no new link. There is no "extend this link" call.
//
// Age is measured from the moment an answer arrived, never by comparing `exp` with this
// computer's clock: a clock that is an hour off would call every link dead, or none.
//
// Pure module (no imports): api/client.js feeds it, frontend/scripts/test_file_links.cjs runs it.

const MIN = 60_000;
export const RENEW_AFTER_MS = 35 * MIN;   // a link lives 45..60 minutes
const KEEP_MS = 20 * MIN;                 // younger than this: same URL, so the browser's copy is used
const MAX_SOURCES = 80;                   // answers of one page that are read again, newest first
const MAX_NAMES = 20_000;

const links = new Map();     // file name -> { sig, exp, at }
const sources = new Map();   // request key -> { path, body, page, at, wait }
const listeners = new Set();
let version = 0;

const pageNow = () => (typeof window !== 'undefined' ? window.location?.pathname : '') || '';
// The account and the people of the workspace belong to no page.
const everyPage = (path) => /^\/api\/auth\//.test(path);

/** How long after its arrival an answer is due. A server with a shorter life (FILE_TOKEN_TTL)
 *  is followed when the two clocks roughly agree; otherwise the default holds. */
function renewAfter(exp, now) {
  const left = Number(exp) * 1000 - now;
  return left > 0 && left < 45 * MIN ? Math.max(2 * MIN, left * 0.6) : RENEW_AFTER_MS;
}

function keep(name, sig, exp, now) {
  const old = links.get(name);
  if (old && (Number(exp) <= Number(old.exp) || now - old.at < Math.min(KEEP_MS, old.due / 2))) return false;
  links.delete(name);        // back to the end: the map drops its oldest
  links.set(name, { sig, exp, at: now, due: renewAfter(exp, now) });
  if (links.size > MAX_NAMES) links.delete(links.keys().next().value);
  return !!old;
}

const URL_LINK = /^\/api\/(file|preview)\?/;
function partsOf(url) {
  const p = new URLSearchParams(url.slice(url.indexOf('?') + 1));
  const [name, sig, exp] = [p.get('name'), p.get('sig'), p.get('exp')];
  return name && sig && exp ? { name, sig, exp } : null;
}

// T2734: the text of a cell is what somebody typed, so an address in it is not a link of ours;
// the file objects of a cell are.
const CELL = /^field_\d+$/;
function walk(node, now, seen, inCell = false) {
  if (Array.isArray(node)) { for (const x of node) walk(x, now, seen, inCell); return; }
  if (!node || typeof node !== 'object') return;
  const add = (name, sig, exp) => {
    if (keep(name, sig, exp, now)) seen.changed = true;
    seen.due = Math.min(seen.due, renewAfter(exp, now));
  };
  if (node.sig && node.exp && typeof node.name === 'string') add(node.name, node.sig, node.exp);
  if (node.fileSig && node.fileExp && typeof node.fileName === 'string') add(node.fileName, node.fileSig, node.fileExp);
  for (const [k, v] of Object.entries(node)) {
    const cell = inCell || CELL.test(k);
    if (typeof v === 'string') {
      const u = !cell && URL_LINK.test(v) ? partsOf(v) : null;
      if (u) add(u.name, u.sig, u.exp);
    } else if (v && typeof v === 'object') walk(v, now, seen, cell);
  }
}

/** Cheap test on the raw text, so an answer without files is not walked. */
export const mayHoldLinks = (text) => typeof text === 'string'
  && (text.includes('"sig"') || text.includes('"fileSig"') || text.includes('&sig='));

/** Note the links of an answer. `source` = { path, body } when the request only READS and may
 *  be sent again; left out for a write. */
export function noteFileLinks(json, source = null) {
  const now = Date.now();
  const seen = { due: Infinity, changed: false };
  walk(json, now, seen);
  if (source && seen.due !== Infinity) {
    const key = source.path + (source.body ? ' ' + JSON.stringify(source.body) : '');
    sources.delete(key);
    sources.set(key, { ...source, page: pageNow(), at: now, due: seen.due, wait: 0 });
    if (sources.size > MAX_SOURCES) sources.delete(sources.keys().next().value);
  }
  if (seen.changed) { version += 1; listeners.forEach((fn) => fn()); }
}

/** The requests to repeat now. Those of a page that was left are forgotten. */
export function dueSources(now = Date.now()) {
  const page = pageNow();
  const out = [];
  for (const [key, s] of sources) {
    if (s.page !== page && !everyPage(s.path)) { sources.delete(key); continue; }
    if (now - s.at >= s.due && now >= s.wait) out.push({ key, path: s.path, body: s.body });
  }
  return out;
}

/** A repeated request failed: `gone` (no access, no such record) ends it, else wait 2 minutes. */
export function sourceFailed(key, gone) {
  if (gone) sources.delete(key);
  else if (sources.has(key)) sources.get(key).wait = Date.now() + 2 * MIN;
}

/** The link to use for a file object: the newest one this tab knows. */
export function freshLink(file) {
  const known = file?.name ? links.get(file.name) : null;
  if (!known) return file;
  if (Number(file.exp) > Number(known.exp) && Date.now() - known.at > known.due) return file;
  return { sig: known.sig, exp: known.exp };
}

/** The same for a ready-made address (a person's picture, an open document). */
export function freshFileUrl(url) {
  const own = typeof url === 'string' && URL_LINK.test(url) ? partsOf(url) : null;
  if (!own) return url;
  const l = freshLink(own);
  if (l.sig === own.sig) return url;
  const p = new URLSearchParams(url.slice(url.indexOf('?') + 1));
  p.set('sig', l.sig);
  p.set('exp', String(l.exp));
  return `${url.slice(0, url.indexOf('?'))}?${p}`;
}

export const subscribeFileLinks = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const fileLinksVersion = () => version;
