// SPDX-License-Identifier: AGPL-3.0-or-later
// state/streamReconnect.js -- T2569: the ONE reconnect rule of every live stream.
//
// EventSource does not tell why it failed, so a 401 looked like a lost network
// and a tab whose sign-in had ended reopened every stream on a fixed timer for
// ever. Every stream is opened here instead:
//   * after a failure it retries, a few times at its own pace, then ever slower
//     up to MAX_DELAY_MS;
//   * ONE shared check asks /api/auth/me whether the session still exists. Two
//     "no" answers at least CONFIRM_MS apart stop all retries. One is not
//     enough: during a restart another process can answer 401 for a moment
//     (T897, KL-252). Nothing here signs anybody out or leaves the page;
//   * coming back to the tab, the network returning, or a signed-in answer (in
//     this tab or another one) asks again and resumes.
import { apiFetch } from '../api/client';

export const CONFIRM_MS = 20_000;
export const MAX_DELAY_MS = 60_000;
const FAST_TRIES = 3;          // covers a deploy restart at the stream's own pace
const MIN_CHECK_GAP_MS = 5_000;

const _streams = new Set();
let _gone = false;             // confirmed: no session
let _doubtSince = 0;           // first "no" not yet confirmed
let _confirmTimer = null;
let _checking = false;
let _lastCheck = 0;
let _listening = false;

async function askSession() {
  try {
    const res = await apiFetch('/api/auth/me', { noOfflineReport: true, timeoutMs: 10_000 });
    if (res.status === 401) return 'none';
    return res.ok ? 'alive' : 'unknown';
  } catch {
    return 'unknown';   // "could not ask" is not "there is nobody"
  }
}

function clearDoubt() {
  _doubtSince = 0;
  clearTimeout(_confirmTimer);
  _confirmTimer = null;
}

async function check(force) {
  if (_checking || (!force && Date.now() - _lastCheck < MIN_CHECK_GAP_MS)) return;
  _checking = true;
  _lastCheck = Date.now();
  const answer = await askSession();
  _checking = false;
  if (answer === 'alive') { sessionAlive(); return; }
  if (answer !== 'none') { clearDoubt(); return; }
  if (_gone) return;
  if (_doubtSince && Date.now() - _doubtSince >= CONFIRM_MS) {
    clearDoubt();
    _gone = true;
    _streams.forEach(s => s.halt());
  } else if (!_doubtSince) {
    _doubtSince = Date.now();
    _confirmTimer = setTimeout(() => check(true), CONFIRM_MS);
  }
}

function sessionAlive() {
  clearDoubt();
  if (!_gone) return;
  _gone = false;
  _streams.forEach(s => s.resume());
}

// The person is back, or the network is: do not wait out the backoff.
function wake() {
  if (typeof document !== 'undefined' && document.visibilityState === 'hidden') return;
  if (!_streams.size) return;
  if (_gone) check(true);
  else _streams.forEach(s => s.resume());
}

function listenOnce() {
  if (_listening || typeof window === 'undefined' || !window.addEventListener) return;
  _listening = true;
  window.addEventListener('focus', wake);
  window.addEventListener('online', wake);
  if (typeof document !== 'undefined') document.addEventListener('visibilitychange', wake);
  // state/sessionHint.js: a signed-in answer, in this tab or another one.
  if (typeof BroadcastChannel !== 'undefined') {
    new BroadcastChannel('edablo-session').onmessage = () => { if (_gone) check(true); };
  }
}

/**
 * Open an EventSource that keeps itself open.
 *   url     string, or a function read at every (re)connect
 *   baseMs  the pause before the first retries
 *   listen  (es) => add the event listeners; called for every new EventSource
 *   onOpen / onDrop  optional
 * Returns { restart(), close() }. close() also cancels a pending retry.
 */
export function openStream({ url, baseMs = 5000, listen, onOpen, onDrop }) {
  let es = null;
  let timer = null;
  let failures = 0;
  let closed = false;

  const halt = () => { clearTimeout(timer); timer = null; failures = 0; };

  function connect() {
    clearTimeout(timer);
    timer = null;
    es?.close();
    es = null;
    if (closed || _gone) return;
    const source = new EventSource(typeof url === 'function' ? url() : url);
    es = source;
    listen?.(source);
    source.onopen = () => {
      const recovered = failures > 0;
      failures = 0;
      sessionAlive();
      onOpen?.();
      if (recovered) _streams.forEach(s => s.resume());   // the server is back for all of them
    };
    source.onerror = () => {
      source.close();
      if (es !== source) return;
      es = null;
      if (closed) return;
      failures += 1;
      onDrop?.();
      if (_gone) return;
      const delay = Math.min(baseMs * 2 ** Math.max(0, failures - FAST_TRIES), MAX_DELAY_MS);
      timer = setTimeout(connect, delay);
      if (!_doubtSince) check(false);
    };
  }

  const stream = {
    halt,
    // Only a stream that is waiting for a retry; an open or opening one is left alone.
    resume() { if (!closed && !es) { failures = 0; connect(); } },
    restart: connect,
    close() {
      closed = true;
      halt();
      es?.close();
      es = null;
      _streams.delete(stream);
      if (!_streams.size) clearDoubt();
    },
  };
  listenOnce();
  _streams.add(stream);
  connect();
  return stream;
}
