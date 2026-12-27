// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/iconStore.js
// AUD-06: module-level cache for the full lucide icon library.
// The library lives in iconLibrary.js and is loaded ONLY via the dynamic
// import below, so the ~900 KB icon set drops out of the critical path.
// T2647: it is loaded when an icon outside iconCore.js is drawn, or the picker
// opens. A browser that once needed it for a page keeps loading it at the start
// (SEEN_KEY), so those icons are not later than they were; after the one-time load
// every read is synchronous (sidebar/header icons never flicker on navigation).
// Components subscribe via useSyncExternalStore(subscribeIconLib, getIconLib).

import { readRaw, writeRaw } from '../../utils/storage';

const SEEN_KEY = 'edablo_icon_library';

let lib = null;       // { icons, namespace } once loaded
let promise = null;
const listeners = new Set();

export function getIconLib() {
  return lib;
}

export function loadIconLib() {
  if (lib) return Promise.resolve(lib);
  if (!promise) {
    promise = import('./iconLibrary.js')
      .then((m) => {
        lib = m;
        listeners.forEach((fn) => { try { fn(); } catch { /* noop */ } });
        return m;
      })
      .catch((err) => {
        promise = null; // allow retry on next call (transient network)
        throw err;
      });
  }
  return promise;
}

export function subscribeIconLib(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** A page draws an icon outside the core: load the library now, and early next time. */
export function needIconLib() {
  writeRaw(SEEN_KEY, '1');
  loadIconLib().catch(() => { /* asked again by the next icon drawn */ });
}

if (readRaw(SEEN_KEY)) loadIconLib().catch(() => { /* asked again by the next icon drawn */ });
