// SPDX-License-Identifier: AGPL-3.0-or-later
// ESLint flat config (v10) — minimal bug-catching gate for T117.
// Scope is deliberately narrow: catch real bugs (ghost references after a
// refactor, dead imports, hook-order violations), NOT style. Do not add
// formatting/opinion rules here. Add a rule only when it would have caught a
// real class of bug. See PROMPT_T117_eslint_gate.md.
//
// CommonJS on purpose: frontend/package.json has no "type":"module", so ESLint
// loads eslint.config.js as CJS.
//
// T1197 (eslint 9 -> 10): package.json carries an `overrides` entry pinning
// eslint-plugin-react's eslint peer to the root eslint. That plugin's peer range
// stops at ^9.7 and 7.37.5 is its newest release (2025-04-03), so WITHOUT the
// override `npm ci` exits 1 with ERESOLVE -- i.e. red CI for every session,
// while `npm install` merely warns and writes the lock anyway. The override is
// scoped to that ONE package, not `--legacy-peer-deps`, and every rule this gate
// relies on was re-verified on eslint 10 by breaking it on purpose (see T1197).
// If eslint-plugin-react ever publishes a release accepting eslint 10, drop the
// override; if it never does, the exit path is to drop the plugin entirely --
// see the jsx-uses-vars note below for why that is now a one-rule move.
const globals = require('globals');
const react = require('eslint-plugin-react');
const reactHooks = require('eslint-plugin-react-hooks');

// T136 S6: data writes ONLY through undo-registering paths (rationale at the
// rule below). Named here so the T136 allowlist can drop THIS pattern without
// dropping the portal one.
const WRITE_PATTERN = {
  group: ['**/api/baserow', '**/api/rowEdits'],
  importNames: [
    'patchBrRecord', 'bulkPatchBrRows', 'patchRowsEach',
    'addBrLink', 'removeBrLink',
    'addBrRow', 'duplicateBrRow', 'bulkDuplicateBrRows',
    'deleteBrRow', 'bulkDeleteBrRows', 'bulkCreateBrRows',
  ],
  message: 'Data writes must register on the global undo stack (T136). Route through useTableEditing / useRowOps / RecordLayoutEngine commitField, or add this file to the eslint.config.js allowlist together with its undoStore registration.',
};

// T872: a portal rendered straight to document.body has no [data-portal]
// marker, so SetupWindow-based panels read the first click INSIDE it as a
// click outside themselves and close -- the user watches their whole widget
// configuration vanish. ~20 components carried the marker by hand and the ones
// that forgot only showed up as bug reports, so the primitive itself is now
// out of reach: import portal from 'utils/portal' (any modal / overlay), or
// use SmartPortal (anchored popovers). Both mark their wrapper for you.
const PORTAL_PATTERN = {
  group: ['react-dom'],
  importNames: ['createPortal'],
  message: "Portals must carry the [data-portal] marker (T872), or they close the panel that opened them. Use `import portal from '<rel>/utils/portal'` for modals/overlays, or SmartPortal for anchor-positioned popovers.",
};

