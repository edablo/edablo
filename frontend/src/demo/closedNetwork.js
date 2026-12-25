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
// window.__demoNetwork counts what happened, for the proof: `passed` (static
// files really fetched), `answered` (kept in the browser), `refused`.
import { previewRespond, setClosedLayer } from '../api/previewData';

const API = /^\/api(\/|$)/;      // the panel's API: never a static file, whatever it ends in
const STATIC = /\.(?:js|mjs|css|json|woff2?|ttf|png|jpe?g|gif|svg|webp|ico|webmanifest|txt|map)$/i;

export function isStaticRequest(url, method, here) {
  if (String(method || 'GET').toUpperCase() !== 'GET') return false;
  if (url.origin !== here.origin) return false;
  if (API.test(url.pathname)) return false;
  return STATIC.test(url.pathname);
}

export function installClosedNetwork(win = window) {
  if (win.__demoNetwork) return win.__demoNetwork;
  const log = { passed: [], answered: [], refused: [] };
  win.__demoNetwork = log;
  setClosedLayer(true);
  const realFetch = win.fetch.bind(win);

  win.fetch = (input, init = {}) => {
    const isReq = typeof input === 'object' && input !== null && 'url' in input;
    const method = String(init.method || (isReq ? input.method : 'GET') || 'GET').toUpperCase();
    let url;
    try { url = new URL(isReq ? input.url : String(input), win.location.href); } catch {
      log.refused.push(String(input));
      return Promise.reject(new TypeError('The demo page sends nothing out.'));
    }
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
