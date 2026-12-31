// SPDX-License-Identifier: AGPL-3.0-or-later
// A click on a film opens the YouTube player in a large window over the page: YouTube chooses the
// quality of the picture by the size of the player. Until then the page asks nothing from Google.
// Without this script, or in an old browser, the picture is a plain link to the film.
// One source, copied by site/build.py to site/ and to frontend/src/demo/ (the demo page). A link may bring
// its own words (data-watch, data-close) and a button under the film: data-try with the address data-try-href.
document.addEventListener('click', function (event) {
  var link = event.target.closest && event.target.closest('a[data-film]');
  if (!link || !window.HTMLDialogElement || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  var box = document.createElement('dialog');
  box.className = 'film-box';
  box.setAttribute('aria-label', link.title);

  var bar = document.createElement('div');
  bar.className = 'film-bar';
  var title = document.createElement('b');
  title.textContent = link.title;
  var there = document.createElement('a');
  there.href = link.href;
  there.target = '_blank';
  there.rel = 'noopener';
  there.textContent = link.dataset.watch || 'Watch on YouTube';
  there.addEventListener('click', function () { box.close(); });   // not two films at once
  var close = document.createElement('button');
  close.type = 'button';
  close.textContent = link.dataset.close || 'Close';
  close.addEventListener('click', function () { box.close(); });
  bar.append(title, there, close);

  var player = document.createElement('iframe');
  player.src = 'https://www.youtube-nocookie.com/embed/' + link.dataset.film + '?autoplay=1&rel=0';
  player.title = link.title;
  player.allow = 'autoplay; encrypted-media; fullscreen; picture-in-picture';
  player.allowFullscreen = true;
  player.referrerPolicy = 'strict-origin-when-cross-origin';   // YouTube refuses a player that sends no referrer

  box.append(bar, player);
  if (link.dataset.try) {      // the film is not the thing itself: under it the way to the live one
    var foot = document.createElement('div');
    foot.className = 'film-foot';
    var live = document.createElement('a');
    live.href = link.dataset.tryHref;
    live.textContent = link.dataset.try;
    live.addEventListener('click', function () { box.close(); });
    foot.append(live);
    box.classList.add('film-box-try');
    box.append(foot);
  }
  box.addEventListener('click', function (e) { if (e.target === box) box.close(); });   // beside the film
  box.addEventListener('close', function () { box.remove(); link.focus(); });           // the film stops with it
  document.body.append(box);
  box.showModal();
  close.focus();      // not the player: a page of another server keeps every key, Escape too
});
