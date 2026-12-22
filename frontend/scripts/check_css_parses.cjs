#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// check_css_parses.cjs — parse gate for stylesheets (T976).
//
// Why this exists: index.css is the one file in the frontend with NO local
// validator. esbuild does not read CSS, the token gates only grep it, and
// eslint never sees it. The single thing that parses it is `npm run build` --
// i.e. CI, which is minutes away and after the push. On 7fa5a091 a comment
// appended one line below where the previous comment closed put four lines of
// prose inside the declaration block: every local check was green and the
// build died on "Missed semicolon".
//
// So: run postcss over the changed stylesheets, right where the other gates
// run. Parse ONLY -- no plugins, no Tailwind, no opinion about content. If
// postcss can read it, the build can.
//
// Usage:
//   node scripts/check_css_parses.cjs                 # changed *.css, else all
//   node scripts/check_css_parses.cjs src/index.css   # explicit files
// Non-.css arguments are ignored, so edablo-lint forwards its argument list
// unchanged.
//
// T1611: NOTHING TO CHECK IS NOT A RESULT. The run used to end at
// `if (!targets.length) process.exit(0)` -- no output at all -- so a clean tree
// and a gate that never ran looked identical, and `edablo-lint` (which forwards
// an argument list that is often empty or all .jsx) printed nothing where a
// verdict belonged. Now an empty selection falls through to EVERY stylesheet in
// frontend/src, and the run always says which of the three modes it used and
// how many files it read. There are two stylesheets in this tree, so the
// stronger fallback costs nothing.
//
// The ticket that reported this said edablo-lint "never sees CSS" in its
// changed-files mode. MEASURED, that is not so: with no .css arguments the run
// already fell back to the changed set, and a dirty index.css was caught both
// with no arguments and with a .jsx argument (verified with a real unclosed
// comment, exit 1). The defect was narrower and is worth stating exactly --
// silence when nothing had changed, not blindness.
const fs = require('fs');
const path = require('path');
const { execSync } = require('child_process');
const postcss = require('postcss');

// T1674: `--root` USED TO BE ACCEPTED AND SILENTLY IGNORED. These two were `const`
// resolved from __dirname, i.e. from where the SCRIPT lives, so
// `--root <any other tree>` produced a confident verdict about THIS tree instead:
// measured, `--root <empty directory>` printed "OK (2 stylesheet(s), whole tree)",
// character for character what a real pass prints, and the 2 was a TRUE count of
// the wrong tree. That is worse than a fabricated number -- nothing in it looks
// wrong. And it fails exactly where the flag is needed: `edablo-lint` passes
// --root to reach a session's WORKTREE (T1555), which is the one case that
// diverges from the script's own location. KL-701, KL-704.
let FE = path.resolve(__dirname, '..');
let DEV = path.resolve(FE, '..');

/** Re-point the gate at a tree given on the command line. Returns the root used. */
function useRoot(argv) {
  const i = argv.indexOf('--root');
  if (i < 0) return DEV;
  const given = argv[i + 1];
  if (!given || given.startsWith('--')) {
    console.error('check_css_parses: --root given with no path');
    process.exit(2);
  }
  DEV = path.resolve(given);
  FE = path.join(DEV, 'frontend');
  return DEV;
}

function changedStylesheets() {
  let out = '';
  for (const cmd of ['git diff --name-only HEAD -- frontend/src',
                     'git diff --cached --name-only -- frontend/src']) {
    // T1674: stdio drops the child's stderr. Without it a root that is not a
    // checkout buried this gate's own refusal under 90 lines of `git diff --help`,
    // which is how a clear message becomes an unread one.
    try { out += execSync(cmd, { cwd: DEV, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }); } catch { /* not a repo */ }
  }
  return [...new Set(out.split('\n').filter(f => f.endsWith('.css')))]
    .map(f => path.join(DEV, f));
}

// A caller may name a stylesheet relative to the repo root, to frontend/, or
// absolutely. Try each base rather than assuming one: assuming cost this gate
// its first outing, where every path missed and the run passed in silence.
function resolveTarget(arg) {
  if (path.isAbsolute(arg)) return arg;
  for (const base of [process.cwd(), DEV, FE]) {
    const p = path.resolve(base, arg);
    if (fs.existsSync(p)) return p;
  }
  return null;
}

function check(targets) {
  let failed = 0;
  for (const file of targets) {
    const css = fs.readFileSync(file, 'utf8');
    try {
      postcss.parse(css, { from: file });
    } catch (err) {
      failed++;
      const rel = path.relative(DEV, file);
      console.error('\ncheck_css_parses: stylesheet does not parse (T976)');
      console.error(`  ${rel}:${err.line || '?'}:${err.column || '?'} -- ${err.reason || err.message}`);
      const line = (err.line || 0) - 1;
      if (line >= 0) {
        const lines = css.split('\n');
        for (let i = Math.max(0, line - 2); i <= Math.min(lines.length - 1, line + 1); i++) {
          console.error(`   ${i === line ? '>' : ' '} ${String(i + 1).padStart(4)} | ${lines[i].slice(0, 110)}`);
        }
      }
      console.error('\n  Most often: text that was never opened as a comment (appended after');
      console.error('  a previous comment already closed), a missing semicolon, or an');
      console.error('  unbalanced brace. postcss is the parser vite build uses.');
    }
  }
  return failed;
}

// Every stylesheet under frontend/src -- the fallback when nothing was named
// and nothing changed.
function allStylesheets(dir = path.join(FE, 'src')) {
  const out = [];
  // T1674: a root with no frontend/src is not a tree without stylesheets, and
  // readdirSync would throw ENOENT where the caller deserves a sentence.
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules') continue;
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...allStylesheets(p));
    else if (entry.name.endsWith('.css')) out.push(p);
  }
  return out;
}

// Which stylesheets does an argument list select, and by which route? Exported
// so the choice can be TESTED -- the bug this fixes lived here, in the argument
// handling, while every existing assertion exercised the parser downstream of
// it. A gate can be correct and still never be handed a file.
function selectTargets(argv) {
  const exists = (f) => f && fs.existsSync(f);
  const named = argv.filter(a => a.endsWith('.css')).map(resolveTarget).filter(exists);
  if (named.length) return { mode: 'named', targets: named };
  const changed = changedStylesheets().filter(exists);
  if (changed.length) return { mode: 'changed vs HEAD', targets: changed };
  return { mode: 'whole tree', targets: allStylesheets().filter(exists) };
}

module.exports = { check, selectTargets, allStylesheets };

if (require.main === module) {
  const argv = process.argv.slice(2);
  const root = useRoot(argv);
  const { mode, targets } = selectTargets(argv);
  if (!targets.length) {
    // frontend/src always has stylesheets; finding none means the gate is
    // pointed somewhere wrong. Refusing is the honest answer -- exiting 0 here
    // is the very thing T1611 was about. T1674 names the tree, because until now
    // this branch was unreachable with --root: the flag never moved the search.
    console.error(`check_css_parses: no stylesheet under ${root} -- NOTHING CHECKED.`);
    console.error('    frontend/src always has stylesheets, so zero means the root is');
    console.error('    not a checkout -- not that the tree is clean.');
    process.exit(2);
  }
  if (check(targets)) process.exit(1);
  console.log(`check_css_parses: OK (${targets.length} stylesheet(s), ${mode})`);
}
