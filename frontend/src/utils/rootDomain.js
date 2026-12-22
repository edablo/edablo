// SPDX-License-Identifier: AGPL-3.0-or-later
// The domain the tenants' subdomains live under, e.g. "example.com" for
// acme.example.com. VITE_ROOT_DOMAIN at build time, else the current host without
// its first label. Used by the multi-tenant screens only.
export function rootDomain() {
  const fixed = import.meta.env?.VITE_ROOT_DOMAIN;
  if (fixed) return fixed;
  const host = typeof window === 'undefined' ? '' : (window.location.hostname || '');
  const labels = host.split('.');
  return labels.length > 2 && !/^[\d.]+$/.test(host) ? labels.slice(1).join('.') : host;
}
