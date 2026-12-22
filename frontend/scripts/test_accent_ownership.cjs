#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1684 -- who owns the application's accent.
 *
 * Source-shape assertions, and said so plainly: they cannot prove the colour
 * reaches the screen. What they CAN do is hold the ownership boundary, which is
 * the thing that broke -- a navigation component owning an app-wide colour, so
 * that unmounting the navigation (kiosk) left the accent to boot alone.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
let pass = 0; let fail = 0;
const ok = (what, cond, detail) => {
  if (cond) { pass += 1; console.log('PASS ', what); }
  else { fail += 1; console.log('FAIL ', what, '--', detail); }
};
const read = (...p) => fs.readFileSync(path.join(SRC, ...p), 'utf8');

const sidebar = read('components', 'Sidebar.jsx');
const layout = read('components', 'Layout.jsx');
const theme = read('state', 'accentTheme.js');

// ── the boundary that broke ────────────────────────────────────────────────
ok('Sidebar no longer applies the app-wide accent',
   !/applyAccentTheme\s*\(/.test(sidebar),
   'a navigation component owning an app-wide colour is the defect this ticket exists for');
ok('and no longer persists it',
   !/storeAccentColor\s*\(/.test(sidebar) && !/storeSidebarColor\s*\(/.test(sidebar),
   'boot reads that cache; if only the sidebar writes it, a kiosk profile never gets one');
ok('the owner is mounted by Layout, which survives kiosk',
   /useAccentTheme\s*\(/.test(layout),
   'Topbar and BottomNav are already unmounted in kiosk; the accent must not depend on chrome');
ok('and the owner applies the accent',
   /applyAccentTheme\(accent \?\? color/.test(theme),
   'matching the NAME alone also matches its own definition in this very file');

// ── the two rules that a rewrite would quietly drop ────────────────────────
// No source SLICING here (T1655): cutting the file at `export function ...`
// breaks the day that declaration moves, and the size ratchets are what move it.
// Counting occurrences answers the same questions and survives a reshuffle.
{
  const count = (re) => (theme.match(re) || []).length;
  ok('the override is cleared UNCONDITIONALLY (T938)',
     /setAccent\(d\?\.accentColor \|\| null\)/.test(theme),
     'an `if (d.accentColor)` leaves a REMOVED override in place forever, and passes every happy-path test');
  ok('the boot cache is written from the authoritative value',
     /storeAccentColor\(d\?\.accentColor \|\| null\)/.test(theme)
     && /storeSidebarColor\(d\?\.color \|\| null\)/.test(theme), '');
  // The preview must not touch the cache. Rather than slicing out the preview
  // block, assert each writer is CALLED EXACTLY ONCE in the whole module -- a
  // second call could only be the preview path, which is the thing forbidden.
  ok('the cache is written from exactly one place, so a CANCELLED preview cannot poison the next boot (T100)',
     count(/storeAccentColor\(/g) === 2 && count(/storeSidebarColor\(/g) === 2,
     `storeAccentColor x${count(/storeAccentColor\(/g)}, storeSidebarColor x${count(/storeSidebarColor\(/g)} `
     + '(one definition + one call each)');
  ok('the owner re-reads on a setup save',
     /addEventListener\('edablo:menu-changed'/.test(theme),
     'matching the NAME alone also matches the removeEventListener in the cleanup');
  ok('both live-preview channels are listened to',
     /addEventListener\('edablo:color-changed'/.test(theme) && /addEventListener\('edablo:accent-changed'/.test(theme),
     'and the HANDLERS exist, not just the names in a cleanup call');
  ok('each preview channel has a handler that sets state',
     /const onColor = /.test(theme) && /const onAccent = /.test(theme), '');
}

// ── the sidebar keeps its OWN hue ──────────────────────────────────────────
ok('the sidebar still reads the stored sidebar colour for its own chrome',
   /getStoredSidebarColor\s*\(/.test(sidebar),
   'one tone per world -- the sidebar chrome is deliberately NOT the app accent');
ok('and still owns its own tone, which was never app-wide',
   /storeSidebarTone\s*\(/.test(sidebar), '');

// ── no second owner ────────────────────────────────────────────────────────
{
  const callers = [];
  for (const dir of ['components', 'state', 'pages', 'widgets', 'hooks']) {
    const base = path.join(SRC, dir);
    if (!fs.existsSync(base)) continue;
    const walk = (d) => {
      for (const e of fs.readdirSync(d, { withFileTypes: true })) {
        const p = path.join(d, e.name);
        if (e.isDirectory()) walk(p);
        else if (/\.jsx?$/.test(e.name) && /applyAccentTheme\s*\(/.test(fs.readFileSync(p, 'utf8'))) {
          callers.push(path.relative(SRC, p));
        }
      }
    };
    walk(base);
  }
  ok('applyAccentTheme has exactly ONE caller, and it is the owner module',
     callers.length === 1 && callers[0].endsWith('accentTheme.js'),
     `callers: ${JSON.stringify(callers)} -- two owners would race and the loser would be silent`);
}

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
