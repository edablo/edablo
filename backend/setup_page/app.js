// SPDX-License-Identifier: AGPL-3.0-or-later
// The first-run page of an installation set up in the browser (backend/setup_room.py).
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  var LANG = { en: 'English', pl: 'Polski', de: 'Deutsch', es: 'Español', it: 'Italiano' };
  // The page people wait on with the log open beside it: said in their own language.
  var PREPARING = {
    en: ['Preparing your installation',
      'The database is being set up. This takes a few minutes. The page continues by itself.',
      'Next you need a setup code. It appears in the log of the container "panel" only at the end of the preparation. It is not there yet.'],
    pl: ['Przygotowujemy instalację',
      'Trwa zakładanie bazy danych. To potrwa kilka minut. Strona sama przejdzie dalej.',
      'Potem potrzebny będzie kod (SETUP CODE). Pojawi się w logu kontenera „panel” dopiero na końcu przygotowań. Teraz jeszcze go tam nie ma.'],
    de: ['Ihre Installation wird vorbereitet',
      'Die Datenbank wird eingerichtet. Das dauert einige Minuten. Die Seite geht von selbst weiter.',
      'Danach brauchen Sie einen Code (SETUP CODE). Er erscheint erst am Ende der Vorbereitung im Log des Containers „panel“. Jetzt ist er noch nicht da.'],
    es: ['Preparando su instalación',
      'Se está creando la base de datos. Tarda unos minutos. La página continúa sola.',
      'Después necesitará un código (SETUP CODE). Aparece en el registro del contenedor «panel» solo al final de la preparación. Todavía no está ahí.'],
    it: ['Prepariamo la tua installazione',
      'Il database è in preparazione. Ci vogliono alcuni minuti. La pagina prosegue da sola.',
      'Dopo ti servirà un codice (SETUP CODE). Appare nel log del container "panel" solo alla fine della preparazione. Adesso non c\'è ancora.']
  };
  // The real certificate is there, and the browser still says "Not secure": it remembers the warning the
  // reader accepted until it is closed. No header or setting of ours ends that (measured in Chromium).
  var STILL_WARNS = {
    en: 'Your server has its real certificate now, so this connection is secure. If the browser still says "Not secure", '
      + 'it only remembers the warning you accepted: in a private (incognito) window the words are gone at once, and here '
      + 'they go away when you close the whole browser after the setup and open it again.',
    pl: 'Serwer ma już prawdziwy certyfikat, więc to połączenie jest bezpieczne. Jeśli przeglądarka nadal pokazuje „Niezabezpieczona”, '
      + 'to tylko pamięta wcześniejsze ostrzeżenie: w oknie prywatnym (incognito) napisu od razu nie ma, a tutaj zniknie, '
      + 'gdy po zakończeniu zamkniesz całą przeglądarkę i otworzysz ją ponownie.',
    de: 'Ihr Server hat jetzt sein echtes Zertifikat, diese Verbindung ist also sicher. Wenn der Browser noch „Nicht sicher“ anzeigt, '
      + 'merkt er sich nur die Warnung, die Sie akzeptiert haben: In einem privaten Fenster (Inkognito) ist der Hinweis sofort weg, '
      + 'und hier verschwindet er, wenn Sie nach der Einrichtung den ganzen Browser schließen und wieder öffnen.',
    es: 'Su servidor ya tiene su certificado real, así que esta conexión es segura. Si el navegador sigue mostrando «No es seguro», '
      + 'solo recuerda la advertencia que usted aceptó: en una ventana privada (de incógnito) el aviso desaparece enseguida, y aquí '
      + 'desaparece cuando, al terminar, cierra todo el navegador y lo abre de nuevo.',
    it: 'Il tuo server ora ha il suo certificato vero, quindi questa connessione è sicura. Se il browser mostra ancora "Non sicuro", '
      + 'ricorda solo l\'avviso che hai accettato: in una finestra privata (in incognito) la scritta sparisce subito, e qui '
      + 'sparisce quando, a configurazione finita, chiudi tutto il browser e lo riapri.'
  };
  var sent = null;          // {email, password} of an accepted submission, kept in memory only
  var formShown = false;
  var moving = false;
  var confirmed = 0;        // when the address was confirmed on this page
  var failures = 0;         // polls in a row without an answer

  function myLanguage(texts) {
    var mine = (navigator.language || 'en').slice(0, 2).toLowerCase();
    return texts[mine] ? mine : 'en';
  }
  // Only when the server itself reached THIS address with a certificate everybody trusts.
  function certificateNote(a) {
    var good = !!a && a.trust === 'trusted' && a.url === window.location.origin;
    if (good === !$('still-warns').hidden) { return; }      // no change: a screen reader says it once
    var mine = myLanguage(STILL_WARNS);
    $('still-warns').lang = mine;
    $('still-warns').textContent = good ? STILL_WARNS[mine] : '';
    $('still-warns').hidden = !good;
  }
  function show(view) {
    $('v-wait').hidden = view !== 'wait';
    $('v-address').hidden = view !== 'address';
    $('v-form').hidden = view !== 'form';
  }
  function wait(title, text, extra, go, lang) {
    $('v-wait').lang = lang || 'en';
    $('wait-extra').className = 'box ' + (lang ? 'grey' : 'amber');      // grey: good to know, nothing is wrong
    $('wait-title').textContent = title;
    $('wait-text').textContent = text;
    $('wait-extra').hidden = !extra;
    $('wait-extra').textContent = extra || '';
    $('wait-go').hidden = !go;
    document.querySelector('#v-wait .dots').hidden = !!go;      // nothing is loading: it is the reader's turn
    if (go) { $('wait-go').textContent = go.label; $('wait-go').onclick = go.run; }
    show('wait');
  }
  function fieldError(name, text) {
    var el = $('e-' + name), input = $(name);
    if (el) { el.hidden = !text; el.textContent = text || ''; }
    if (input) { input.classList.toggle('bad', !!text); }
  }
  function clearErrors() {
    ['code0', 'code', 'company', 'email', 'password', 'password2', 'domain'].forEach(function (n) { fieldError(n, ''); });
    $('form-error').hidden = true;
  }
  function formError(text) {
    $('form-error').hidden = !text;
    $('form-error').textContent = text || '';
  }
  function api(method, path, body) {
    var opt = { method: method, cache: 'no-store', credentials: 'same-origin' };
    if (body) { opt.headers = { 'Content-Type': 'application/json' }; opt.body = JSON.stringify(body); }
    return fetch(path, opt).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j }; });
    });
  }
  function go(url) {
    if (moving) { return; }
    moving = true;
    window.location.href = url;
  }

  // ── plain HTTP: no form here, only the way to the secure address ───────────
  // The secure address is the host THIS page was opened at. The server is not asked where
  // to go: before anybody has shown the setup code it knows no address it could vouch for.
  function insecure(state) {
    var a = state.address || {};
    var outer = a.trust === 'external' && a.url;      // the proxy in front has its own certificate
    var url = outer ? a.url : 'https://' + window.location.hostname;
    wait('One step before you continue',
      'The rest happens over an encrypted connection.',
      outer ? '' : 'Your browser will warn you, because this new server made its own certificate. If the address below '
        + 'is the one your provider shows, continue ("Advanced", in Safari "Show Details").',
      { label: 'Open ' + url, run: function () { go(url + '/'); } });
  }

  // ── HTTPS ──────────────────────────────────────────────────────────────────
  function fillLanguages(list) {
    var sel = $('language');
    if (sel.options.length) { return; }
    (list || ['en']).forEach(function (code) {
      var o = document.createElement('option');
      o.value = code; o.textContent = LANG[code] || code;
      sel.appendChild(o);
    });
    var mine = (navigator.language || 'en').slice(0, 2).toLowerCase();
    if ((list || []).indexOf(mine) >= 0) { sel.value = mine; }
  }
  function domainRecord(state) {
    var a = state.address || {};
    $('domain-part').hidden = !a.ip;
    if (!a.ip) { return; }
    var name = ($('domain').value || '').trim().toLowerCase() || 'your domain';
    $('domain-record').textContent = '';
    var t = document.createElement('span');
    t.textContent = 'At the company where you bought the domain, add this DNS record, then press the button: ';
    var c = document.createElement('code');
    c.textContent = name + '   ' + (a.ip.indexOf(':') >= 0 ? 'AAAA' : 'A') + '   ' + a.ip;
    $('domain-record').appendChild(t);
    $('domain-record').appendChild(c);
    $('suggest').hidden = !a.suggest;
    $('suggest-name').textContent = a.suggest || '';
  }
  function secure(state) {
    certificateNote(state.address);
    if (sent) { return creating(state); }
    if (state.phase === 'preparing') {
      var mine = myLanguage(PREPARING);
      wait(PREPARING[mine][0], PREPARING[mine][1], PREPARING[mine][2], null, mine);
      return;
    }
    if (state.phase === 'creating') {
      wait('Almost there', 'An account is being created on this server right now.');
      return;
    }
    var a = state.address || {};
    if (a.confirm) {
      if ($('v-address').hidden) {
        $('here').textContent = window.location.hostname;
        show('address');
        $('code0').focus();
      }
      return;
    }
    if (confirmed && a.trust === 'pending' && Date.now() - confirmed < 100000) { return certificate(false); }
    fillLanguages(state.languages);
    domainRecord(state);
    if (!formShown) { formShown = true; show('form'); $($('code').value ? 'company' : 'code').focus(); }
    else { show('form'); }
    if (state.error) { formError('The account could not be created: ' + state.error); }
  }
  // The address is confirmed and the server is getting its certificate. While it changes,
  // the page may lose the connection; when the new certificate is the server's own again,
  // only opening the page anew brings the browser's question back.
  function certificate(lost) {
    wait('Securing the connection',
      'Your server is getting a certificate for this address. This takes up to a minute.',
      lost ? 'The connection was interrupted. Open the page again. If the browser cannot open it yet, wait a minute '
        + 'and reload. It may warn a second time: check the address and continue as before.' : '',
      lost ? { label: 'Open the page again', run: function () { go(window.location.origin + '/'); } } : null);
  }
  function creating(state) {
    if (state && state.phase === 'ready' && state.error) {
      sent = null;
      $('submit').disabled = false;
      show('form');
      formError('The account could not be created: ' + state.error);
      return;
    }
    wait('Creating your account', 'Your workspace is being built. This takes about a minute.');
  }
  function signIn() {
    var who = sent;
    if (!who) { go('/panel/'); return; }
    var form = new URLSearchParams();
    form.set('username', who.email); form.set('password', who.password);
    fetch('/api/auth/login', { method: 'POST', body: form, credentials: 'same-origin', cache: 'no-store' })
      .then(function () { sent = null; go('/panel/'); })
      .catch(function () { sent = null; go('/panel/'); });
  }
  function waitForPanel() {
    wait('Starting edablo', 'Your account exists. The panel is starting.');
    fetch('/api/health', { cache: 'no-store' }).then(function (r) {
      if (r.status === 200) { signIn(); } else { setTimeout(waitForPanel, 2000); }
    }).catch(function () { setTimeout(waitForPanel, 2000); });
  }

  function tick() {
    if (moving) { return; }
    api('GET', '/api/setup/state').then(function (r) {
      if (r.status === 404 || (r.status === 200 && r.body.phase === 'done')) {
        // The room is closed: an owner exists.
        if (sent) { waitForPanel(); } else { go('/panel/'); }
        return;
      }
      if (r.status !== 200) { if (sent) { waitForPanel(); return; } throw new Error('state'); }
      failures = 0;
      if (r.body.secure) { secure(r.body); } else { insecure(r.body); }
      setTimeout(tick, 2000);
    }).catch(function () {
      if (sent) { waitForPanel(); return; }
      failures += 1;
      if (confirmed && !formShown) { certificate(failures >= 5); }
      setTimeout(tick, 3000);
    });
  }

  $('address-form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    clearErrors();
    var code = $('code0').value;
    if (!code.trim()) { fieldError('code0', 'Enter the setup code.'); return; }
    $('address-submit').disabled = true;
    api('POST', '/api/setup/address', { code: code }).then(function (r) {
      $('address-submit').disabled = false;
      if (r.status !== 200) { fieldError('code0', r.body.error || 'Something went wrong. Try again.'); return; }
      $('code').value = code;          // the same page and the same address: no need to type it twice
      confirmed = Date.now();
      certificate(false);
    }).catch(function () { $('address-submit').disabled = false; fieldError('code0', 'The server did not answer. Try again.'); });
  });
  $('form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    clearErrors();
    var f = { code: $('code').value, company: $('company').value.trim(), language: $('language').value,
              email: $('email').value.trim(), password: $('password').value };
    var bad = false;
    if (!f.code.trim()) { fieldError('code', 'Enter the setup code.'); bad = true; }
    if (f.password !== $('password2').value) { fieldError('password2', 'The two passwords are not the same.'); bad = true; }
    if (bad) { return; }
    $('submit').disabled = true;
    api('POST', '/api/setup/create', f).then(function (r) {
      if (r.status === 202) { sent = { email: f.email, password: f.password }; creating(null); return; }
      $('submit').disabled = false;
      if (r.status === 422 && r.body.fields) {
        Object.keys(r.body.fields).forEach(function (k) { fieldError(k, r.body.fields[k]); });
      } else if (r.status === 403) {
        fieldError('code', r.body.error || 'That is not the setup code.');
      } else {
        formError(r.body.error || 'Something went wrong. Try again.');
      }
    }).catch(function () { $('submit').disabled = false; formError('The server did not answer. Try again.'); });
  });
  $('domain-open').addEventListener('click', function () {
    $('domain-box').hidden = !$('domain-box').hidden;
    if (!$('domain-box').hidden) { $('domain').focus(); }
  });
  $('domain').addEventListener('input', function () {
    api('GET', '/api/setup/state').then(function (r) { if (r.status === 200) { domainRecord(r.body); } });
  });
  $('domain-check').addEventListener('click', function () {
    clearErrors();
    if (!$('code').value.trim()) { fieldError('code', 'Enter the setup code first.'); return; }
    var name = $('domain').value.trim().toLowerCase();
    $('domain-check').disabled = true;
    api('POST', '/api/setup/domain', { code: $('code').value, domain: name }).then(function (r) {
      $('domain-check').disabled = false;
      if (r.status === 403) { fieldError('code', r.body.error); return; }
      if (r.status !== 200) { fieldError('domain', r.body.error || 'That did not work.'); return; }
      fieldError('domain', '');
      $('domain-record').textContent = r.body.ready
        ? 'It works. Opening ' + r.body.url + ' (enter the setup code there again).'
        : 'The record is right. The certificate is on its way; this page moves to ' + r.body.url + ' when it is there.';
      var again = function () {
        api('POST', '/api/setup/domain', { code: $('code').value, domain: name }).then(function (x) {
          if (x.status === 200 && x.body.ready) { go(x.body.url + '/'); } else { setTimeout(again, 4000); }
        }).catch(function () { setTimeout(again, 4000); });
      };
      if (r.body.ready) { go(r.body.url + '/'); } else { setTimeout(again, 4000); }
    }).catch(function () { $('domain-check').disabled = false; fieldError('domain', 'The server did not answer.'); });
  });

  tick();
})();
