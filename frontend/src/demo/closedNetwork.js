// SPDX-License-Identifier: AGPL-3.0-or-later
// demo/closedNetwork.js -- T2601 S2: the public demo page sends nothing out.
//
// IMPORT THIS FIRST in the demo entry. It replaces the browser's own ways of
// talking to a server BEFORE any other module can use them:
//   fetch            a same-origin GET of a static file passes (the program
//                    files and the demo's data files). Every other same-origin
//                    request is answered from memory by api/previewData.js,
//                    whose closed layer answers an empty success for whatever
//                    the sample data does not hold. Another host: refused.
//   XMLHttpRequest   refused (the panel uses it for uploads only)
//   EventSource, WebSocket   never connect
//   sendBeacon       sends nothing
//
// WHY HERE and not in api/client.js alone: 21 places in the panel call fetch
// directly, and the next one written will not know about a demo. A page that
// is open to everyone must not depend on every caller remembering it. The
// Content-Security-Policy of demo.html is the second wall (no other host at
// all, so no map tiles and no remote pictures).
//
// PICTURES AND LINKS. An <img>, a link or a frame asks the server without fetch,
// so the same rule is applied where an element GETS its address (src, href,
// data, poster): a picture of the template (the panel asks /api/file or
// /api/thumbnail for the name tplfile.<template>.<file>) is turned into its
// static copy <base>/files/<template>/<file>; any other API address is left
// off the element, so the browser never asks for it.
//
// window.__demoNetwork counts what happened, for the proof: `passed` (static
// files really fetched), `answered` (kept in the browser), `refused`.
import { previewRespond, setClosedLayer, closedUnheld, closedFile } from '../api/previewData';

const API = /^\/api(\/|$)/;      // the panel's API: never a static file, whatever it ends in
const STATIC = /\.(?:js|mjs|css|json|woff2?|ttf|png|jpe?g|gif|svg|webp|ico|webmanifest|txt|map|pdf|csv)$/i;

export function isStaticRequest(url, method, here) {
  if (String(method || 'GET').toUpperCase() !== 'GET') return false;
  if (url.origin !== here.origin) return false;
  if (API.test(url.pathname)) return false;
  return STATIC.test(url.pathname);
}

// The static copy of a template's picture, or null when `url` is not one.
const TPL_FILE = /^tplfile\.([a-z0-9][a-z0-9_-]{0,63})\.([a-z0-9][a-z0-9-]{0,80}\.(?:jpg|png|webp|pdf|csv))$/;
export function templateFileAddress(url, base) {
  if (url.pathname !== '/api/file' && url.pathname !== '/api/thumbnail') return null;
  const m = TPL_FILE.exec(url.searchParams.get('name') || '');
  return m ? `${base}/files/${m[1]}/${m[2]}` : null;
}

// T2662: a file the visitor added (a signature, a photo): its copy in the tab's memory.
const keptFileAddress = (url) => (/^\/api\/(file|thumbnail)$/.test(url.pathname) && closedFile(url.searchParams.get('name'))?.url) || null;

// What an element may be given as its address: the value itself, the static
// copy of a template picture, or '' for an API address nothing here can answer.
export function elementAddress(value, here, base) {
  let url;
  try { url = new URL(String(value), here.href); } catch { return value; }
  if (url.origin !== here.origin || !API.test(url.pathname)) return value;
  return templateFileAddress(url, base) || keptFileAddress(url) || '';
}

const ADDRESS_ATTRS = ['src', 'href', 'data', 'poster'];
function closeElements(win, log, base) {
  const fix = (value) => {
    const out = elementAddress(value, win.location, base);
    if (out === '' && value !== '') log.refused.push(`ELEMENT ${String(value).split('?')[0]}`);
    return out;
  };
  const E = win.Element && win.Element.prototype;
  if (!E || !E.setAttribute) return;
  const setAttribute = E.setAttribute;
  E.setAttribute = function (name, value) {
    return setAttribute.call(this, name, ADDRESS_ATTRS.includes(String(name).toLowerCase()) ? fix(value) : value);
  };
  const props = [['HTMLImageElement', 'src'], ['HTMLAnchorElement', 'href'], ['HTMLIFrameElement', 'src'], ['HTMLEmbedElement', 'src'],
    ['HTMLObjectElement', 'data'], ['HTMLSourceElement', 'src'], ['HTMLVideoElement', 'poster'], ['HTMLMediaElement', 'src']];
  for (const [cls, prop] of props) {
    const proto = win[cls] && win[cls].prototype;
    const d = proto && Object.getOwnPropertyDescriptor(proto, prop);
    if (!d || !d.set) continue;
    Object.defineProperty(proto, prop, { ...d, set(value) { d.set.call(this, fix(value)); } });
  }
}

