#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * check_use_before_define.cjs (T1339) -- the LOCAL half of the TDZ bug class.
 *
 * check_import_cycles.cjs (T792) already guards one shape of "Cannot access X
 * before initialization": a module reading an imported binding while it
 * initialises, inside an import cycle. This gate guards the other shape, which
 * that one deliberately excludes -- a name used ABOVE its own `const`/`let` in
 * the SAME scope.
 *
 * Why it earns a gate (T711 S5 / a63362ca): the Timeline widget's
 *     useEffect(() => { ... count ... }, [rows, bars, zoom, count]);
 * sat six lines above `const count = ...`. A hook's dependency ARRAY is
 * evaluated where the hook is called, so every render threw ReferenceError and
 * the widget rendered nothing at all -- on dev AND on main. Nothing caught it:
 * `no-undef` does not fire (the name IS declared, just lower), vite builds it
 * happily (runtime, not syntax), and the browser only says `Cannot access 'Be'
 * before initialization` after minification. Third TDZ in that one file in four
 * days is what turned "document it" into "gate it".
 *
 * LEXICAL POSITION, NOT EXECUTION ORDER -- this is the whole subtlety, and the
 * reason this is a RATCHET and not a hard rule. eslint flags a reference that
 * appears before the declaration in the source; most such references sit inside
 * function bodies that run long afterwards (`_jsonOrThrow` in api/baserow.js)
 * and can never throw. The dangerous subset is the one evaluated DURING
 * initialisation: a hook dependency array, a module-level call argument, a
 * default parameter. eslint cannot tell those apart, so freezing today's 48 as
 * debt and failing anything NEW is the honest shape -- the same bargain
 * check_color_tokens / check_icon_sizes / check_file_size already strike.
 *
 * Measured 2026-09-03 over 581 files: 48 hits, 9 of them in
 * widgets/Timeline/index.jsx -- i.e. the file that actually broke is also the
 * densest. Burn that one down first; its cost is proven, three times over.
 *
 * The narrower variant is NOT an option, and this was measured rather than
 * assumed: `{variables:false, classes:true}` reports 0 hits across src and stays
 * SILENT on the pre-fix Timeline. The cheap setting that would pass today is
 * blind to exactly the bug it would exist to catch.
 *
 * Usage:
 *   node frontend/scripts/check_use_before_define.cjs --root DIR [files...]
 *     Only the files passed are judged, each against its own baseline entry, so
 *     one session is never blocked by another's debt (same rule as T801).
 *   node frontend/scripts/check_use_before_define.cjs --root DIR
 *     T1612: no files means the WHOLE TREE, with a count. It used to mean
 *     "nothing checked" AND exit 0 -- the one answer a caller cannot act on.
 *   ... --write-baseline     re-burn the baseline from the whole tree
 *
 * Exit: 0 = no file exceeds its baseline, 1 = at least one does, 2 = setup.
 */
'use strict';
const fs = require('fs');
const path = require('path');

const RULE = 'no-use-before-define';
const OPTS = { variables: true, functions: false, classes: false };
const BASELINE_REL = 'backend/scripts/use_before_define_baseline.txt';

const argv = process.argv.slice(2);
let root = null, writeBaseline = false;
const files = [];
for (let i = 0; i < argv.length; i++) {
  if (argv[i] === '--root') { root = argv[++i]; continue; }
  if (argv[i] === '--write-baseline') { writeBaseline = true; continue; }
  files.push(argv[i]);
}
root = path.resolve(root || path.resolve(__dirname, '..', '..'));
const FRONT = path.join(root, 'frontend');

let ESLint;
try { ({ ESLint } = require(path.join(FRONT, 'node_modules', 'eslint'))); }
catch { console.error('check_use_before_define: eslint not resolvable -- skipping'); process.exit(0); }

function loadBaseline() {
  const p = path.join(root, BASELINE_REL);
  const map = new Map();
  if (!fs.existsSync(p)) return map;
  for (const line of fs.readFileSync(p, 'utf8').split('\n')) {
    const t = line.trim();
    if (!t || t.startsWith('#')) continue;
    const m = t.match(/^(\d+)\s+(.+)$/);
    if (m) map.set(m[2], Number(m[1]));
  }
  return map;
}

// Repo-root-relative -> frontend-relative, which is how the baseline is keyed
// (same convention as color_tokens_baseline.txt).
function toFrontRel(p) {
  const abs = path.isAbsolute(p) ? p : path.resolve(process.cwd(), p);
  const rel = path.relative(FRONT, abs);
  return rel.startsWith('..') ? null : rel.split(path.sep).join('/');
}

