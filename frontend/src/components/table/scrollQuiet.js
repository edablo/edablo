// SPDX-License-Identifier: AGPL-3.0-or-later
// T2239: "has the pointer really moved since the page last scrolled?" for row and
// cell hover.
//
// A wheel scroll moves rows under a STILL cursor, and the browser fires
// mouseenter/mouseleave for every row and cell that passes -- and, once the
// scroll settles, a synthetic mousemove at the SAME screen position to refresh
// hover. TableGrid keeps the hovered row and the hovered expand-cell in state, so
// each of those events re-rendered the whole grid -- header, toolbar and every
// cell in the window -- for a highlight nobody asked for. Measured on sandbox
// (record page, five related-list tables, cursor resting over the page): those
// two states changed on most of 20 wheel steps, each one a full-table render.
//
// The CSS half (index.css, `html.edablo-scrolling`): the same rows also change
// their native :hover as they pass, and `transition-colors` turned each change
// into ~150 ms of per-frame repaints -- and every repainted frame re-runs
// Layerize for the WHOLE page (trace: Layerize 4.3 s of 6 s of scrolling; with
// row transitions off during the scroll the worst 4 s window fell 3.5 -> 1.9 s).
// So the class is set on the first scroll event and cleared on the first real
// pointer move, and while it is set rows switch hover without a transition.
//
// So hover SETS are dropped from the first scroll event until the pointer's
// screen position actually changes (the synthetic events keep it). Clearing a
// hover always goes through. One pair of capture-phase document listeners for
// the whole app, installed on first use; capture on document runs before React's
// root listener, so the flag is current when a handler asks.
let still = false;            // true: scrolled, pointer has not moved since
let lastX = null;
let lastY = null;
let installed = false;

function install() {
  if (installed || typeof document === 'undefined') return;
  installed = true;
  const root = document.documentElement;
  document.addEventListener('scroll', () => {
    if (still) return;
    still = true;
    root.classList.add('edablo-scrolling');
  }, { capture: true, passive: true });
  document.addEventListener('mousemove', (e) => {
    if (e.screenX !== lastX || e.screenY !== lastY) {
      if (lastX !== null && still) { still = false; root.classList.remove('edablo-scrolling'); }
      lastX = e.screenX; lastY = e.screenY;
    }
  }, { capture: true, passive: true });
}

// Installed when TableBody first loads, not on first hover: the class below has
// to be there from the FIRST scroll, before any row was ever hovered.
install();

// True while hover should be left alone: the page scrolled and the pointer has
// not genuinely moved since.
export function scrollingNow() {
  install();
  return still;
}

// A hover setter that does not SET while scrollingNow() (clearing still goes
// through). Cached per setter, so a React state setter -- stable for the life of
// its component -- always maps to the same wrapper and never changes identity.
const _quiet = new WeakMap();
export function quietHover(setter) {
  let w = _quiet.get(setter);
  if (!w) {
    w = (v) => { if (v != null && scrollingNow()) return; setter(v); };
    _quiet.set(setter, w);
  }
  return w;
}
