// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/scrollSectionIntoView.js (T248)
// Deterministic "align section header to the TOP of its scroll container".
//
// Why not scrollIntoView: it measures ONCE and animates from that stale
// snapshot, while async content ABOVE the target (linked tables, attachments,
// images) is still loading and shifting everything — so the deep-linked
// section landed somewhere slightly different on every open. This helper
// computes the target scrollTop against the KNOWN scroller and, when a settle
// window is requested, keeps re-correcting (instant, tolerance-gated) until
// the layout stops moving — cancelled the moment the user scrolls themselves.
//
// Returns a cancel() function.
export function scrollSectionIntoView(scroller, sectionId, {
  behavior = 'auto',     // first alignment: 'auto' (instant) or 'smooth'
  settleMs = 0,          // >0: keep correcting for this long after the first align
  intervalMs = 300,
  tolerancePx = 3,
} = {}) {
  if (!scroller || !sectionId) return () => {};
  let cancelled = false;
  let iv = null;

  const align = (b) => {
    if (cancelled || !scroller.isConnected) return;
    const el = scroller.querySelector('[data-section-id="' + sectionId + '"]');
    if (!el) return;
    const top = el.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop;
    const max = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
    const target = Math.max(0, Math.min(Math.round(top), max));
    if (Math.abs(scroller.scrollTop - target) > tolerancePx) scroller.scrollTo({ top: target, behavior: b });
  };

  const cancel = () => {
    cancelled = true;
    if (iv) clearInterval(iv);
    scroller.removeEventListener('wheel', cancel);
    scroller.removeEventListener('touchstart', cancel);
  };

  align(behavior);

  if (settleMs > 0) {
    // The user taking over scrolling wins immediately — no yank-back.
    scroller.addEventListener('wheel', cancel, { passive: true });
    scroller.addEventListener('touchstart', cancel, { passive: true });
    const started = Date.now();
    iv = setInterval(() => {
      if (Date.now() - started > settleMs) { cancel(); return; }
      align('auto');
    }, intervalMs);
  }

  return cancel;
}
