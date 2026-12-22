// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiExtractMount.jsx -- T2149: AiExtractModal loaded by its first use.
//
// The modal opens on a window event, so a lazy one would miss the very event that
// asked for it. This stays in the page and holds that first event; once mounted the
// modal listens for itself.
import { Suspense, useEffect, useState } from 'react';
import lazyWithReload from '../utils/lazyWithReload';

const AiExtractModal = lazyWithReload(() => import('./AiExtractModal'), 'ai-extract');

export default function AiExtractMount() {
  const [first, setFirst] = useState(null);
  useEffect(() => {
    if (first) return undefined;
    const h = (e) => setFirst({ detail: e.detail });
    window.addEventListener('edablo:ai-extract', h);
    return () => window.removeEventListener('edablo:ai-extract', h);
  }, [first]);
  if (!first) return null;
  return <Suspense fallback={null}><AiExtractModal firstEvent={first} /></Suspense>;
}
