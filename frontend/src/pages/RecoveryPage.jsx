// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/RecoveryPage.jsx — Workspace > Recovery (owner-only).  (T71-S1)
// Self-service data restore, sitting beside Snapshots in the data area. The
// list / open / cherry-pick / undo UI is RecoveryTab; this page only supplies
// the owner gate, page chrome, and a theme-aware palette.
import { LifeBuoy } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ACCENT } from '../constants';
import { isSelfHosted, recoveryOn } from '../config/systemSections';
import RecoveryTab from '../components/RecoveryTab';

export default function RecoveryPage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';
  const P = { text: 'var(--fg)', border: 'var(--line)', active: ACCENT, hover: 'var(--surface-2)' };

  // T2356: the route stays (a bookmark lands here), but /api/recovery is 404 there.
  // T2642: unless the installation switched Recovery on (./recovery.sh nightly).
  if (isSelfHosted(user) && !recoveryOn(user)) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center" style={{ color: 'var(--fg-faint)' }}>
        <LifeBuoy size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">Recovery is switched off in this installation. Whoever runs the server can switch it on with ./recovery.sh nightly; backups of the whole server are made with ./backup.sh.</p>
      </div>
    );
  }

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center" style={{ color: 'var(--fg-faint)' }}>
        <LifeBuoy size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners only.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <LifeBuoy size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>Recovery</h1>
        </div>
        <div className="rounded-xl shadow-sm p-5" style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
          <RecoveryTab user={user} P={P} />
        </div>
      </div>
    </div>
  );
}
