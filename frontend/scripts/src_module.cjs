#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * src_module.cjs (T1655) -- load a frontend ES module for a node harness.
 *
 * WHY THIS EXISTS. Thirty-six harnesses reach into `frontend/src` by reading the
 * file and cutting it up with a text anchor -- `export const X`, or a named
 * comment block. Measured 2026-09-12: split one of those modules in two and 36
 * of them fail, and SIX OF SEVEN failures say "not found", not "syntax error".
 * The anchor is the defect, not the syntax: the harness assumes the declaration
 * is spelled one particular way, so any seam that moves it -- the seam the size
 * ratchets themselves force -- takes the harness with it.
 *
 * The repair is to LISTEN TO THE `from` CLAUSE INSTEAD OF CUTTING IT OUT. A
 * re-export already says where the symbol went; following it costs less than
 * guessing, and keeps working when the file is split again.
 *
 * ONE module, required by many harnesses -- never a seven-line copy per harness.
 * Thirty-six copies of `export * from` handling is thirty-six places to age.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFileSync } = require('child_process');

// The transform runs ONCE PER .jsx MODULE, and following relative imports means
// hundreds of them: InterfacePage.jsx pulls 412 modules, 199 of them .jsx. So the
// difference between spawning `npx` and spawning the binary is not a nicety --
// measured 2026-09-12 on one file: npx 1.42 s, the binary 0.02 s. Seventy times,
// which is 259 seconds against 4 for that one harness.
//
// ⚠ esbuild is NOT a declared dependency of this repo: `frontend/node_modules/.bin`
// has rolldown, and `npx esbuild` works only because the package sits in the npm
// cache. T1657 settled the GATE question by moving the frontend syntax check to
// eslint, which removes the cache dependency from the pre-commit path -- but NOT
// from here: eslint parses, it does not transform, and this module needs JSX turned
// into JS. So the fragility is smaller than it was and has not gone: look for the
// binary where it actually is, keep `npx` as the fallback, and if the cache is ever
// cleared on a machine with no esbuild installed, .jsx modules fail LOUDLY through
// `out.__error` rather than silently returning nothing.
const ESBUILD = (() => {
  const candidates = [path.resolve(__dirname, '..', 'node_modules', '.bin', 'esbuild')];
  const npxRoot = path.join(os.homedir(), '.npm', '_npx');
  try {
    for (const d of fs.readdirSync(npxRoot)) {
      candidates.push(path.join(npxRoot, d, 'node_modules', 'esbuild', 'bin', 'esbuild'));
    }
  } catch { /* no npx cache on this machine; the fallback below covers it */ }
  for (const c of candidates) {
    try { if (fs.statSync(c).isFile()) return { bin: c, args: [] }; } catch { /* next */ }
  }
  return { bin: 'npx', args: ['esbuild'] };
})();

const CAND = ['', '.js', '.jsx', '/index.js', '/index.jsx'];
function resolveSpec(dir, spec) {
  if (!spec.startsWith('.')) return null;            // bare specifier: not ours
  for (const ext of CAND) {
    const p = path.resolve(dir, spec + ext);
    if (fs.existsSync(p) && fs.statSync(p).isFile()) return p;
  }
  return null;
}

// The transform is a pure function of the file's bytes, and the same .jsx module
// is read by many harnesses in a row, each in its OWN node process -- so an
// in-memory cache helps within one run and nothing across the suite. The key is
// path + mtime + size, so it changes the moment anybody edits the file: a stale
// entry would be a lie about source, and lies about source are what this module
// exists to stop.
const XDIR = path.join(os.tmpdir(), 'edablo-jsx-cache');
function transform(file) {
  let key;
  try {
    const st = fs.statSync(file);
    key = require('crypto').createHash('sha1')
      .update(file + ':' + st.mtimeMs + ':' + st.size).digest('hex') + '.js';
    const hit = path.join(XDIR, key);
    if (fs.existsSync(hit)) return { code: fs.readFileSync(hit, 'utf8') };
  } catch { /* no cache available here; fall through and transform directly */ }
  let code;
  try {
    // T2425 (KL-1204): through STDIN, not by path. Given a path, esbuild parses the
    // package.json of EVERY ancestor directory, so one zero-byte package.json above
    // the worktree failed every .jsx module with "Unexpected end of file in JSON" --
    // measured, and a valid package.json nearer the file does not shield it. A stdin
    // transform resolves nothing and reads no directory; the output is identical.
    code = execFileSync(ESBUILD.bin, ESBUILD.args.concat(['--loader=jsx', '--format=esm',
      '--sourcefile=' + file]),
      { encoding: 'utf8', input: fs.readFileSync(file, 'utf8'),
        stdio: ['pipe', 'pipe', 'pipe'], maxBuffer: 32 * 1024 * 1024 });
  } catch (e) {
    return { error: String(e.message).slice(0, 120) };
  }
  if (key) {
    try {
      fs.mkdirSync(XDIR, { recursive: true });
      const tmp = path.join(XDIR, key + '.' + process.pid);
      fs.writeFileSync(tmp, code);
      fs.renameSync(tmp, path.join(XDIR, key));   // atomic: parallel runs cannot half-write
    } catch { /* the cache is an optimisation, never a requirement */ }
  }
  return { code: code };
}

