// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SidebarSetupMount.jsx -- T2647: the ear of the sidebar setup dialog.
// Always in the shell and light: it hears 'edablo:open-sidebar-setup' and only then
// brings the dialog itself (52 KB), telling it by `asked` that it was called.
import { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';
import { lazyDialog } from './lazyPart';

const SidebarSetupModal = lazyDialog(() => import('./SidebarSetupModal'), 'sidebarsetup');

export default function SidebarSetupMount({ onDraftChange }) {
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  const [asked, setAsked] = useState(0);
  useEffect(() => {
    // T849: parity with the backend gate (can_design) -- ANY designer of the
    // tenant may edit the sidebar, not just the owner role; never while previewing.
    const handler = () => { if (canEditInterface(user, previewMode)) setAsked(n => n + 1); };
    window.addEventListener('edablo:open-sidebar-setup', handler);
    return () => window.removeEventListener('edablo:open-sidebar-setup', handler);
  }, [user, previewMode]);
  return asked > 0 ? <SidebarSetupModal asked={asked} onDraftChange={onDraftChange} /> : null;
}