module.exports = [
  // Global ignores. `scripts/` holds node .cjs regression tests with their own
  // globals — node, not the browser — so this config cannot judge them.
  //
  // T1658 (the maintainer, 2026-09-12): the "(if ever)" that stood here is now a CLOSED
  // decision, and it was closed on a measurement rather than on taste. A
  // node-environment eslint carrying only the silent-failure rules was run over
  // all 188 files first: no-undef found ZERO genuine ghosts (five hits, every
  // one an artefact of the probe's own globals list), no-unused-vars found 12
  // dead bindings, and the single no-self-compare was false -- `f([]) === f([])`
  // is a determinism assertion, two calls rather than a variable compared to
  // itself. So the class that justifies linting harnesses did not occur once,
  // while the configuration needed to look for it already produced false
  // positives needing per-file exceptions.
  //
  // ⚠ T1677 (the maintainer, 2026-09-13): THIS EXCLUSION NO LONGER MEANS THE HARNESSES ARE
  // UNCHECKED. They are still out of THIS config -- browser globals, app rules,
  // and `backend/scripts` is outside this directory's base path anyway, where
  // eslint SKIPS rather than fails. They are covered by a config of their own:
  // backend/scripts/eslint.harness.config.mjs, one rule (`no-undef`), globals
  // written out by hand and never baselined, run from the repo root by
  // backend/scripts/check_harness_no_undef.py (edablo-lint + ci.yml).
  // The decision above was not wrong -- its evidence aged. "Zero genuine ghosts
  // across 188 files" was true when measured; file 189 arrived hours later with
  // three, and the five false positives that argued against linting turned out to
  // be artefacts of the probe's own globals list. Kept above rather than rewritten,
  // because how a measured decision got re-put matters more than its outcome.
  // The syntax half is still separate: backend/scripts/check_cjs_syntax.py runs
  // `node --check` over all of them. ⚠ Syntax only -- it resolves no names; that
  // is what the sibling gate is for. Dead bindings remain nobody's job, on purpose.
  { ignores: ['dist/**', 'node_modules/**', 'scripts/**', 'public/**'] },

  {
    files: ['src/**/*.{js,jsx}'],
    // T1181: an eslint-disable that no longer silences anything is worse than
    // clutter -- it sits over the line pretending a known problem lives there,
    // and it will silence the NEXT, real one that appears on it. The 2026-08-26
    // audit removed 68 of them, which is the second time this class has been
    // cleaned up by hand; ESLint has had the check built in all along, so this
    // is the catch that stops a third round.
    //
    // 'error', not 'warn', and that is the whole point: the debt is zero today
    // (verified `npx eslint src --report-unused-disable-directives` -> 0), so
    // there is nothing to grandfather and no baseline file to keep. A warning
    // would have been indistinguishable from the 72 exhaustive-deps warnings
    // already scrolling past.
    linterOptions: { reportUnusedDisableDirectives: 'error' },
    languageOptions: {
      // T1657: 'latest', not a pinned year. The pin was 2022 from this file's
      // first commit (3ee2321e, T117) -- the commit body enumerates every rule
      // and global it chose on purpose and never mentions ecmaVersion, so it was
      // the template's default, not a decision. It mattered once this gate became
      // the SYNTAX gate: vite builds with esbuild, and esbuild accepts decorators,
      // import attributes (`with { type: 'json' }`) and `using`/`await using`,
      // which espree at 2022 rejects. That is a gate reddening code the build
      // accepts. Measured: at 2022 all three exit 1; at 'latest' import
      // attributes and `using` exit 0, while a real syntax error still exits 1
      // and `npx eslint src` is unchanged (0 errors, 97 warnings, both runs).
      // DECORATORS STAY REJECTED and no ecmaVersion fixes that -- they are a
      // stage-3 proposal, not part of any ECMAScript edition, so espree has no
      // setting for them while esbuild parses them anyway. The one remaining
      // divergence is therefore named, not hidden: a decorator builds and this
      // gate reddens it. Nothing in src/ uses one (T1657).
      ecmaVersion: 'latest',
      sourceType: 'module',
      parserOptions: { ecmaFeatures: { jsx: true } },
      globals: {
        ...globals.browser,
        ...globals.es2021,
        // Build-time constants injected by Vite `define` (see vite.config).
        __SENTRY_RELEASE__: 'readonly',
      },
    },
    plugins: {
      react,
      'react-hooks': reactHooks,
    },
    settings: {
      // jsx-uses-vars does not need a version, but this quiets react-plugin
      // version detection warnings if any other rule ever probes it.
      react: { version: '18.3' },
    },
    rules: {
      // Main target: reference to an undeclared symbol ("ghost after refactor").
      'no-undef': 'error',
      // Dead imports/vars after a refactor. Unused function args are fine
      // (event handlers, callbacks); `_`-prefixed vars are intentional.
      // Unused catch bindings are fine too (empty-catch fallbacks are a
      // deliberate pattern here) -- same logic as args: not a bug signal.
      'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none', varsIgnorePattern: '^_' }],
      // Plumbing so no-unused-vars understands components used only in JSX.
      // T1197: ESLint 10's core no-unused-vars resolves JSX references BY
      // ITSELF, so this rule is now inert -- measured by switching it off on the
      // same tree: eslint 9 -> 2737 errors, eslint 10 -> 0. Kept because it costs
      // nothing and still carries the config if anyone runs an older eslint, but
      // it is no longer load-bearing. Consequence worth knowing before you touch
      // the dependency: on eslint 10, eslint-plugin-react is pulled in for
      // EXACTLY ONE live rule, react/jsx-no-duplicate-props (T996) below.
      'react/jsx-uses-vars': 'error',
      // New JSX transform (Vite): React need not be in scope.
      'react/jsx-uses-react': 'off',
      // INSTRUKCJA has a hard rule about hook order (useTable* ordering).
      'react-hooks/rules-of-hooks': 'error',
      // Too many deliberate omissions in the existing code to be an error.
      'react-hooks/exhaustive-deps': 'warn',
      // T136 S6: data writes ONLY through undo-registering paths. The T136
      // audit found five surfaces silently bypassing Ctrl+Z by importing the
      // write helpers directly -- exactly the bug class this gate closes: a NEW
      // widget importing patchBrRecord (etc.) fails lint until it either routes
      // through useTableEditing / useRowOps / commitField, or is added to the
      // allowlist below IN THE SAME COMMIT that registers its undoStore action.
      'no-restricted-imports': ['error', { patterns: [WRITE_PATTERN, PORTAL_PATTERN] }],
      // T996: two identical attributes on one JSX element -- React keeps the
      // LAST and drops the first in silence. T980 lost the whole markdown
      // stylesheet of RichTextPreview that way and its Key learnings entry ends
      // by naming this exact missing rule; a sweep then found 15 more live
      // cases (dead `truncate`, dead hover colours, dead sizes) in 8 files.
      // esbuild only warns, and a warning in a build log is not a gate.
      'react/jsx-no-duplicate-props': 'error',
      // T2375: the CSP has no 'unsafe-eval', so code built from a string works in
      // a test and is refused in the browser. The Stat formula preview called every
      // formula "not valid" that way. Parse the text instead.
      'no-eval': 'error',
      'no-new-func': 'error',
      'no-implied-eval': 'error',
    },
  },

  // T136 S6 allowlist: modules that import the write helpers AND register the
  // matching inverse action on undoStore (audited 2026-07-10), plus the API
  // layer itself (definitions) and the undo
  // machinery (undoStore replays writes by design). Adding a file here without
  // its undoStore registration reopens the bug class -- do both in one commit.
  {
    files: [
      'src/api/**',
      'src/state/undoStore.js',                           // replay machinery
      'src/hooks/useTableData.jsx',                       // patch transport for useTableEditing registrars
      'src/hooks/useRowOps.js',                           // row create/dup/delete: T136 S1
      'src/components/ExcelImportModal.jsx', 'src/components/excelImport/importUndo.js',              // bulk import run: T136 S1
      'src/components/excelImport/rowLinks.js',   // T2626: links on rows the same run just added; its undo deletes those rows
      'src/components/RecordDetailDrawer.jsx',            // T136 S2
      'src/components/RecordDeleteHost.jsx',              // 'Delete record' action button: T775
      'src/hooks/useActions.js',                          // 'Set field values' action button: T1528. Deliberately NOT routed through commitField: that writes ONE field per call, and this action's point is that a partly permitted set applies NOTHING (the server refuses the body as a unit -- measured 2026-09-11). N commitField calls would be N patches, N undo steps, and a half-applied record on the first refusal.
      'src/utils/alsoSet.js',                             // T2602, T2728: the linked records of that same action, and the rows a table button acts on. It returns the undo items; useActions and SelectionActions register them in the ONE step of the press.
      'src/state/proposalExecutors.js',                   // T2153: exec* carved out of proposalApply.js -- the write helpers travelled with them
      'src/state/proposalRowMany.js',                     // T2579: the bulk edit of a proposal and its Undo, same reason
      'src/state/proposalRowRun.js',                      // T2728: several row.update steps in one write, and their Undo, same reason
      'src/state/proposalInverse.js',                     // T2153: runInverse carved out of proposalApply.js, same reason
      'src/state/proposalApply.js',                       // T1754: THE registrar for every AI feature's apply -- one undoStore step per proposal, and the same collected inverses roll back a partial failure. It is here so the AI features can come OFF this list: they stop importing write helpers the moment their apply goes through it (AiExtractModal did, in that commit). A single entry replacing four is the direction this list should move.
      'src/components/RecordLayoutDesigner.jsx',          // sample-record commit: T136 S2
      'src/components/table/LinkedRecordCell.jsx',        // grid link cell: T136 S2b
      'src/widgets/Kanban/useKanbanDrop.js',               // kanban move registrar (T1479: moved out of index.jsx with the write itself)
      'src/widgets/Calendar/useCalendarDrag.js',          // calendar chip-DRAG registrar: T273 (T1479: moved out of index.jsx with the write itself, like useKanbanDrop). index.jsx came OFF this list in the same commit -- it imports no write helper any more.
      'src/widgets/Timer/startLinked.js',                 // T2742: the record one works on moves on with the clock -- one undoStore step, recorded after the write
      'src/hooks/useCardActions.js',                      // T1836: card swipe/button quick-action registrar -- one undoStore step per action, the toast's Undo is the same closure
      'src/widgets/Calendar/useCalendarWrites.js',        // calendar create/add/duplicate/delete registrar: T273, moved out of index.jsx by T1479
      'src/widgets/Calendar/useTimeGrid.js',               // T2608: hour-grid move/resize registrar -- one undoStore.record per finished gesture, after the server accepted it
      'src/widgets/Timeline/index.jsx',
      'src/widgets/Timeline/useTimelineDrag.js',   // T1322: the drag hook carved out of index.jsx; registers every write on undoStore                   // timeline move/resize registrar: T37 S3
      'src/widgets/recordWidgets/RecordLayoutEngine.jsx', // commitField/save: T136 S2
      'src/widgets/recordWidgets/LinkedViewWidget.jsx',   // linked widget: T136 S2b
      'src/widgets/RouteMap/useLocateStop.jsx',           // Locate write-back registrar: T1233, confirmed since T2307
      'src/widgets/RouteMap/useRoutePlan.js',             // manual-order field renumbering registrar: T2027
      'src/widgets/Scanner/index.jsx',                    // append-row registrar: T1303
      'src/widgets/Timer/useTimerEntries.js',             // start/stop/discard registrar: T1304, moved out of index.jsx by T1478
      'src/widgets/Timer/index.jsx',                      // start/stop/discard registrar: T1304
      'src/widgets/Scheduler/index.jsx',                  // move/resize/reassign registrar: T1307
      'src/widgets/Scheduler/copyWeek.js',                // T1539 copy-week: bulk create AND the single inverse that undoes the whole week, kept in one file
      'src/widgets/Matrix/index.jsx',                     // two-axis move registrar: T1309
    ],
    // T872: only the WRITE pattern is waived here. Turning the whole rule off
    // (as this block used to) would also unlock createPortal for these files --
    // and several of them portal (ExcelImportModal, Kanban, Calendar), so the
    // allowlist would have been a hole in the portal gate from day one.
    rules: { 'no-restricted-imports': ['error', { patterns: [PORTAL_PATTERN] }] },
  },

  // T872: the two legal homes of react-dom's createPortal. utils/portal.js adds
  // the marker; SmartPortal.jsx adds it plus anchor-aware positioning.
  {
    files: ['src/utils/portal.js', 'src/components/SmartPortal.jsx'],
    rules: { 'no-restricted-imports': ['error', { patterns: [WRITE_PATTERN] }] },
  },
];
