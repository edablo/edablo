// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/healthSeverity.js — T1149 S2: ONE source for how a health issue looks.
//
// The scan (backend/health_scan.py) grades every issue `error` or `warn`:
//   error — the dependency names the field that died, so we can say what broke
//   warn  — Baserow recorded the break but kept no name for the target
//           (observed only on count/rollup fields)
//
// Before this file the pair of colours lived in three places that had to agree
// and did not: the Raw Data status dot split them, the header triangle painted
// BOTH red (T694 shipped that gap knowingly, as "out of scope for S1/S2"), and
// the new Topbar pill would have been a third copy. A reader comparing a red
// dot with a red triangle had no way to tell the two severities apart, which
// makes the distinction the scan draws worthless at exactly the moment someone
// looks at it.
//
// Status colours are literals on purpose — like the Backlog dot and the deploy
// dot, they must NOT follow the tenant accent, because "broken" is a statement
// about the system, not a piece of the tenant's brand.
export const SEV_COLOR = {
  error: '#dc2626',   // edablo-lint-allow-literal (status colour, deliberately not the tenant accent)
  warn:  '#d97706',   // edablo-lint-allow-literal (status colour, deliberately not the tenant accent)
};

// Colour for a severity, defaulting to the weaker claim: an unknown grade must
// never be painted as the confident one.
export const sevColor = (sev) => SEV_COLOR[sev] || SEV_COLOR.warn;

// The worst severity present in a list of issues (or of {severity} rows).
export const worstSeverity = (list) =>
  (Array.isArray(list) && list.some(i => i?.severity === 'error')) ? 'error' : 'warn';

// Tooltip / label wording. The two grades are DIFFERENT CLAIMS, not two shades
// of the same one, so they get different sentences: naming the dead target when
// we know it, and admitting we do not when we do not. "Broken reference" alone
// read as if the name had been withheld rather than lost.
export function brokenMessage(names) {
  const list = Array.isArray(names) ? names.filter(Boolean) : [];
  return list.length
    ? `Broken — references deleted field${list.length > 1 ? 's' : ''} ${list.join(', ')}`
    : 'Broken reference — the deleted field’s name was not kept';
}
