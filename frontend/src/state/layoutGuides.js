// SPDX-License-Identifier: AGPL-3.0-or-later
// state/layoutGuides.js — the Designer's "layout guides" switch (widget outlines and
// every insert point), ONE value for the whole app.
//
// T2305: the switch used to live as three separate useState copies -- the Topbar
// button (DesignerLayoutTools), the page canvas (InterfacePage) and the form /
// record-layout designer (RecordLayoutDesigner) -- kept in step only by the
// `edablo:show-borders` window event. An event reaches the components that are
// mounted WHEN it fires. A Multi-step form that switches to Edit mounts its
// designer later, starts at `false`, and showed no guides until the designer
// toggled the button off and on again (tester #48). The same gap left the Topbar
// button lit and a freshly opened page without guides. A value that is READ at
// mount cannot be missed, so the copies read this store instead of listening.

import { useSyncExternalStore } from 'react';

let _on = false;
const listeners = new Set();

export function getLayoutGuides() { return _on; }

export function setLayoutGuides(on) {
  on = !!on;
  if (_on === on) return;
  _on = on;
  listeners.forEach((l) => { try { l(); } catch { /* a listener must not stop the others */ } });
}

function subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); }

export function useLayoutGuides() {
  return useSyncExternalStore(subscribe, getLayoutGuides, getLayoutGuides);
}
