// SPDX-License-Identifier: AGPL-3.0-or-later
// state/toastHold.js -- T2591: messages of this window wait while the device preview is open.
//
// A toast of the window lay over the bottom of the device and looked like a part of the page
// in it. The preview holds them; Toast.jsx shows them, each with its full time, once it closes.
// The page inside the frame has its own copy of this module, so its messages are not held.
import { useSyncExternalStore } from 'react';

let holders = 0;
const listeners = new Set();
const emit = () => listeners.forEach(fn => fn());

/** Hold the toasts; returns the release (safe to call twice). */
export function holdToasts() {
  let mine = true;
  holders += 1; emit();
  return () => { if (mine) { mine = false; holders -= 1; emit(); } };
}
const subscribe = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
export const useToastsHeld = () => useSyncExternalStore(subscribe, () => holders > 0);
