// SPDX-License-Identifier: AGPL-3.0-or-later
// GlitchTip / Sentry error telemetry (T60-S1).
// The DSN is PUBLIC by design (send-only ingest key) — safe to ship in the bundle.
import * as Sentry from "@sentry/react";
import { isDevHost } from "../utils/env";
import { connectReporting } from "./report";   // T2647
import { maskEvent, maskBreadcrumb } from "./maskAddress";   // T2719
import { withoutSessionTracking } from "./sentryIntegrations";
import { isAnonymousRoute } from "../state/anonymousRoutes";   // T2194: a public form visitor is a person
import { createAudienceGate } from "./longtaskAudience";   // T2194
import { createLoafRing } from "./loafAttribution";   // T2281

// T2342: a build can name its own DSN, or none. The self-hosted image is built with
// VITE_SENTRY_DSN="". Empty or unset = no telemetry; there is no default address.
const DSN = import.meta.env?.VITE_SENTRY_DSN || "";

// Build-time injected commit SHA (see vite.config `define`). Guarded so it never throws
// when the define is absent (e.g. unit context). typeof on an undeclared id returns "undefined".
const RELEASE =
  typeof __SENTRY_RELEASE__ !== "undefined" ? __SENTRY_RELEASE__ : undefined;

let _started = false;

// Hostname-based dev detection lives in utils/env.js (single source of truth).
// Re-exported here so existing importers (main.jsx, WidgetErrorBoundary) keep
// their import path while the logic stays in one place.
export { isDevHost };

// T1350: is this browser one of OURS, driven by a script? Playwright sets
// `navigator.webdriver`, and our smoke/mobile_measure runs ship a HeadlessChrome UA.
// Measured in the 2026-09-02 audit: 97 of the last 100 `ui-longtask` events came from
// HeadlessChrome, i.e. the marker had quietly become a report on the CI box rather
// than on anyone's machine.
// T1518: exported, because it was needed OUTSIDE this file and the missing export is
// what let the same class come back. T1350 wrote this predicate and used it in exactly
// two places here, while `row-virt-degraded` in TableBody.jsx kept reporting our own
// smoke runs -- 12 of its 21 events were HeadlessChrome, and the one on 2026-09-03
// 21:53 delivered a Telegram alert about our own CI.
export function isAutomatedBrowser() {
  try {
    if (typeof navigator === "undefined") return false;
    return navigator.webdriver === true || /HeadlessChrome|Headless/.test(navigator.userAgent || "");
  } catch { return false; }
}

export function initSentry() {
  if (_started || !DSN) return;
  _started = true;
  const isDev = isDevHost();
  Sentry.init({
    dsn: DSN,
    environment: isDev ? "dev" : "production",
    release: RELEASE,
    // GlitchTip has no sessions; we only want errors + breadcrumbs, no performance tracing.
    // T1196: `autoSessionTracking` was dropped from the SDK (gone by v9) -- it is not
    // in @sentry/react 10 at all, so keeping it here would be a line that reads like a
    // setting and does nothing.
    // T1452: the sentence that used to follow -- "session tracking is off because no
    // session integration is enabled" -- was WRONG, and wrong in the direction that
    // costs traffic. `browserSessionIntegration()` is the last entry in the SDK's own
    // getDefaultIntegrations(), so removing the option turned the setting off while
    // leaving the behaviour on: 3-5 'session' envelopes per page load, all rejected by
    // GlitchTip, all paid for on a server that hosts both ends. Declining an integration
    // is what SDK 10 actually needs, and it has to be an ACT, not the absence of one.
    integrations: withoutSessionTracking,
    tracesSampleRate: 0,
    sendDefaultPii: false,
    // T897: a 401 that already started the redirect to /panel/login is expected
    // flow, not an error. The api client throws it so no caller can mistake a
    // blinked session for data; dropping it here keeps that change from turning
    // every session expiry into telemetry noise.
    // T1353: a 503 is the reconnect window, which already has its own UI and its own
    // words for the user -- _notifyDbError feeds DbOfflineOverlay, which says
    // "Reconnecting... your work is safe" and then "Connection lost" + Retry. Filing
    // it as an error adds nothing and costs a FRESH ISSUE PER RELEASE, because the
    // calling stack it groups on is minified and changes every build (the reason the
    // four telemetry markers pin their fingerprint). Measured: four issues, one event
    // each -- 25.08, 27.08, 29.08, 02.09 -- all the same restart.
    // 502 and 504 stay reported ON PURPOSE, even though the overlay covers them too:
    // they are also what a backend that is CRASHING rather than restarting looks like,
    // and in that case the browser is the only thing left able to report it.
    beforeBreadcrumb: maskBreadcrumb,   // T2719
    beforeSend: (event, hint) => {
      const err = hint?.originalException;
      if (err?.isAuthRedirect) return null;
      if (err?.status === 503) return null;
      // T1350: mark, do not drop. A real exception raised while the smoke suite drives
      // the app is still a real exception -- and smoke is often the only thing that
      // exercises that path -- so the tag exists to let triage (and the alert) tell an
      // automated run from a person's browser, not to hide one.
      if (isAutomatedBrowser()) { event.tags = { ...(event.tags || {}), automated: "true" }; }
      // T2117: React #185 names a bystander -- the first update after the nested-update
      // counter passed 50 -- so the frames cannot say who kept scheduling work. The
      // commit ring recorded by public/prepaint.js (block 6) can: attach it, flattened
      // to strings so the SDK's normalizeDepth does not fold it into "[Object]".
      if (/error #185\b/.test(String(err?.message || ""))) {
        try {
          const trace = window.__edabloCommitTrace?.();
          if (trace) event.extra = { ...(event.extra || {}), commit_trace: trace.lines, commit_trace_src: trace.src };
        } catch { /* a diagnostic must never cost the report it decorates */ }
      }
      return maskEvent(event);
    },
  });
  // Dev-only deterministic trigger to verify capture + sourcemap resolution from console.
  if (isDev) window.__sentryTest = (msg) => { throw new Error(msg || "T60-S1 sourcemap test"); };
  initLongtaskTelemetry();
}

