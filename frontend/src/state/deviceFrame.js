// SPDX-License-Identifier: AGPL-3.0-or-later
// state/deviceFrame.js -- T2591: "am I the page INSIDE the device preview?"
//
// The preview (components/DevicePreview.jsx) shows the panel in a same-origin
// iframe. Two things are shared with the window around it unless somebody cuts
// them: sessionStorage (interface mode, draft flag, open snapshot) and the
// server session (View-As). The storage and the history are cut in
// public/prepaint.js, block 0, because that is the only code that runs before
// any module reads them. Everything that would change the mode or View-As asks
// isDeviceFrame() and refuses.
//
// Import-free on purpose: state/interfaceView.js and api/system.js both need it.
export const FRAME_ATTR = 'data-device-frame';
export const FRAME_PREFIX = 'edablo_frame:';      // same literal in public/prepaint.js
export const FRAME_PARAM = 'device_frame';      // same literal in public/prepaint.js
/** Sent to the iframe element on every move inside it; `detail`: is there a step back. */
export const FRAME_STEP = 'device-frame-step';  // same literal in public/prepaint.js

const inFrame = (() => {
  try { return !!window.frameElement?.hasAttribute(FRAME_ATTR); } catch { return false; }
})();
export const isDeviceFrame = () => inFrame;

/** A media query as a touch device would answer it. The width parts stay: inside
 *  the frame they are already true for the frame. */
const TRUE = '(min-width: 0px)';
const FALSE = '(max-width: 0px)';
export function touchQuery(query) {
  return String(query).replace(/\(\s*(?:any-)?(?:hover|pointer)\s*:\s*(none|hover|coarse|fine)\s*\)/g,
    (m, value) => (value === 'coarse' || (value === 'none' && m.includes('hover')) ? TRUE : FALSE));
}

function patchRules(rules) {
  for (const rule of rules || []) {
    if (rule.media) {
      const next = touchQuery(rule.media.mediaText);
      if (next !== rule.media.mediaText) rule.media.mediaText = next;
    }
    if (rule.cssRules?.length) patchRules(rule.cssRules);
  }
}
function patchSheet(sheet) {
  try { patchRules(sheet?.cssRules); } catch { /* a sheet of another origin: none today */ }
}

/** A frame on a computer still reports a mouse, so `(hover: none)` rules and
 *  Tailwind's `hover:` classes would answer for the computer. Called once from
 *  main.jsx before the first render; does nothing outside the frame. */
export function installTouchVariant() {
  if (!inFrame) return;
  const native = window.matchMedia.bind(window);
  window.matchMedia = (q) => native(touchQuery(q));
  for (const s of document.styleSheets) patchSheet(s);
  // The styles of a lazily loaded chunk arrive later as a <link>.
  document.addEventListener('load', (e) => { if (e.target?.tagName === 'LINK') patchSheet(e.target.sheet); }, true);
}
