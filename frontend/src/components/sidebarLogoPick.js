// SPDX-License-Identifier: AGPL-3.0-or-later
// components/sidebarLogoPick.js -- ONE rule for which sidebar logo file is shown
// and how it is drawn (T2420). The real sidebar and the Setup-modal previews both
// call it, so the preview can no longer disagree with the bar (before: the "Light"
// preview of a dark-tone sidebar inverted the light file while the bar showed the
// dark file).
//   darkChrome=false (light bar): light file as-is (multiply) -> else the dark file
//     flattened to black ink, so a tenant with only a dark logo still sees one.
//   darkChrome=true  (dark bar):  dark file as-is -> else the light file flattened
//     to white ink (the old single-logo behaviour, so one-logo tenants are unchanged).
// Returns null when neither file exists (caller draws the default lockup).
export function pickSidebarLogo(lightUrl, darkUrl, darkChrome) {
  if (darkChrome) {
    if (darkUrl) return { url: darkUrl, style: { mixBlendMode: 'normal', filter: 'none' } };
    if (lightUrl) return { url: lightUrl, style: { mixBlendMode: 'normal', filter: 'brightness(0) invert(1)' } };
    return null;
  }
  if (lightUrl) return { url: lightUrl, style: { mixBlendMode: 'multiply', filter: 'none' } };
  if (darkUrl) return { url: darkUrl, style: { mixBlendMode: 'multiply', filter: 'brightness(0)' } };
  return null;
}
