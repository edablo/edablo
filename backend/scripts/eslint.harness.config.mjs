// SPDX-License-Identifier: AGPL-3.0-or-later
// T1677: the scope half of the .cjs gate. Flat config, used by exactly one
// caller -- backend/scripts/check_harness_no_undef.py -- and by nothing else.
//
// WHY A SEPARATE FILE rather than a block in frontend/eslint.config.js:
// `backend/scripts` lies OUTSIDE the frontend base path, and eslint does not
// fail on a file it cannot place -- it SKIPS it and exits 0 with "File ignored
// because outside of base path". Half the harnesses would therefore have been
// reported green without being read. The ticket's own author lost a measurement
// run to exactly that, holding the broken probe in /tmp. So: one config, loaded
// with --no-config-lookup, invoked from the REPO ROOT, covering both trees.
//
// WHY IT EXISTS AT ALL (the maintainer, 2026-09-13). T1658 kept harnesses out of eslint,
// and it was right on the evidence it had: zero genuine ghosts across 188 files,
// against false positives needing per-file exceptions. The counterexample landed
// hours later -- backend/scripts/smoke/verify_label_sheet.cjs reached origin/dev
// with NO require() at all (the copy script that moved it out of /tmp ate the
// first line, which carried all three imports). `node --check` returned 0: it
// parses, it does not resolve names. Nine assertions, none reached, and the file
// reported its verdict through an exit code nobody consumed. The decision was
// therefore put to the maintainer again -- not as "T1658 was wrong", but as "the number
// it stood on now has a counterexample" -- and he reopened it.
//
// ⚠ THE GLOBALS BELOW ARE WRITTEN OUT, NEVER BASELINED, and that is the maintainer's
// standing condition on this gate, not a stylistic preference. A baseline file
// would turn real globals into tolerated violations and grow until it is a
// second, unpruned truth. Each name here is a global these files genuinely have.
//
// ⚠ The browser half is the part that makes this gate usable instead of
// furniture. A naive no-undef reddens EVERY Playwright probe, because the
// callbacks passed to page.evaluate() are source text HERE and execute IN THE
// PAGE -- `document` and `sessionStorage` are undeclared locally and perfectly
// correct. A gate red on every probe becomes ignored within a day.
const BROWSER_IN_EVALUATE = {
  document: 'readonly', window: 'readonly', navigator: 'readonly',
  location: 'readonly', sessionStorage: 'readonly', localStorage: 'readonly',
  getComputedStyle: 'readonly', HTMLElement: 'readonly', Element: 'readonly',
  Node: 'readonly', CSS: 'readonly', performance: 'readonly',
  requestAnimationFrame: 'readonly', MutationObserver: 'readonly',
  Image: 'readonly', Blob: 'readonly', FileReader: 'readonly',
  matchMedia: 'readonly', atob: 'readonly', CustomEvent: 'readonly',
};

const NODE = {
  require: 'readonly', module: 'writable', exports: 'writable',
  process: 'readonly', console: 'readonly', __dirname: 'readonly',
  __filename: 'readonly', Buffer: 'readonly',
  setTimeout: 'readonly', clearTimeout: 'readonly',
  setInterval: 'readonly', clearInterval: 'readonly',
  setImmediate: 'readonly', URL: 'readonly', Response: 'readonly',
  TextEncoder: 'readonly', TextDecoder: 'readonly',
  fetch: 'readonly', AbortController: 'readonly',
};

export default [
  {
    files: ['**/*.cjs'],
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'commonjs',
      globals: { ...NODE, ...BROWSER_IN_EVALUATE },
    },
    // ONE rule on purpose. no-unused-vars found 12 dead bindings in the T1658
    // sweep -- real, but mild, and every one of them would have to be cleared
    // before this gate could go green, which is how a gate arrives dead. The
    // class that justifies scope analysis here is the ghost that survives a
    // refactor, and that is no-undef.
    rules: { 'no-undef': 'error' },
  },
];
