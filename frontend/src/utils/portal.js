// SPDX-License-Identifier: AGPL-3.0-or-later
// portal.js -- the ONLY way (besides SmartPortal) to render into a portal.
//
// T868/T872: a modal portalled straight to document.body closes its own parent.
// Panels built on SetupWindow (WidgetConfigPanel and friends) close on every
// pointerdown whose target is outside their own window UNLESS that target sits
// under a [data-portal] element -- so a bare createPortal call makes the first
// click INSIDE the modal read as a click outside the panel, and the whole
// configuration disappears. ~20 components had to remember the marker by hand;
// the ones that forgot only surfaced as bug reports.
//
// So the marker stops being something to remember: this helper mirrors
// createPortal's signature (node, container) and wraps the node in a marked
// div. eslint's no-restricted-imports keeps react-dom's createPortal reachable
// only from here and from SmartPortal.jsx, so a new modal cannot repeat the
// mistake -- it physically cannot reach the unmarked primitive.
//
// The wrapper carries NO styles on purpose: no position / z-index / transform
// means no new stacking context and no containing block, so children keeping
// their own `position: fixed; inset: 0` behave exactly as before the wrap.
//
// Usage:  return portal(<div className="fixed inset-0 ...">...</div>, document.body);
//         return portal(node, document.body, { keepDropdown: true });
//
// keepDropdown additionally marks the wrapper with data-dropdown-keep, which
// tells SmartPortal's click-away guard to ignore clicks inside -- needed when
// the modal is opened FROM an open SmartPortal dropdown that must stay open.
import { createElement } from 'react';
// eslint.config.js grants this file (and SmartPortal.jsx) the only exemption
// from the no-restricted-imports gate on createPortal.
import { createPortal } from 'react-dom';

export default function portal(node, container = document.body, opts = {}) {
  const props = { 'data-portal': '' };
  if (opts.keepDropdown) props['data-dropdown-keep'] = '';
  return createPortal(createElement('div', props, node), container || document.body);
}
