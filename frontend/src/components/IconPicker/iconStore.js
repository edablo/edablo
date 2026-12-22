// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/iconStore.js
// AUD-06: module-level cache for the full lucide icon library.
// The library lives in iconLibrary.js and is loaded ONLY via the dynamic
// import below, so the ~900 KB icon set drops out of the critical path.
// loadIconLib() is kicked off eagerly at module evaluation, so the chunk
// downloads in parallel with app startup; after the one-time load every
// read is synchronous (sidebar/header icons never flicker on navigation).
// Components subscribe via useSyncExternalStore(subscribeIconLib, getIconLib).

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

// Eager kickoff: start fetching the icon chunk as soon as the app boots.
loadIconLib().catch(() => { /* retried lazily by components */ });
