/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* A button under each text to copy (T2553): only that text, not the comments around it.
   data-copy="..." is the button's label; empty = the install command. */
(function () {
  if (!navigator.clipboard) return;                 // no secure page, no clipboard: no button
  document.querySelectorAll('[data-copy]').forEach(function (source) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'copy';
    var label = source.getAttribute('data-copy') || 'Copy the command';
    button.textContent = label;
    button.setAttribute('aria-live', 'polite');
    var timer;
    function say(text) {
      button.textContent = text;
      clearTimeout(timer);
      timer = setTimeout(function () { button.textContent = label; }, 2500);
    }
    button.addEventListener('click', function () {
      navigator.clipboard.writeText(source.textContent).then(
        function () { say('Copied'); },
        function () {                               // refused by the browser: select it instead
          getSelection().selectAllChildren(source);
          say('Selected: copy it with your keyboard');
        });
    });
    source.closest('.code').appendChild(button);
  });
})();
