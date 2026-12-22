// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/imageDomains.js -- T2385 (the maintainer 2026-12-15): images from other websites.
//
// The content policy (img-src) stays strict, so a page never loads an image from another site
// directly. The owner lists the sites whose images are welcome (Workspace > API access >
// Allowed image domains); for those the SERVER fetches the picture and serves it from our own
// origin (/api/image-proxy), so the outside site never sees who looks at the page.
import { useEffect, useState } from 'react';
import { apiGet } from '../api/client';

const EMPTY = Object.freeze([]);
let _cache = null;          // string[] once read
let _pending = null;
const _subs = new Set();

export function loadImageDomains(force = false) {
  if (_cache && !force) return Promise.resolve(_cache);
  if (!_pending || force) {
    _pending = apiGet('/api/image-domains')
      .then(r => { _cache = Array.isArray(r?.domains) ? r.domains : []; _subs.forEach(fn => fn(_cache)); return _cache; })
      .catch(() => { _pending = null; return []; });   // a failed read = no site allowed, which only keeps today's behaviour
  }
  return _pending;
}

/** Called by the settings panel after a save, so every image on the page re-reads. */
export function setImageDomains(list) {
  _cache = Array.isArray(list) ? list : [];
  _pending = Promise.resolve(_cache);
  _subs.forEach(fn => fn(_cache));
}

export function useImageDomains() {
  const [d, setD] = useState(_cache || EMPTY);
  useEffect(() => {
    let alive = true;
    const fn = (v) => { if (alive) setD(v); };
    _subs.add(fn);
    loadImageDomains().then(fn);
    return () => { alive = false; _subs.delete(fn); };
  }, []);
  return d;
}

export function hostAllowed(host, domains) {
  const h = String(host || '').toLowerCase().replace(/\.$/, '');
  return (domains || []).some(d => h === d || h.endsWith('.' + d));
}

/** The address an <img> should use: the proxy for an allowed outside site, the address itself otherwise. */
export function proxiedImageSrc(src, domains) {
  const s = String(src || '').trim();
  if (!/^https?:\/\//i.test(s) || !domains?.length) return s;
  let host = '';
  try { host = new URL(s).hostname; } catch { return s; }
  return hostAllowed(host, domains) ? `/api/image-proxy?url=${encodeURIComponent(s)}` : s;
}
