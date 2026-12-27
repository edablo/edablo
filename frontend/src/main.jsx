// SPDX-License-Identifier: AGPL-3.0-or-later
import { ACCENT } from './constants';
import { StrictMode, Component } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
// T1453: the four @fontsource/inter imports that stood here are gone. T967 made
// self-hosted fonts the system -- gen_fonts.cjs writes an @font-face pair (latin +
// latin-ext) per family into index.css from theme/fonts.json, and Inter has had a
// variable 100-900 face there ever since. These imports were the pre-T967 remnant
// and the page was paying for BOTH stacks: measured on the default page, 7 woff2
// files / 197 KB where every other page loads 3 / 72 KB, because fontsource declares
// a separate face per weight AND per script. Being imported after index.css, they
// also WON the cascade for 300/400/500/600, so the self-hosted file was downloaded
// and then used only for the weights fontsource did not cover.
// Trade-off, stated rather than hidden: fontsource also carried greek/cyrillic/
// vietnamese for Inter, so a codepoint in those scripts now renders in the fallback
// stack. That is not a loss of an invariant, it is the RESTORING of one -- every
// other family in the registry is latin + latin-ext only, and gen_fonts.cjs says
// why in its own header: the ranges are "deliberately identical for every face", so
// that Polish or German never falls back inconsistently BETWEEN fonts. Inter having
// wider coverage than its neighbours was the anomaly.
import App from "./App.jsx";
import { initSentry, Sentry, isDevHost } from "./observability/sentry.js";
import { bootAccentTheme } from "./state/accentTheme";
// T997: side-effect only -- installs one passive pointerdown listener that
// reflects the real pointerType onto <html data-pointer>, so stylesheets can
// tell a finger from a mouse on a phone in Chrome's "Desktop site", where
// `@media (pointer: coarse)` reports the opposite of the truth.
import "./state/pointerModality";
import { installTouchVariant } from "./state/deviceFrame";   // T2591
import { i18nReady } from "./i18n";
import { prefetchPageConfig, pageIdFromPath } from './state/pageConfigPrefetch';   // T1580
import { withDraft } from './state/interfaceView';   // T1580
import { warmParts } from "./components/lazyPart";   // T2647

// T1580: the page config is requested HERE, in parallel with /api/auth/me, rather
// than after <Protected> stops showing its spinner. usePageEditor takes the promise
// only when the URL matches the one it would have asked for -- see the module for
// why that comparison is the safety, not the optimisation.
const _prefetchId = pageIdFromPath(window.location.pathname);
if (_prefetchId) prefetchPageConfig(withDraft(`/api/page-config/${_prefetchId}`));

class EB extends Component {
  constructor(p) { super(p); this.state = { err: null }; }
  static getDerivedStateFromError(e) { return { err: e }; }
  componentDidCatch(err, info) {
    try { Sentry.captureException(err, { contexts: { react: { componentStack: info?.componentStack } } }); } catch {}
  }
  render() {
    if (this.state.err) {
      if (isDevHost()) return (
        <div style={{padding:20,fontFamily:'monospace',background:'#fee2e2',border:'2px solid #ef4444',margin:16,borderRadius:'calc(8px * var(--radius-factor, 1))',maxWidth:'90vw'/* edablo-lint-allow-overlay: the boot-error overlay draws when the app FAILED to start, so it may not depend on a token that the same failure could have taken with it (index.css unparsed, a var undefined) -- a literal is the point here, not an oversight */,overflow:'auto'}}>
          <b className="text-sm" style={{color:'#991b1b',display:'block',marginBottom:8 }}>RENDER ERROR (Error Boundary):</b>
          <pre className="text-xs" style={{color:'#7f1d1d',whiteSpace:'pre-wrap',margin:0}}>{String(this.state.err?.message)}\n\n{String(this.state.err?.stack)}</pre>
        </div>
      );
      return (
        <div style={{minHeight:'100vh',display:'flex',alignItems:'center',justifyContent:'center',padding:24,background:'var(--canvas)'}}>
          <div style={{maxWidth:420,textAlign:'center',background:'var(--surface)',border:'1px solid var(--line)',borderRadius:'calc(12px * var(--radius-factor, 1))',padding:'32px 28px',boxShadow:'var(--shadow-card)'}}>
            <div className="text-lg" style={{fontWeight:600,color:'var(--fg)',marginBottom:8}}>Something went wrong</div>
            <div className="text-sm" style={{color:'var(--fg-faint)',marginBottom:20,lineHeight:1.5}}>This page ran into an unexpected error. Reloading usually fixes it.</div>
            <button onClick={() => window.location.reload()} style={{background:ACCENT,color:'var(--accent-fg)',border:'none',borderRadius:'calc(8px * var(--radius-factor, 1))',padding:'9px 20px',fontWeight:500,cursor:'pointer'}} className="text-sm">Reload</button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

initSentry();
installTouchVariant();   // T2591: the device preview plays a touch screen; nothing elsewhere

// Stale-chunk recovery: after a deploy the content-hashed chunk filenames change,
// so a tab still running the PREVIOUS build 404s when it lazy-loads a chunk whose
// name the old index referenced (e.g. iconLibrary-<oldhash>.js) -> Vite fires
// `vite:preloadError`. Reload once to pick up the fresh index. A short time-window
// guard (sessionStorage) prevents a reload loop if the asset is genuinely gone
// rather than merely stale (within the window we fall through -> the error still
// surfaces so a real regression stays visible).
window.addEventListener('vite:preloadError', (e) => {
  try {
    const KEY = '_vitePreloadReloadAt';
    const last = Number(sessionStorage.getItem(KEY) || 0);
    if (Date.now() - last < 20000) return;   // reloaded very recently -> don't loop
    sessionStorage.setItem(KEY, String(Date.now()));
    e.preventDefault();                        // suppress the rethrow; we're reloading
    window.location.reload();
  } catch {
    window.location.reload();
  }
});

// T100: paint accent vars from the cached sidebar colour before the first render
// so var(--accent)-driven chrome doesn't flash the orange index.css fallback on
// refresh. Runs synchronously at module load, before mount() (which awaits i18n),
// so :root carries the real tenant hue before anything paints. No-op when nothing
// is cached (resolves to the same orange the CSS fallback already shows).
bootAccentTheme();

// Gate the first paint on i18n being ready so translations (and the active
// language) are present on the very first render — no flash of raw keys. We mount
// regardless of outcome: if a namespace ever fails to load, components degrade to
// the EN fallback / key, which is safe. (T34)
function mount() {
  createRoot(document.getElementById("root")).render(
    <StrictMode>
      <EB>
        <App />
      </EB>
    </StrictMode>
  );
}
i18nReady.then(mount, mount);
warmParts();