async function countIn(targets) {
  const eslint = new ESLint({
    cwd: FRONT,
    overrideConfig: [{ files: ['**/*.{js,jsx}'], rules: { [RULE]: ['error', OPTS] } }],
  });
  const results = await eslint.lintFiles(targets);
  const per = new Map();
  for (const r of results) {
    const rel = toFrontRel(r.filePath);
    if (!rel) continue;
    const hits = r.messages.filter(m => m.ruleId === RULE);
    if (hits.length) per.set(rel, hits);
  }
  return per;
}

(async () => {
  if (writeBaseline) {
    const per = await countIn(['src/**/*.{js,jsx}']);
    const rows = [...per.entries()].map(([f, h]) => [h.length, f]).sort((a, b) => b[0] - a[0] || a[1].localeCompare(b[1]));
    const head = [
      '# Names used above their own const/let, per file (T1339).',
      '# Format: <count> <path relative to frontend/>',
      '# This is DEBT, not permission. edablo-lint fails a file that exceeds its',
      '# number; a file that drops below it should be locked in here',
      '# (check_use_before_define.cjs --write-baseline).',
      '# Most entries are harmless (a name read inside a function that runs later).',
      '# The ones that BITE are evaluated during initialisation -- a hook dependency',
      '# array, a module-level call argument. eslint cannot tell them apart, so the',
      '# ratchet freezes what exists and refuses what is new. Burn down',
      '# widgets/Timeline/index.jsx first: it broke three times in four days.',
      '',
    ].join('\n');
    fs.writeFileSync(path.join(root, BASELINE_REL), head + rows.map(([n, f]) => `${n} ${f}`).join('\n') + '\n');
    console.log(`check_use_before_define: baseline written -- ${rows.reduce((a, r) => a + r[0], 0)} hit(s) in ${rows.length} file(s)`);
    return;
  }

  // T1612: NO FILES USED TO MEAN NO CHECK, AND SAID SO WHILE EXITING 0. This
  // printed "nothing checked" and returned success -- honest in its text and
  // dishonest in its exit code, which is literally the shape of KL-682 ("nothing
  // checked reads like a pass"), inside the gate that exists to catch shapes.
  // A caller reading the exit code, which is what edablo-lint and CI do, could
  // not tell it apart from a clean run over 646 files.
  //
  // `--root .` on its own now means the whole tree, matching check_file_size
  // (T1608) and check_function_size, which stand beside this one in the same
  // edablo-lint invocation: three gates, one answer to the same input.
  const base = loadBaseline();
  const wholeTree = files.length === 0;
  let targets, per;
  if (wholeTree) {
    per = await countIn(['src/**/*.{js,jsx}']);
    // The union with the baseline matters in the OTHER direction: a file whose
    // hits dropped to zero is absent from `per`, and it is exactly the file whose
    // baseline entry should now be tightened.
    targets = [...new Set([...per.keys(), ...base.keys()])]
      .filter(f => fs.existsSync(path.join(FRONT, f)));
  } else {
    targets = files.map(toFrontRel).filter(Boolean).filter(f => /\.(js|jsx)$/.test(f))
      .filter(f => fs.existsSync(path.join(FRONT, f)));
    // Still a refusal when a caller NAMED files and none of them is frontend JS:
    // that is a caller who asked the wrong gate, and a silent 0 taught them
    // nothing. Only the empty-argument case means "the whole tree".
    if (!targets.length) {
      console.log('check_use_before_define: no frontend .js/.jsx among the %d path(s) given -- nothing checked'.replace('%d', String(files.length)));
      process.exit(2);
    }
    per = await countIn(targets);
  }
  let failed = 0;
  for (const f of targets) {
    const hits = per.get(f) || [];
    const cap = base.get(f) || 0;
    if (hits.length > cap) {
      failed++;
      console.log(`check_use_before_define: FAIL -- ${f} has ${hits.length} use-before-define (baseline ${cap})`);
      for (const h of hits) console.log(`    ${f}:${h.line}  ${h.message}`);
    } else if (hits.length < cap) {
      console.log(`check_use_before_define: ${f} improved (${hits.length} < ${cap}) -- lock it in with --write-baseline`);
    }
  }
  if (failed) {
    console.log([
      '',
      '  A name read ABOVE its own const/let throws only if that read happens',
      '  while the scope initialises -- and a hook dependency array is exactly',
      '  such a read. That is how the Timeline widget rendered nothing on dev',
      '  and on main for a day (a63362ca): `useEffect(..., [.., count])` sat six',
      '  lines above `const count`. Move the declaration ABOVE its first use.',
      '  If the read genuinely runs later (inside a function body), it is safe --',
      '  but prefer moving it anyway; the next reader cannot tell at a glance.',
    ].join('\n'));
    process.exit(1);
  }
  console.log(`check_use_before_define: OK (${targets.length} file(s) checked, ${base.size} baselined${wholeTree ? ', whole tree' : ''})`);
})().catch(e => { console.error('check_use_before_define: ' + e.message); process.exit(2); });
