// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/panelSize.js — T1284: remembered size for a drag-resizable panel.
//
// One copy of the load/save pair, not one per panel. BacklogPanel grew its own
// in T855; the Health list needed the identical thing, and two copies of a
// storage read is exactly the debt this codebase says to merge rather than
// repeat. The clamping belongs here too: a stored width from a wider screen, or
// a hand-edited key, must not come back smaller than the panel can render.
//
// localStorage, not session: a panel the user widened because its rows are long
// is still long tomorrow. Reads and writes go through utils/storage, which owns
// the guard -- a browser with site data blocked falls back to the default size
// instead of throwing on open.
import { readJSON, writeJSON } from './storage';

export function makePanelSize(key, { minW, minH, defaultW, defaultH }) {
  const load = () => {
    const s = readJSON(key, null);
    if (s && Number.isFinite(s.w) && Number.isFinite(s.h)) {
      return { w: Math.max(minW, s.w), h: Math.max(minH, s.h) };
    }
    return { w: defaultW, h: defaultH };
  };
  const save = (s) => writeJSON(key, s);
  return { load, save };
}
