// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateGallery.jsx — T2294: the template gallery (host).
//
// ONE place that shows and applies templates (decision 1). It is mounted once,
// in Layout, and opened by an event from anywhere: the Start screen's "Browse
// templates" tile and the Sidebar Setup's "From template" button both dispatch
// 'edablo:open-template-gallery'. It is reachable on a tenant with ZERO tables --
// the old picker greyed itself out there, asking for a table first, which is
// exactly the tenant that most needs something to look at.
//
// It needs nothing from the Sidebar Setup draft: the server creates the page
// (or the whole app) AND its menu entries, so "apply" is one request and its
// result is either everything or nothing.
//
// This file is the HOST only -- a listener and a lazy mount. The window itself
// (TemplateGalleryBody) and the page engine its preview draws with load on
// first open.
import { Suspense, useEffect, useState } from 'react';
import portal from '../../utils/portal';
import { useAuth } from '../../context/AuthContext';
import { canDesign } from '../../utils/roles';
import lazyWithReload from '../../utils/lazyWithReload';

export const OPEN_GALLERY_EVENT = 'edablo:open-template-gallery';
export const openTemplateGallery = () => window.dispatchEvent(new CustomEvent(OPEN_GALLERY_EVENT));

const TemplateGalleryBody = lazyWithReload(() => import('./TemplateGalleryBody'), 'template-gallery');

/** Mounted once (Layout). Renders nothing until asked, and nothing at all for
 *  someone without the designer capability (decision 8) -- the server refuses
 *  them anyway (403), this only keeps a dead door out of the DOM. */
export default function TemplateGallery() {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const allowed = canDesign(user);
  useEffect(() => {
    if (!allowed) return undefined;
    const raise = () => setOpen(true);
    window.addEventListener(OPEN_GALLERY_EVENT, raise);
    return () => window.removeEventListener(OPEN_GALLERY_EVENT, raise);
  }, [allowed]);
  if (!allowed || !open) return null;
  return portal(<Suspense fallback={null}><TemplateGalleryBody onClose={() => setOpen(false)} /></Suspense>);
}
