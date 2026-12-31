#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_file_links.cjs -- T2615: a page left open keeps its file links alive.
 * Runs the REAL src/state/fileLinks.js on a clock moved by hand, against a small server that
 * signs like backend/file_tokens.py (quarter-hour windows, 45..60 minutes).
 */
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'state', 'fileLinks.js'), 'utf8').replace(/^export /gm, '');   // anchor-slice-ok: pure module without imports, run on an injected clock
let fails = 0;
const ok = (label, cond, extra) => { if (!cond) fails++; console.log((cond ? 'PASS ' : 'FAIL ') + label + (cond ? '' : '  -> ' + JSON.stringify(extra))); };

const MIN = 60_000;
const T0 = 1_790_000_123_000;
function tab(skew = 0) {
  const c = { now: T0, page: '/panel/a' };
  const m = new Function('Date', 'window', src + '\nreturn { noteFileLinks, dueSources, sourceFailed, freshLink, freshFileUrl, mayHoldLinks, subscribeFileLinks, fileLinksVersion };')(
    { now: () => c.now + skew }, { location: { get pathname() { return c.page; } } });
  return Object.assign(c, m);
}
const sign = (now) => { const w = 900; const exp = (Math.floor(now / 1000 / w) + 4) * w; return { sig: 's' + exp, exp }; };
const alive = (l, now) => Number(l.exp) * 1000 > now;
const row = (now, name = 'a.pdf') => ({ list: [{ Id: 1, Files: [{ name, visible_name: 'x.pdf', ...sign(now) }] }] });
const PATH = '/api/baserow/tables/5/data?limit=50';

for (const [title, skew] of [['right clock', 0], ['computer clock 3 h ahead', 180 * MIN], ['computer clock 50 min ahead', 50 * MIN], ['computer clock 3 h behind', -180 * MIN]]) {
  const c = tab(skew);
  const first = row(c.now).list[0].Files[0];
  c.noteFileLinks(row(c.now), { path: PATH });
  let dead = 0, asked = 0;
  for (let i = 0; i < 12 * 60; i++) {   // twelve hours, a tick a minute
    c.now += MIN;
    for (const s of c.dueSources()) { asked++; c.sourceFailed(s.key, true); c.noteFileLinks(row(c.now), { path: s.path, body: s.body }); }
    if (!alive(c.freshLink(first), c.now)) dead++;
  }
  ok(`12 hours open, ${title}: the first row always gives a living link`, dead === 0, dead);
  ok(`  ... with few requests (${asked})`, asked >= 12 && asked <= 70, asked);
}
{
  const c = tab();
  c.noteFileLinks(row(c.now), { path: PATH });
  const l1 = c.freshLink({ name: 'a.pdf' });
  c.now += 16 * MIN; c.noteFileLinks(row(c.now), { path: PATH });
  ok('a reload of the rows after 16 minutes keeps the address (browser copy)', c.freshLink({ name: 'a.pdf' }).sig === l1.sig);
  ok('an unknown file keeps its own link', c.freshLink({ name: 'b', sig: 'x', exp: 1 }).sig === 'x');
}
{
  const c = tab();
  c.noteFileLinks(row(c.now));
  c.now += 40 * MIN;
  ok('a write is never sent again', c.dueSources().length === 0);
  c.noteFileLinks(row(c.now), { path: PATH });
  c.noteFileLinks({ map: { k: { avatarUrl: `/api/file?name=p.png&inline=true&sig=${sign(c.now).sig}&exp=${sign(c.now).exp}` } } }, { path: '/api/auth/users-map' });
  c.page = '/panel/b'; c.now += 40 * MIN;
  ok('after leaving the page only the people are asked for again', c.dueSources().map(s => s.path).join() === '/api/auth/users-map');
}
{
  const c = tab();
  const url = (now) => `/api/file?name=p.png&inline=true&sig=${sign(now).sig}&exp=${sign(now).exp}`;
  const old = url(c.now); let drawn = 0; c.subscribeFileLinks(() => drawn++);
  c.noteFileLinks({ avatarUrl: old }, { path: '/api/auth/me' });
  ok('the first links draw nothing twice', drawn === 0);
  c.now += 40 * MIN; c.noteFileLinks({ avatarUrl: url(c.now) }, { path: '/api/auth/me' });
  ok('a picture address gets the new link', c.freshFileUrl(old).includes(sign(c.now).sig) && c.freshFileUrl(old).includes('inline=true'), c.freshFileUrl(old));
  ok('renewed links draw the pictures again', drawn === 1 && c.fileLinksVersion() === 1, drawn);
  ok('an open Office document gets the new link too', c.freshFileUrl(old.replace('/api/file', '/api/preview')).startsWith('/api/preview?name=p.png') && c.freshFileUrl(old.replace('/api/file', '/api/preview')).includes(sign(c.now).sig));
  ok('other addresses stay', c.freshFileUrl('https://x/y.png') === 'https://x/y.png' && c.freshFileUrl(null) === null);
}
{
  const c = tab();
  c.noteFileLinks(row(c.now), { path: PATH });
  c.now += 36 * MIN;
  const [s] = c.dueSources();
  c.sourceFailed(s.key, false);
  ok('offline: not asked again at once', c.dueSources().length === 0);
  c.now += 3 * MIN; ok('offline: asked again after two minutes', c.dueSources().length === 1);
  c.sourceFailed(s.key, true); c.now += 60 * MIN;
  ok('access lost: never asked again, and the link has run out', c.dueSources().length === 0 && !alive(c.freshLink({ name: 'a.pdf' }), c.now));
}
{
  const c = tab();
  c.noteFileLinks({ widgets: [{ config: { fileName: 'logo.png', fileSig: 'q', fileExp: sign(c.now).exp } }] }, { path: '/api/page-config/a' });
  ok('a picture of the page setup is known', c.freshLink({ name: 'logo.png', sig: 'z', exp: 1 }).sig === 'q');
  for (let i = 0; i < 200; i++) c.noteFileLinks(row(c.now, 'f' + i), { path: PATH + i });
  c.now += 40 * MIN;
  ok('at most 80 requests are kept', c.dueSources().length === 80, c.dueSources().length);
  ok('text without links is not walked', !c.mayHoldLinks('{"list":[]}') && c.mayHoldLinks(JSON.stringify(row(c.now))));
}
{
  const c = tab();
  const typed = '/api/file?name=t.png&sig=typed&exp=' + sign(c.now).exp;
  c.noteFileLinks({ list: [{ id: 1, field_7: typed, field_8: [{ value: typed }] }] }, { path: PATH });
  ok('an address typed into a cell is not a link of ours (T2734)', c.freshLink({ name: 't.png', sig: 'own', exp: 1 }).sig === 'own');
  c.noteFileLinks({ avatarUrl: typed }, { path: '/api/auth/me' });
  ok('the same address outside a cell is', c.freshLink({ name: 't.png', sig: 'own', exp: 1 }).sig === 'typed');
}
console.log(fails ? `\nFAILED: ${fails}` : '\nall passed');
process.exit(fails ? 1 : 0);
