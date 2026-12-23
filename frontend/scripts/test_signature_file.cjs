#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2503: a new signature removes earlier signatures and nothing else (utils/signatureFile.js). */
const path = require('path');
const { pathToFileURL } = require('url');
let pass = 0, fail = 0;
const ok = (n, c, d) => { c ? pass++ : fail++; console.log((c ? 'PASS  ' : 'FAIL  ') + n + (c ? '' : '  => ' + JSON.stringify(d))); };
(async () => {
  const m = await import(pathToFileURL(path.join(__dirname, '../src/utils/signatureFile.js')).href);
  const when = new Date(2026, 11, 22, 10, 11, 12);   // the clock of the person who signs (T2523)
  const stored = (c, visible_name) => ({ name: 'Uq' + c + '_' + c.repeat(64) + '.png', visible_name, is_image: true });
  const sign = (c, d = when) => { const f = stored(c); return { ...f, visible_name: m.signatureName(f, d) }; };
  const names = l => l.map(f => f.visible_name);

  const sig = sign('a');
  ok('the name carries the mark', sig.visible_name === 'signature-2026-12-22-10-11-12-aaaaaaaaaaaa.png', sig);
  ok('a saved signature is recognised', m.isPadSignature(sig));
  ok('also fresh from the engine, without file details', m.isPadSignature({ name: sig.name, visible_name: sig.visible_name }));
  ok('no hash in the stored name = no mark, never a signature',
    m.signatureName({ name: 'x.png' }, when) === 'signature-2026-12-22-10-11-12.png' && !m.isPadSignature({ name: 'x.png', visible_name: sig.visible_name }));

  process.env.TZ = 'Europe/Berlin';
  const half = new Date('2026-12-22T23:30:05Z');
  ok('T2523: the time in the name is local, also over midnight', m.signatureName({ name: 'x.png' }, half) === 'signature-2026-12-23-00-30-05.png', m.signatureName({ name: 'x.png' }, half));

  const p1 = stored('b', 'front.png'), p2 = stored('c', 'IMG_2.jpg');
  const alike = stored('d', 'signature-2026-12-22-10-11-12.png');      // old signature or a photo: not certain
  const stolen = stored('e', sig.visible_name);                        // another picture under a marked name
  const pdf = { name: 'Uqf_' + 'f'.repeat(64) + '.pdf', visible_name: 'terms.pdf' };
  ok('replace: 2 photos + 1 signature -> the 2 photos', names(m.keptFiles([p1, sig, p2], 'replace')).join() === 'front.png,IMG_2.jpg');
  ok('replace: files that only look like a signature stay', m.keptFiles([alike, stolen, pdf, sig], 'replace').map(f => f.name).join() === [alike, stolen, pdf].map(f => f.name).join());
  ok('replace: every earlier signature goes', m.keptFiles([sig, sign('9')], 'replace').length === 0);
  ok('append: everything stays', m.keptFiles([p1, sig, p2], 'append').length === 3);
  const photo = { ...p1, sig: 's1', exp: 99, mime_type: 'image/png', size: 5 };
  ok('T2545: a kept file keeps its token and details', ['replace', 'append'].every(k => JSON.stringify(m.keptFiles([photo, sig], k)[0]) === JSON.stringify(photo)), m.keptFiles([photo], 'replace'));
  const navSrc = require('fs').readFileSync(path.join(__dirname, '../src/components/recordDesigner/constants.js'), 'utf8');
  const tabs = /^\s*signature:\s*\[([^\]]*)\]/m.exec(navSrc)?.[1] ?? '';
  ok('T2545: the setup offers no empty Title & frame tab', /'data'/.test(tabs) && !/'display'/.test(tabs), tabs);
  ok('an empty field', m.keptFiles([], 'replace').length === 0 && m.keptFiles(null, 'replace').length === 0 && m.pickSignature([]) === null);

  ok('shown: the signature, not a photo added later', m.pickSignature([sig, p1, stolen]) === sig);
  ok('shown: the newest of two', m.pickSignature([sig, sign('9')]).name.startsWith('Uq9'));
  ok('shown: an old unmarked signature before a photo', m.pickSignature([alike, p1]) === alike);
  ok('shown: otherwise the newest picture, as before', m.pickSignature([p1, p2, pdf]) === p2);
  ok('caption without the mark', m.signatureCaption(sig) === 'signature-2026-12-22-10-11-12.png' && m.signatureCaption(p1) === 'front.png');
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
