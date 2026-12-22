// SPDX-License-Identifier: AGPL-3.0-or-later
// A click on a film puts the YouTube player in its place. Until then the page asks nothing from
// Google. Without this script the picture is a plain link to the film.
document.addEventListener('click', function (event) {
  var link = event.target.closest && event.target.closest('a[data-film]');
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  var player = document.createElement('iframe');
  player.src = 'https://www.youtube-nocookie.com/embed/' + link.dataset.film + '?autoplay=1&rel=0';
  player.title = link.title;
  player.allow = 'autoplay; encrypted-media; fullscreen; picture-in-picture';
  player.allowFullscreen = true;
  player.referrerPolicy = 'strict-origin-when-cross-origin';   // YouTube refuses a player that sends no referrer
  link.parentNode.classList.add('film-playing');
  link.replaceWith(player);
  player.focus();
});
