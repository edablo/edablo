// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/gen_fonts.cjs -- T967: write the two font blocks that cannot
// import a module, from src/theme/fonts.json.
//
// Pure node, no framework (house style, same shape as gen_icon_tags.cjs).
//
//   cd frontend && node scripts/gen_fonts.cjs           # rewrite the blocks
//   cd frontend && node scripts/gen_fonts.cjs --check   # fail if stale
//
// The --check mode is wired into edablo-lint, so a registry edit that was never
// regenerated fails the gate rather than shipping a font that sits in the menu
// and renders as Inter.
//
// Targets, both marked with @generated:fonts start/end:
//   src/index.css  @font-face pairs (latin + latin-ext), lazy by construction
//   index.html     pre-paint boot map, so a reload does not flash the old face
//
// The unicode ranges below are Google's standard latin / latin-ext split and
// are deliberately identical for every face: the browser picks a file per
// codepoint, so one face declaring a wider range than its neighbour would make
// Polish or German fall back inconsistently between fonts.
'use strict';
const fs = require('fs');
const path = require('path');

const FRONTEND = path.resolve(__dirname, '..');
const REGISTRY = path.join(FRONTEND, 'src/theme/fonts.json');
const CSS_FILE = path.join(FRONTEND, 'src/index.css');
// T1230: the pre-paint boot map moved OUT of index.html into public/prepaint.js
// so the document carries no inline <script> and CSP can run enforcing with a
// plain `script-src 'self'`. This generator follows it -- leaving it pointed at
// index.html would have re-inserted an inline block on the next run and quietly
// broken the policy.
const HTML_FILE = path.join(FRONTEND, 'public', 'prepaint.js');

const RANGE_LATIN =
  'U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, ' +
  'U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD';
const RANGE_LATIN_EXT =
  'U+0100-02BA, U+02BD-02C5, U+02C7-02D9, U+02DB-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, ' +
  'U+1E00-1EFF, U+20A0-20AB, U+20AD-20C0, U+2113, U+2C60-2C7F, U+A720-A7FF';

const CSS_START = '/* @generated:fonts start -- edit src/theme/fonts.json, then run scripts/gen_fonts.cjs */';
const CSS_END = '/* @generated:fonts end */';
const DEFAULT_START = '  /* @generated:font-default start -- edit src/theme/fonts.json, then run scripts/gen_fonts.cjs */';
const DEFAULT_END = '  /* @generated:font-default end */';
const HTML_START = '/* @generated:fonts start -- edit src/theme/fonts.json, then run scripts/gen_fonts.cjs */';
const HTML_END = '/* @generated:fonts end */';

function load() {
  const list = JSON.parse(fs.readFileSync(REGISTRY, 'utf8'));
  const seen = new Set();
  for (const f of list) {
    if (!f.id || !f.label || !f.stack) throw new Error('registry entry needs id, label and stack: ' + JSON.stringify(f));
    if (seen.has(f.id)) throw new Error('duplicate font id: ' + f.id);
    seen.add(f.id);
    if (f.system) continue;
    if (!f.family || !f.slug) throw new Error(f.id + ': a hosted face needs family and slug');
    if (!f.weight && !f.weights) throw new Error(f.id + ': needs weight [min,max] or weights [..]');
  }
  // T969: exactly one default. Zero would make the CSS declaration a guess and
  // DEFAULT_FONT fall back to whatever sorts first; two would make which one
  // wins depend on file order, which is the quietest kind of wrong.
  const defaults = list.filter(f => f.default);
  if (defaults.length !== 1) {
    throw new Error('registry needs exactly one entry with "default": true, found ' + defaults.length);
  }
  return list;
}

