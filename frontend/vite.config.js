// SPDX-License-Identifier: AGPL-3.0-or-later
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { sentryVitePlugin } from "@sentry/vite-plugin";
import { execSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { isAbsolute, join } from "node:path";

// --- GlitchTip release + source-map upload (T60-S1) ---
// Release = deployed commit SHA, resolved at build time from the serving tree's git checkout.
function gitSha() {
  try { return execSync("git rev-parse HEAD").toString().trim(); }
  catch { return process.env.COMMIT_SHA || "dev"; }
}
// T1510: TWELVE characters, because that is what the backend sends
// (sentry_backend.py: sha[:12]). Two different strings for one build meant
// GlitchTip could not put a frontend crash and its backend request on the
// same release -- the correlation the release field exists for.
const SENTRY_RELEASE = gitSha().slice(0, 12);
// Upload is gated on a gitignored token file (frontend/.sentry-auth-token). Absent token =>
// plugin skipped AND no sourcemaps emitted (nothing to leak). Present => hidden maps uploaded
// NON-publicly to GlitchTip, then deleted from dist.
// T225: token alone is no longer enough -- UPLOAD_SOURCEMAPS=1 must ALSO be set. Sourcemap
// generation + upload roughly doubles build time and was the main driver of vite-build OOMs
// (heap-limit crash without --max-old-space-size=4096), so it now runs only on explicit
// deploys: edablo-deploy-dev exports UPLOAD_SOURCEMAPS=1. Ad-hoc/CI/gate builds skip maps
// entirely (faster, low-mem), at the cost of unsymbolicated traces for non-deployed builds
// -- acceptable, since only deployed code reports to GlitchTip anyway.
const TOKEN_FILE = fileURLToPath(new URL("./.sentry-auth-token", import.meta.url));
let SENTRY_AUTH_TOKEN = "";
try { if (existsSync(TOKEN_FILE)) SENTRY_AUTH_TOKEN = readFileSync(TOKEN_FILE, "utf8").trim(); } catch {}
const SENTRY_ON = Boolean(SENTRY_AUTH_TOKEN) && process.env.UPLOAD_SOURCEMAPS === "1";

// T842: a deploy builds into a SIBLING directory and swaps it in when the build succeeds,
// so the previous dist keeps serving for the whole build. BUILD_OUT_DIR is how the deploy
// scripts say where to put it. The sourcemap delete-after-upload glob below MUST follow
// this value: pointing it at ./dist while building into dist.new would leave hidden .map
// files in the directory that then BECOMES the live dist -- i.e. sources served publicly
// from /panel/assets. That is also why the deploy must not just pass `vite build --outDir`.
const OUT_DIR = process.env.BUILD_OUT_DIR || "dist";

// Every chunking rule below applies to third-party code only; the old if-chain
// had this as a single early `if (!id.includes('node_modules')) return`.
const dep = (id) => id.includes("node_modules");

// Packages whose PATH contains "/react/" but which must not live in vendor-react:
// @sentry/react, @xyflow/react, and the CAD stack. The old if-chain kept them out by
// listing them earlier; with priorities that trick is unavailable, because a group
// above vendor-react also takes ownership of React itself.
const notReact = (id) =>
  id.includes("@sentry") || id.includes("@xyflow") ||
  id.includes("three-dxf-viewer") || id.includes("/three/") ||
  id.includes("/dxf/") || id.includes("rtf.js") || id.includes("occt-import-js");

// T1558: SAY WHICH TREE THIS BUILD IS BUILDING.
// vite resolves its root from the CWD, and the only thing it prints is
// "built in 5.90s" -- identical whether you built your worktree or somebody
// else's. Measured 2026-09-06 by a session that ran `cd frontend && npm run
// build` from the main tree while its work sat in a worktree: it built the main
// tree, said nothing, and looked exactly like success. That is the same family
// as T1555 (edablo-lint linting the caller's tree) and T1513 (a relative
// core.hooksPath), with the difference that a build takes NO file arguments --
// so "refuse when the arguments come from another tree" has nothing to work
// with here, and naming the root is the whole fix.
// The git toplevel is asked of git, not derived from the path: .worktrees/<tag>
// is a subdirectory of the main tree, so a prefix test calls a worktree build a
// main-tree build.
function announceRoot() {
  return {
    name: "edablo-announce-root",
    configResolved(cfg) {
      let tree = "";
      try {
        tree = execSync("git rev-parse --show-toplevel", { cwd: cfg.root, stdio: ["ignore", "pipe", "ignore"] })
          .toString().trim();
      } catch { tree = "(not a git tree)"; }
      const out = isAbsolute(cfg.build.outDir) ? cfg.build.outDir : join(cfg.root, cfg.build.outDir);
      console.log(`vite: building ${cfg.root}\n      git tree ${tree}\n      into     ${out}`);
    },
  };
}

export default defineConfig({
  plugins: [
    announceRoot(),
    react(),
    ...(SENTRY_ON
      ? [sentryVitePlugin({
          url: process.env.GLITCHTIP_URL,
          org: process.env.GLITCHTIP_ORG || "edablo",
          project: process.env.GLITCHTIP_PROJECT || "edablo-frontend",
          authToken: SENTRY_AUTH_TOKEN,
          release: { name: SENTRY_RELEASE },
          telemetry: false,
          sourcemaps: { filesToDeleteAfterUpload: [`./${OUT_DIR}/**/*.map`] },
        })]
      : []),
  ],
  define: {
    __SENTRY_RELEASE__: JSON.stringify(SENTRY_RELEASE),
  },
  base: "/panel/",

  build: {
    outDir: OUT_DIR,
    emptyOutDir: true,
    sourcemap: SENTRY_ON ? "hidden" : false,
    // Rolldown's own namespace: vite 8 ignores unknown keys under `rollupOptions`
    // (that compat layer only understands rollup's vocabulary), so the manual
    // chunking has to live here or it is silently a no-op.
    rolldownOptions: {
      // T2601: two pages from one build. demo.html is the public demo page -- its
      // own entry (src/demo/main.jsx), so it carries no sign-in code.
      input: {
        main: fileURLToPath(new URL("./index.html", import.meta.url)),
        demo: fileURLToPath(new URL("./demo.html", import.meta.url)),
      },
      output: {
        // T1196: vite 8 bundles with ROLLDOWN, not rollup, and this is rolldown's own
        // manual-chunking API. Two things had to be relearned here, and BOTH were
        // silent -- a green build, every gate passing, in each case:
        //
        // (1) `build.rollupOptions.output.manualChunks` is NOT honoured. Vite 8's
        //     rollup compat layer only understands rollup's vocabulary, so the whole
        //     table below quietly became a no-op: React core landed in vendor-charts,
        //     and vendor-charts (531 kB) + vendor-flow (166 kB) were pulled onto the
        //     critical path, which the vite 5 entry preloads neither of.
        // (2) The fix for (1) must NOT be `includeDependenciesRecursively: false`.
        //     It does repair the critical path -- and then the app WHITE-SCREENS on
        //     boot with `TypeError: a is not a function`, because packages that have
        //     to initialize as a unit get split across chunks. That state had a green
        //     build, an empty check_import_cycles baseline and a correct-looking chunk
        //     layout; it was caught only by loading the page. Measured on the deployed
        //     beta 2026-08-27 and rolled back.
        //
        // What works is rolldown's own ordering primitive: ONE GROUP PER RULE, with
        // `priority` descending in exactly the order the old if-chain had, and the
        // recursive dependency pull LEFT AT ITS DEFAULT (on). A higher-priority group
        // claims its modules first and removes them from lower ones, so React is taken
        // before recharts can drag it along as a dependency -- which is precisely what
        // the order of the if-chain used to express.
        codeSplitting: {
          // T1591 MEASURED AND REMOVED `minSize` / `minShareCount` here. The audit
          // (T1448, cosmetic half) proposed them to merge the many tiny shared
          // files, and they are valid keys -- but rolldown documents them as
          // "global fallback of GROUP.minSize, if not specified in the group", so
          // they shape the groups DECLARED below and not the automatic extraction
          // of modules shared between chunks, which is what produces the small
          // files. Setting them changed nothing, twice, to the byte: 100 preloaded
          // files / 72 under 3 kB before and after. Left out rather than left in:
          // an option that looks like it does something is worse than its absence,
          // because the next reader stops looking for the real lever.
          groups: [
            // i18n locale JSON (T34): group all namespaces of one language into a
            // single async chunk (locale-en, locale-pl, …) so switching language
            // fetches one file, not one per namespace. Kept out of the main bundle.
            // Dynamic name(): every distinct string returned becomes its own chunk.
            { priority: 100, name: (id) => {
                const m = id.match(/[\\/]i18n[\\/]locales[\\/]([a-z]{2})[\\/]/);
                // T2645: the public demo page's own words (1 KB a language) are not in it:
                // that page loads them with its first file, and would pull whole languages.
                if (m && /[\\/]demo\.json/.test(id)) return 'demo-words';
                return m ? `locale-${m[1]}` : null;
              } },
            // @sentry/*, @xyflow/react and the CAD stack are NOT above React any more;
            // they are EXCLUDED from it by notReact() instead. Under the old if-chain
            // "first match wins" did both jobs at once: it kept these packages out of
            // vendor-react (their paths contain "/react/") AND it decided who owned
            // React itself. Under rolldown those two jobs pull in opposite directions --
            // a group placed above React claims React as its own dependency, which is
            // how React ended up in vendor-charts and then in vendor-flow. So ownership
            // of React is settled by priority (highest, below), and the path collisions
            // are settled by an explicit exclusion.
            { priority: 90, name: 'vendor-sentry', test: (id) => dep(id) && id.includes('@sentry') },
            // three.js + DXF/CAD stack (T116): several MB, imported ONLY by the lazy
            // CadViewer chunk. Isolated so it never reaches the main/vendor bundle.
            { priority: 80, name: 'vendor-cad', test: (id) => dep(id) && (
                id.includes('three-dxf-viewer') || id.includes('/three/') ||
                id.includes('/dxf/') || id.includes('rtf.js') || id.includes('occt-import-js')) },
            // @xyflow/react (T21 S8 graph canvas): same reason as @sentry -- its path
            // contains "/react/" (node_modules/@xyflow/react/...), and being swept into
            // vendor-react gave "Cannot read properties of undefined (reading
            // 'useState')" on EVERY page load, not just the graph route.
            // T2647: two small d3 helpers that the graph canvas AND the charts use. Left to
            // vendor-flow, the first chart on a page brought the whole canvas with them (54 KB).
            { priority: 75, name: 'vendor-d3', test: (id) => dep(id) && /[\\/]d3-(color|interpolate)[\\/]/.test(id) },
            { priority: 70, name: 'vendor-flow', test: (id) => dep(id) && id.includes('@xyflow') },
            // React core + every lib that subclasses React.Component must share ONE
            // chunk; cross-chunk init order can otherwise leave the base class
            // undefined at eval time. react-grid-layout/-draggable/-resizable subclass it.
            // T1196: match `react-router`, not just `react-router-dom` -- since router v7
            // the implementation lives in the react-router package and -dom is a thin
            // re-export, so naming only -dom leaves the implementation elsewhere.
            // T226: tiny deps SHARED between recharts and the static graph
            // (tiny-invariant via react-pdf, the use-sync-external-store shim via
            // react-i18next/zustand) are claimed HERE, above the recharts rule. Left to
            // recharts, the main chunk would statically import the whole chart bundle
            // just to reach these two helpers, killing the LazyChart async boundary.
            { priority: 95, name: 'vendor-react', test: (id) => dep(id) && !notReact(id) && (
                id.includes('react-dom') || id.includes('react-router') || id.includes('/react/') ||
                id.includes('react-grid-layout') || id.includes('react-draggable') ||
                id.includes('react-resizable') ||
                id.includes('tiny-invariant') || id.includes('use-sync-external-store')) },
            { priority: 50, name: 'vendor-table', test: (id) => dep(id) && id.includes('@tanstack') },
            { priority: 40, name: 'vendor-dnd', test: (id) => dep(id) && id.includes('@dnd-kit') },
            { priority: 30, name: 'vendor-charts', test: (id) => dep(id) && (
                id.includes('recharts') || id.includes('victory-vendor')) },
            // T1303: ZXing is reached only by the scanner widget's dynamic import;
            // named so it stays one async chunk off the critical path.
            { priority: 22, name: 'vendor-zxing', test: (id) => dep(id) && id.includes('@zxing') },
            { priority: 20, name: 'vendor-richtext', test: (id) => dep(id) && (
                id.includes('/marked/') || id.includes('dompurify')) },
            // lucide-react: NO group over the whole package (AUD-06) -- that dragged the
            // full async icon map (1700 icons) back into the static graph. But left
            // entirely alone, every icon shared by two chunks became a FILE of its own:
            // 55 such files at startup in September, 76 in December, each new lazy chunk
            // adding more (T2525: 200 files loaded before the first screen, and the
            // first API call 28 ms later for it). `minShareCount: 3` is what keeps AUD-06
            // true: the async map reaches every icon once, one importer makes two, so only
            // an icon used by at least two parts of the app is taken, and the map stays async.
            // T2647: the public demo's start page draws five icons; in icons-shared they would
            // bring the two hundred of iconCore.js to a phone that needs none of them.
            // scripts/test_demo_first_load.cjs compares this list with the page's imports.
            { priority: 16, name: 'icons-start',
              test: (id) => dep(id) && (/lucide-react[\\/]dist[\\/]esm[\\/]icons[\\/](arrow-left|loader-circle|menu|moon|play|sun)\.m?js$/.test(id)
                || /lucide-react[\\/]dist[\\/]esm[\\/](shared|utils|Icon|context|createLucideIcon|defaultAttributes)\b/.test(id)) },
            { priority: 15, name: 'icons-shared', minShareCount: 3,
              test: (id) => dep(id) && /lucide-react[\\/]dist[\\/]esm[\\/]icons[\\/]/.test(id) },
          ],
        },
      },
    },
  },

  server: {
    port: 5173,
    proxy: {
      "/api":             { target: "http://localhost:8083", changeOrigin: true },
      "/panel/manifest":  { target: "http://localhost:8083", changeOrigin: true },
      "/panel/set-view":  { target: "http://localhost:8083", changeOrigin: true },
    },
  },
});