// T2626: the file viewer opens or downloads through window.open. A file of a
// template gets its static copy (a PDF or picture opens, anything else is saved
// under its own name); any other API address stays closed; a link of the page
// itself (a website, a map) opens as before.
function closeOpen(win, log, base) {
  const realOpen = win.open ? win.open.bind(win) : null;
  win.open = (address = '', ...rest) => {
    let url;
    try { url = new URL(String(address), win.location.href); } catch { return null; }
    if (url.origin !== win.location.origin || !API.test(url.pathname)) return realOpen ? realOpen(address, ...rest) : null;
    const kept = keptFileAddress(url);
    if (kept) return realOpen ? realOpen(kept, ...rest) : null;
    const copy = templateFileAddress(url, base);
    if (!copy) { log.refused.push(`OPEN ${url.pathname}`); return null; }
    log.passed.push(copy);
    if (/\.(?:pdf|jpg|png|webp)$/.test(copy)) return realOpen ? realOpen(copy, ...rest) : null;
    const a = win.document.createElement('a');
    a.href = copy; a.download = url.searchParams.get('filename') || copy.split('/').pop();
    win.document.body.appendChild(a); a.click(); a.remove();
    return null;
  };
}

export function installClosedNetwork(win = window) {
  if (win.__demoNetwork) return win.__demoNetwork;
  const log = { passed: [], answered: [], refused: [], unheld: closedUnheld };
  win.__demoNetwork = log;
  setClosedLayer(true);
  const realFetch = win.fetch.bind(win);
  const base = `/${String(win.location.pathname || '').split('/').filter(Boolean)[0] || 'demo'}`;
  closeElements(win, log, base);
  closeOpen(win, log, base);

  win.fetch = (input, init = {}) => {
    const isReq = typeof input === 'object' && input !== null && 'url' in input;
    const method = String(init.method || (isReq ? input.method : 'GET') || 'GET').toUpperCase();
    let url;
    try { url = new URL(isReq ? input.url : String(input), win.location.href); } catch {
      log.refused.push(String(input));
      return Promise.reject(new TypeError('The demo page sends nothing out.'));
    }
    const copy = method === 'GET' && url.origin === win.location.origin ? templateFileAddress(url, base) : null;
    if (copy) { log.passed.push(copy); return realFetch(copy); }
    const kept = method === 'GET' && keptFileAddress(url) ? closedFile(url.searchParams.get('name')) : null;
    if (kept) { log.answered.push('GET kept file'); return Promise.resolve(new Response(kept.blob, { status: 200 })); }
    if (isStaticRequest(url, method, win.location)) { log.passed.push(url.pathname); return realFetch(input, init); }
    if (url.origin !== win.location.origin) {
      log.refused.push(url.href);
      return Promise.reject(new TypeError('The demo page sends nothing out.'));
    }
    log.answered.push(`${method} ${url.pathname}`);
    const body = typeof init.body === 'string' ? init.body : undefined;
    return Promise.resolve(previewRespond(url.pathname + url.search, { method, body }));
  };

  class ClosedXHR {
    open(method, url) { log.refused.push(`XHR ${method} ${url}`); }
    setRequestHeader() {}
    addEventListener() {}
    removeEventListener() {}
    abort() {}
    send() { throw new TypeError('The demo page sends nothing out.'); }
  }
  ClosedXHR.prototype.upload = { addEventListener() {}, removeEventListener() {} };
  win.XMLHttpRequest = ClosedXHR;

  // A stream that never opens: no error event either, so nothing retries.
  class ClosedStream {
    constructor(url) { log.answered.push(`STREAM ${String(url).split('?')[0]}`); this.readyState = 0; this.url = String(url); }
    addEventListener() {}
    removeEventListener() {}
    close() { this.readyState = 2; }
    send() {}
  }
  ClosedStream.CONNECTING = 0; ClosedStream.OPEN = 1; ClosedStream.CLOSED = 2;
  win.EventSource = ClosedStream;
  win.WebSocket = ClosedStream;
  try { win.navigator.sendBeacon = (url) => { log.refused.push(`BEACON ${url}`); return false; }; } catch { /* read-only in some browsers: CSP still stops it */ }
  return log;
}

installClosedNetwork();
