/* SPDX-License-Identifier: AGPL-3.0-or-later */
/* A button that copies the install command (T2553): only the command, not the comments around it. */
(function () {
  if (!navigator.clipboard) return;                 // no secure page, no clipboard: no button
  var command = document.querySelector('[data-copy]');
  if (!command) return;
  var button = document.createElement('button');
  button.type = 'button';
  button.className = 'copy';
  var label = 'Copy the command';
  button.textContent = label;
  button.setAttribute('aria-live', 'polite');
  var timer;
  function say(text) {
    button.textContent = text;
    clearTimeout(timer);
    timer = setTimeout(function () { button.textContent = label; }, 2500);
  }
  button.addEventListener('click', function () {
    navigator.clipboard.writeText(command.textContent).then(
      function () { say('Copied'); },
      function () {                                 // refused by the browser: select it instead
        getSelection().selectAllChildren(command);
        say('Selected: copy it with your keyboard');
      });
  });
  command.closest('.code').appendChild(button);
})();