// T2194: a ui-longtask is reported only for a signed-in person -- see longtaskAudience.js.
const _audience = createAudienceGate(
  (msg, opts) => Sentry.captureMessage(msg, opts),
  () => isAnonymousRoute(window.location?.pathname),
);
export const setTelemetryUser = _audience.setUser;
const captureForPerson = _audience.capture;
connectReporting({
  captureException: (...args) => Sentry.captureException(...args),
  captureMessage: (...args) => Sentry.captureMessage(...args),
  setTelemetryUser,
});

// Main-thread stall telemetry (switch-hang triage, 2026-07-03). GlitchTip only sees
// THROWN exceptions; a frozen UI throws nothing. Observe longtasks and report any
// single task >= 1s as a warning-level message with a ring buffer of the preceding
// tasks for context (a "train" of 100-300ms tasks reads clearly in the buffer).
// Capped at 5 events/session so a pathological machine can't flood the project.
// This is how we get hard numbers from a USER'S browser without asking for F12.
function initLongtaskTelemetry() {
  if (typeof PerformanceObserver === "undefined") return;
  // T1350: a longtask is an observation about the machine a PERSON is sitting at --
  // a scripted headless run on a shared server measures the server, and its numbers cannot
  // be acted on. This one marker is therefore suppressed for automation entirely
  // (unlike thrown errors above, which are only tagged): by 2026-09-02 it was
  // reporting us to ourselves 97 times out of 100.
  if (isAutomatedBrowser()) return;
  const recent = [];
  let sent = 0;
  let lastSentAt = -Infinity;
  // T2281: the longtask entry says WHEN, never WHAT. Long animation frames (Chrome
  // 123+) name the scripts that ran in each slow frame -- invoker, bundle position,
  // forced layout -- so a report carries its own attribution (loafAttribution.js).
  const loaf = createLoafRing();
  try {
    new PerformanceObserver((list) => { for (const f of list.getEntries()) loaf.push(f); })
      .observe({ type: "long-animation-frame", buffered: false });
  } catch { /* no LoAF support: reports go out without the `loaf` field, as before */ }
  try {
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) {
        recent.push({ t: Math.round(e.startTime), dur: Math.round(e.duration) });
        if (recent.length > 20) recent.shift();
        // Two triggers: (a) one monster task >= 1s, (b) a TRAIN of medium tasks —
        // total blocked time >= 2s inside the trailing 4s window. (b) is what a
        // perceived "hang" usually is on real machines: no single task crosses 1s,
        // but 300-800ms tasks run back-to-back and clicks never find a gap. The
        // first telemetry round missed exactly this (threshold-only) — hence (b).
        const winStart = e.startTime - 4000;
        let blocked = 0;
        for (const r of recent) if (r.t >= winStart) blocked += r.dur;
        const single = e.duration >= 1000;
        const train = blocked >= 2000;
        if ((single || train) && sent < 5 && e.startTime - lastSentAt > 10000) {
          sent++;
          lastSentAt = e.startTime;
          // T2281: sent ~1.5 s later, not from inside this callback -- the frame that
          // CONTAINS this task is reported only after it has rendered, so at this
          // moment its LoAF entry does not exist yet.
          const t0 = e.startTime, t1 = e.startTime + e.duration;
          const extra = {
            reason: single ? "single>=1s" : "train>=2s/4s",
            duration_ms: Math.round(e.duration),
            blocked_ms_in_4s: Math.round(blocked),
            at_ms: Math.round(e.startTime),
            visibility: document.visibilityState,   // T2327: a stall in a hidden tab froze nobody's screen
            path: window.location?.pathname,
            recent_longtasks: recent.slice(),
          };
          setTimeout(() => {
            try { extra.loaf = loaf.around(single ? t0 : t1 - 4000, t1); } catch { /* attribution is optional */ }
            captureForPerson("ui-longtask", {
              level: "warning",
              // Pinned so this marker stays ONE issue for good. Without it GlitchTip
              // groups on message + calling stack, and that stack is minified
              // vendor-react whose frame names change every build -- so a recurring
              // marker fragmented into a new issue per release: 20 of the 24 open
              // entries were this one thing, and a real client-facing crash (T1132)
              // sat in the middle of them for five days. The trigger below is
              // unchanged; only the grouping is (T1133).
              fingerprint: ["ui-longtask"],
              extra,
            });
          }, 1500);
        }
      }
    }).observe({ type: "longtask", buffered: false });
  } catch { /* browsers without longtask support: telemetry silently off */ }
}

export { Sentry };
