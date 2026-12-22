#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/**
 * T2351 -- the user manual (docs/manual/en/) covers every type that has a picture
 * in docs/screenshots/manifest.json, or that the code ships. Each chapter names
 * what it covers in a first-line comment:   <!-- covers: view:kanban, ... -->
 * Also: no key covered twice or unknown, every chapter shows one of the pictures
 * of its keys, every relative link and image resolves (with its #anchor), and the
 * table of contents (README.md) lists every chapter.
 */
const fs = require('fs');
const path = require('path');
const { expectedKeys, IMPOSSIBLE } = require('../../backend/scripts/screenshots/catalog.cjs');

const ROOT = path.resolve(__dirname, '../..');
const MANUAL = path.join(ROOT, 'docs/manual/en');
const SHOTS = path.join(ROOT, 'docs/screenshots');

function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) return walk(p);
    return e.name.endsWith('.md') ? [p] : [];
  });
}

/** Text without code blocks and code spans: a link inside them is an example. */
const prose = (md) => md.replace(/^```[\s\S]*?^```/gm, '').replace(/`[^`\n]*`/g, 'code');
const links = (md) => [...prose(md).matchAll(/(!?)\[[^\]]*\]\(\s*<?([^)\s>]+)>?[^)]*\)/g)]
  .map((m) => ({ image: m[1] === '!', href: m[2] }));
/** GitHub's heading anchors. */
const anchors = (md) => new Set(md.replace(/^```[\s\S]*?^```/gm, '').split('\n')
  .filter((l) => /^#{1,6} /.test(l))
  .map((l) => l.replace(/^#+ /, '').trim().toLowerCase().replace(/[^\p{L}\p{N} _-]/gu, '').replace(/ /g, '-')));

/** pages: {relative path -> markdown}. exists(absolute) and read(absolute) for targets. */
function problems(expected, manifest, pages, exists, read) {
  const out = [];
  const claimed = new Map();
  const toc = new Set(links(pages['README.md'] || '').map((l) => path.normalize(l.href.split('#')[0])));
  if (!pages['README.md']) out.push('no README.md (table of contents)');
  for (const [rel, md] of Object.entries(pages)) {
    const here = path.join(MANUAL, path.dirname(rel));
    const shown = [];
    for (const { image, href } of links(md)) {
      if (/^[a-z][a-z0-9+.-]*:/i.test(href)) {
        if (image) out.push(`${rel}: image must be a relative file, not ${href}`);
        continue;
      }
      const [file, hash] = href.split('#');
      const target = file ? path.resolve(here, file) : path.join(MANUAL, rel);
      if (!exists(target)) { out.push(`${rel}: dead ${image ? 'image' : 'link'} ${href}`); continue; }
      if (hash && target.endsWith('.md') && !anchors(read(target)).has(hash)) out.push(`${rel}: dead anchor ${href}`);
      if (image && path.dirname(target) === SHOTS) shown.push(path.basename(target));
    }
    if (rel === 'README.md') continue;
    if (!toc.has(path.normalize(rel))) out.push(`${rel}: not in README.md`);
    const head = md.match(/^<!-- covers: ([^>]*?) -->/);
    if (!head) { out.push(`${rel}: first line must be <!-- covers: ... -->`); continue; }
    const keys = head[1].split(',').map((k) => k.trim()).filter(Boolean);
    const pictures = [];
    for (const k of keys) {
      if (!expected.includes(k)) { out.push(`${rel}: covers a type that does not exist: ${k}`); continue; }
      if (claimed.has(k)) out.push(`${k}: covered twice (${claimed.get(k)}, ${rel})`);
      claimed.set(k, rel);
      pictures.push(...(manifest.keys[k] || []));
    }
    if (pictures.length && !shown.some((f) => pictures.includes(f))) {
      out.push(`${rel}: shows none of the pictures of its types (${[...new Set(pictures)].join(', ')})`);
    }
  }
  for (const k of expected) if (!claimed.has(k)) out.push(`no chapter: ${k}`);
  return out;
}

let failed = 0;
const ok = (what, cond, detail) => {
  console.log(`${cond ? 'PASS' : 'FAIL'}  ${what}${cond ? '' : '\n      ' + detail}`);
  if (!cond) failed += 1;
};

const manifest = JSON.parse(fs.readFileSync(path.join(SHOTS, 'manifest.json'), 'utf8'));
const expected = [...new Set([...Object.keys(manifest.keys), ...expectedKeys(ROOT)])]
  .filter((k) => !IMPOSSIBLE[k]).sort();
const pages = Object.fromEntries(walk(MANUAL).map((p) => [path.relative(MANUAL, p), fs.readFileSync(p, 'utf8')]));
const exists = (p) => fs.existsSync(p);
const read = (p) => fs.readFileSync(p, 'utf8');
const found = problems(expected, manifest, pages, exists, read);
ok(`${expected.length} types in ${Object.keys(pages).length - 1} chapters`, found.length === 0,
  found.join('\n      ') + '\n      fix: write the chapter in docs/manual/en/ and link it from its README.md');

// The check itself has to be able to fail.
const catches = (what, args, text) => ok(`catches ${what}`, problems(...args).some((p) => p.includes(text)), 'nothing reported');
// A chapter that covers a type: one that covers none has no picture to lose.
const [first] = Object.keys(pages).filter((p) => p !== 'README.md' && expected.some((k) => manifest.keys[k] && pages[p].split('\n')[0].includes(k))).sort();
const without = Object.fromEntries(Object.entries(pages).filter(([p]) => p !== first));
const edit = (add) => ({ ...pages, [first]: pages[first] + add });
catches('a new type without a chapter', [[...expected, 'widget:brand_new'], manifest, pages, exists, read], 'no chapter: widget:brand_new');
catches('a removed chapter', [expected, manifest, without, exists, read], 'no chapter: ');
catches('a dead link', [expected, manifest, edit('\n[x](nothing-here.md)\n'), exists, read], 'dead link nothing-here.md');
catches('a missing image', [expected, manifest, edit('\n![x](../../../screenshots/nope.png)\n'), exists, read], 'dead image');
catches('a dead anchor', [expected, manifest, edit('\n[x](#no-such-heading)\n'), exists, read], 'dead anchor');
catches('a chapter without its picture', [expected, manifest, { ...pages, [first]: pages[first].replace(/!\[[^\]]*\]\([^)]*\)/g, '') }, exists, read], 'shows none of the pictures');
catches('a chapter missing from the contents', [expected, manifest, { ...pages, 'extra.md': '<!-- covers: -->\n' }, exists, read], 'extra.md: not in README.md');

// T2369: the demo draws new ids with every seed, so a recipe has to look things up by name.
const RECIPES = path.join(ROOT, 'backend/scripts/screenshots/recipes');
const FIXED_ID = /\bw_[0-9a-f]{12}\b|\bfield_2\d{4}\b|\b(?:sec|rel|tables|record-layouts)[_/\\]+1\d{3}\b/;
const fixedIds = (src) => src.split('\n').flatMap((l, i) => (FIXED_ID.test(l) ? [i + 1] : []));
const withIds = fs.readdirSync(RECIPES).flatMap((f) => fixedIds(read(path.join(RECIPES, f))).map((n) => `${f}:${n}`));
ok('no picture recipe holds an id of the demo tenant', !withIds.length, `${withIds.join(' ')}\n      fix: look it up by name (t.tableNamed, t.widget)`);
ok('catches a fixed id in a recipe', fixedIds("show('w_10c51142aaaa')\nshow('w_photo')").length === 1, 'nothing reported');

process.exit(failed ? 1 : 0);
