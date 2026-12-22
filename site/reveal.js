/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* Reveal on scroll (T2383): an element appears once, when it comes into the window.
   style.css hides elements only under html.reveal, which this file sets, so a browser
   without the script shows the whole page. Loaded in <head>, before the first paint. */
(function () {
  if (!('IntersectionObserver' in window)) return;
  var ITEMS = 'section:not(.hero) h2, section:not(.hero) .section-lead, .video, .tile, .also, .widgets li';
  document.documentElement.classList.add('reveal');

  document.addEventListener('DOMContentLoaded', function () {
    var observer = new IntersectionObserver(function (entries) {
      var step = 0;
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        if (entry.boundingClientRect.bottom > 0) entry.target.style.transitionDelay = Math.min(step++, 4) * 90 + 'ms';
        entry.target.classList.add('shown');
        observer.unobserve(entry.target);
      });
      // the top margin counts everything above the window as seen: a menu link jumps over it
    }, { rootMargin: '100000px 0px -12% 0px' });
    document.querySelectorAll(ITEMS).forEach(function (el) { observer.observe(el); });
  });
})();
