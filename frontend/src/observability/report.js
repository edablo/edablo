// SPDX-License-Identifier: AGPL-3.0-or-later
// observability/report.js -- T2647: the way to error reporting for modules that the public
// demo page uses as well. The panel's entry loads sentry.js, which connects itself here
// before anything is drawn; the demo page reports nothing and does not load the library.
let to = null;

/** Called by sentry.js when it is evaluated. */
export function connectReporting(target) { to = target; }

export const Sentry = {
  captureException: (...args) => to?.captureException(...args),
  captureMessage: (...args) => to?.captureMessage(...args),
};
export const setTelemetryUser = (on) => to?.setTelemetryUser(on);