// One @font-face pair per weight: a variable face declares a range and ships a
// single file per subset, a static one ships a file per weight.
function faceBlocks(f) {
  const out = [];
  const units = f.weight
    ? [{ css: f.weight[0] + ' ' + f.weight[1], suffix: '' }]
    : f.weights.map(w => ({ css: String(w), suffix: '-' + w }));
  for (const u of units) {
    for (const pair of [['latin', RANGE_LATIN], ['latin-ext', RANGE_LATIN_EXT]]) {
      out.push(
        "@font-face { font-family: '" + f.family + "'; font-style: normal; font-weight: " + u.css + '; font-display: swap;\n' +
        "  src: url('/panel/fonts/" + f.slug + u.suffix + '-' + pair[0] + ".woff2') format('woff2');\n" +
        '  unicode-range: ' + pair[1] + '; }'
      );
    }
  }
  return out;
}

function cssBlock(list) {
  const lines = [
    CSS_START,
    '/* Self-hosted UI faces (T211/T220/T965). @font-face is lazy: a face is',
    '   downloaded only when --font-ui actually names it, so an option nobody',
    '   picks costs nobody a byte. Every face carries latin + latin-ext, which is',
    '   what keeps Polish and German from dropping into a fallback mid-word. */',
  ];
  for (const f of list.filter(x => !x.system)) lines.push.apply(lines, faceBlocks(f));
  lines.push(CSS_END);
  return lines.join('\n');
}

function htmlBlock(list) {
  const map = {};
  for (const f of list) map[f.id] = f.stack;
  return [
    HTML_START,
    '// Sets --font-ui before paint, so a reload does not flash the previous face.',
    '// T1923: the TENANT font, cached by state/tenantLook.js (no longer per user).',
    "(function(){try{var f=localStorage.getItem('edablo_tenant_font');var m=" + JSON.stringify(map) + // edablo-lint-allow-storage (emits pre-paint code, not app code)
      ";if(m[f]){document.documentElement.style.setProperty('--font-ui',m[f]);}}catch(e){}})();" +
      ' // edablo-lint-allow-storage (pre-paint: runs before any module; own try/catch)',
    HTML_END,
  ].join('\n');
}

function defaultBlock(list) {
  const f = list.find(x => x.default);
  return [
    DEFAULT_START,
    '  --font-ui: ' + f.stack + ';',
    DEFAULT_END,
  ].join('\n');
}

function splice(file, start, end, block) {
  const src = fs.readFileSync(file, 'utf8');
  const i = src.indexOf(start);
  const j = src.indexOf(end);
  if (i === -1 || j === -1 || j < i) {
    throw new Error(path.relative(FRONTEND, file) + ': @generated:fonts markers missing or out of order');
  }
  return { src: src, next: src.slice(0, i) + block + src.slice(j + end.length) };
}

function main() {
  const check = process.argv.includes('--check');
  const list = load();
  const targets = [
    { file: CSS_FILE, start: CSS_START, end: CSS_END, block: cssBlock(list) },
    { file: CSS_FILE, start: DEFAULT_START, end: DEFAULT_END, block: defaultBlock(list) },
    { file: HTML_FILE, start: HTML_START, end: HTML_END, block: htmlBlock(list) },
  ];

  let stale = 0;
  for (const t of targets) {
    const r = splice(t.file, t.start, t.end, t.block);
    const rel = path.relative(FRONTEND, t.file);
    if (r.src === r.next) continue;
    if (check) {
      console.error('gen_fonts: ' + rel + ' is stale (registry has ' + list.length + ' font(s))');
      stale++;
    } else {
      fs.writeFileSync(t.file, r.next);
      console.log('gen_fonts: wrote ' + rel);
    }
  }

  if (check) {
    if (stale) {
      console.error('gen_fonts: run `cd frontend && node scripts/gen_fonts.cjs` and commit the result.');
      process.exit(1);
    }
    console.log('gen_fonts: OK (' + list.length + ' font(s) in sync)');
  }
}

try {
  main();
} catch (err) {
  console.error('gen_fonts: ' + err.message);
  process.exit(1);
}