function splitNames(list) {
  return list.split(',').map((s) => s.trim()).filter(Boolean).map((s) => {
    const m = /^(\S+)\s+as\s+(\S+)$/.exec(s);
    return m ? [m[1], m[2]] : [s, s];
  });
}

/**
 * Returns the module's exported bindings as a plain object.
 * A binding the evaluator could not produce is ABSENT from the object -- never
 * present-and-undefined, because a caller asking `'X' in exports` must get a
 * truthful answer. `__error` carries an evaluation failure instead of hiding it.
 */
function loadModule(file, opts) {
  opts = opts || {};
  const inject = opts.inject || {};
  const seen = opts.seen || new Set();
  const cache = opts.cache || new Map();
  const real_ = path.resolve(file);
  if (cache.has(real_)) return cache.get(real_);
  if (seen.has(real_)) return {};                    // cycle: already contributed
  seen.add(real_);
  let src = fs.readFileSync(real_, 'utf8');
  const dir = path.dirname(real_);
  const out = {};
  // Published to the cache BEFORE the body runs, not after. Following relative
  // imports means walking a real dependency graph, and a real graph has cycles:
  // InterfacePage.jsx reaches 412 modules and a post-hoc cache let two of them
  // re-enter each other until the stack died -- `RangeError: Maximum call stack
  // size exceeded`, from a repo with no infinite loop in it. An entry that exists
  // while it is still being filled is exactly how ES modules resolve a cycle: a
  // participant sees the partial object rather than starting the module again.
  cache.set(real_, out);

  // JSX cannot go through `new Function`. esbuild is already a dependency of
  // this repo's gates, so transform rather than give up -- measured 2026-09-12:
  // without this, two of the three modules (c) could not reach were `.jsx`, and
  // the ONLY reason the old harnesses coped is that they never evaluated, they
  // sliced text. That is the habit this module exists to remove.
  // ⚠ `--loader=jsx` without an extension applies to STDIN ONLY (INSTRUKCJA,
  // gate section) -- for a named file it is `--loader:.jsx=jsx`, and getting it
  // wrong fails with a message about stdin that reads like an unrelated bug.
  if (real_.endsWith('.jsx')) {
    const t = transform(real_);
    if (t.error) { out.__error = real_ + ': jsx transform failed: ' + t.error; return out; }
    src = t.code;
  }

  src = src.replace(/^[ \t]*export\s*\*\s*from\s*['"]([^'"]+)['"][ \t]*;?/gm, (m, spec) => {
    const p = resolveSpec(dir, spec);
    if (p) Object.assign(out, loadModule(p, { inject: inject, seen: seen, cache: cache }));
    return '';
  });
  src = src.replace(/^[ \t]*export\s*\{([^}]*)\}\s*from\s*['"]([^'"]+)['"][ \t]*;?/gm, (m, names, spec) => {
    const p = resolveSpec(dir, spec);
    const from = p ? loadModule(p, { inject: inject, seen: seen, cache: cache }) : {};
    for (const [a, as_] of splitNames(names)) if (a in from) out[as_] = from[a];
    return '';
  });

  const bare = [];
  src = src.replace(/^[ \t]*export\s*\{([^}]*)\}[ \t]*;?/gm, (m, names) => {
    for (const pair of splitNames(names)) bare.push(pair);
    return '';
  });

  // An import is STUBBED, not deleted. Deleting it leaves the name undefined, and
  // a module that merely CALLS an imported helper at top level then throws before
  // any export exists -- measured: i18n/index.js lost SUPPORTED_LANGS (declared on
  // line 29) to a call on line 97. A stub is a lie about behaviour and a truth
  // about shape; this module reports shape, so the trade is the right way round.
  // A RELATIVE import is FOLLOWED, exactly as a re-export is: `../utils/x` names a
  // file in this repo, and loading it costs less than pretending it is not there.
  // This is what keeps a harness honest -- it runs the same functions production
  // runs, instead of a stub that quietly turns every assertion built on them into
  // a vacuous pass. A BARE specifier ('react', 'i18next') has no file to follow,
  // so it gets the chainable stub; and an INJECTED name beats both, because a
  // harness that brought its own fake clipboard or frozen clock means it.
  const bind = (names, spec) => {
    const pairs = splitNames(names);
    const target = spec == null ? null : resolveSpec(dir, spec);
    const from = target ? loadModule(target, { inject: inject, cache: cache }) : null;
    return pairs.map(([a, as_]) => {
      if (as_ in inject) return '';                       // the caller's own, untouched
      if (from && a in from) { real[as_] = from[a]; return 'let ' + as_ + ' = __real[' + JSON.stringify(as_) + '];'; }
      return 'let ' + as_ + ' = __stub();';
    }).join(' ');
  };
  const real = {};
  const stub = (names) => bind(names, null);
  src = src.replace(/^[ \t]*import\s+([A-Za-z_$][\w$]*)\s*,\s*\{([^}]*)\}\s*from\s*['"]([^'"]+)['"][ \t]*;?/gm,
                    (m, def, br, sp) => bind('default as ' + def, sp) + ' ' + bind(br, sp))
           .replace(/^[ \t]*import\s+\{([^}]*)\}\s*from\s*['"]([^'"]+)['"][ \t]*;?/gm, (m, br, sp) => bind(br, sp))
           .replace(/^[ \t]*import\s+\*\s+as\s+([A-Za-z_$][\w$]*)\s*from\s*['"][^'"]+['"][ \t]*;?/gm, (m, n) => stub(n))
           .replace(/^[ \t]*import\s+([A-Za-z_$][\w$]*)\s*from\s*['"]([^'"]+)['"][ \t]*;?/gm,
                    (m, n, sp) => bind('default as ' + n, sp))
           .replace(/^[ \t]*import\s*['"][^'"]+['"][ \t]*;?/gm, '');

  const inline = [];
  const DECL = /^[ \t]*export\s+(?:async\s+)?(?:const|let|var|function\*?|class)\s+([A-Za-z_$][\w$]*)/gm;
  let m;
  while ((m = DECL.exec(src))) inline.push(m[1]);
  src = src.replace(/^[ \t]*export\s+(?=(?:async\s+)?(?:const|let|var|function|class))/gm, '')
           .replace(/^[ \t]*export\s+default\s+/gm, 'const __default = ');
  const hasDefault = /(^|\n)\s*const __default = /.test(src);

  const want = [...new Set(inline.concat(bare.map((b) => b[0])).concat(hasDefault ? ['__default'] : []))];
  const probe = want.map((n) => JSON.stringify(n) + ':(typeof ' + n + '!=="undefined"?' + n + ':__ABSENT)').join(',');
  let got;
  try {
    // The stub is CHAINABLE, because real modules chain on their imports:
    // `i18next.use(x).init(y)` at top level killed the tolerant pass when the
    // stub returned undefined, and `i18next.use is not a function` reads like a
    // bug in the module rather than in the stand-in. A self-returning callable
    // proxy answers every shape a top-level call can take.
    const PRELUDE = 'const __ABSENT=Symbol("absent");'
      + 'const __stub=()=>new Proxy(function(){},{get:(t,k)=>k==="then"?undefined:__stub(),'
      + 'apply:()=>__stub(),construct:()=>__stub()});';
    const names = Object.keys(inject);
    got = new Function(...names, '__real', PRELUDE + src + '\n;return {' + probe + '};')(
      ...names.map((n) => inject[n]), real);
  } catch (e) {
    out.__error = real_ + ': ' + e.message;
    return out;
  }
  const absent = (v) => typeof v === 'symbol' && String(v) === 'Symbol(absent)';
  for (const n of inline) if (!absent(got[n])) out[n] = got[n];
  for (const [a, as_] of bare) if (!absent(got[a])) out[as_] = got[a];
  if (hasDefault && !absent(got.__default)) out.default = got.__default;
  return out;
}

/**
 * The symbol a harness actually wants, or a NAMED failure.
 *
 * A harness that does `const { fmtNumber } = loadModule(f)` and gets `undefined`
 * fails later, somewhere else, with a message about the assertion rather than
 * about the lookup -- which is the KL-860 shape: the absence is the bug, and it
 * reports as something else. Measured on this population: 53 of 69 harnesses
 * return their symbols by bare name with no `typeof` guard at all, so the first
 * thing an absence produces there is a ReferenceError with no context.
 */
function requireExport(file, name, opts) {
  const ex = loadModule(file, opts);
  if (ex.__error) throw new Error('src_module: ' + name + ' unavailable -- ' + ex.__error);
  if (!(name in ex)) {
    const had = Object.keys(ex).filter((k) => k !== '__error');
    throw new Error('src_module: ' + file + ' does not export ' + name
      + ' (it exports: ' + (had.join(', ') || 'nothing') + ')');
  }
  return ex[name];
}

module.exports = { loadModule, requireExport, resolveSpec };
