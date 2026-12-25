// SPDX-License-Identifier: AGPL-3.0-or-later
// components/BetaChannelControls.jsx — T84-S1: enter/exit the beta build.
//
// Mounted once in the Topbar. Two responsibilities:
//   1. Opens the "BETA BUILD" confirmation popup when it receives the
//      `edablo:open-beta-channel` event — dispatched by RIGHT-CLICKING the "Designer"
//      segment of the mode pill (ViewAsMenu) while Designer mode is active.
//      Deliberately not a visible "enter beta" button — beta is a temporary debug
//      entry, not a routine control, so it stays off the chrome until invoked.
//      (Replaces the earlier hidden Ctrl/Cmd+Shift+B shortcut.)
//   2. A small persistent "BETA" indicator that shows ONLY while this session is
//      actually being served by the beta build (DbHealthContext.channel === 'beta',
//      i.e. the serving process's PANEL_ENV). It reminds the user they're on test
//      code and is the obvious one-click way back (opens the same popup, which on
//      beta reads "Exit to live build"). On live, nothing renders here.
//
// "channel" comes from /api/health via DbHealthContext (what ACTUALLY answered),
// not the cookie (what was requested), so the badge never lies if Caddy didn't route.

import { useState, useEffect } from 'react';
import { FlaskConical } from 'lucide-react';
import { useDbHealth } from '../context/DbHealthContext';
import BetaChannelModal from './BetaChannelModal';
import { isDeviceFrame } from '../state/deviceFrame';   // T2591

// T2223: `className` lands on the badge (the Topbar passes its flex order). The
// badge is no longer `hidden sm:flex`: on a folded phone it was the only way back
// to the live build, and it was gone.
export default function BetaChannelControls({ className = '' }) {
  const { channel } = useDbHealth() ?? {};
  const [open, setOpen] = useState(false);
  const onBeta = channel === 'beta' && !isDeviceFrame();   // T2591: the build is one per browser; switch it outside the preview

  // Hidden entry: the modal is opened by RIGHT-CLICKING the "Designer" segment of
  // the interface mode pill (ViewAsMenu) while Designer mode is active, which
  // dispatches `edablo:open-beta-channel`. This replaces the old Ctrl+Shift+B
  // shortcut — beta entry now lives behind the (canDesign-gated) Designer pill.
  useEffect(() => {
    const h = () => setOpen(true);
    window.addEventListener('edablo:open-beta-channel', h);
    return () => window.removeEventListener('edablo:open-beta-channel', h);
  }, []);

  return (
    <>
      {onBeta && (
        <button
          onClick={() => setOpen(true)}
          title="You're on the BETA build (test code). Click to return to the live build."
          className={'flex-shrink-0 p-1.5 rounded-lg flex items-center justify-center transition-opacity hover:opacity-70 ' + className}
          style={{ color: '#f47c20' }}
        >
          <FlaskConical size={16} />
        </button>
      )}
      {open && <BetaChannelModal channel={channel} onClose={() => setOpen(false)} />}
    </>
  );
}
