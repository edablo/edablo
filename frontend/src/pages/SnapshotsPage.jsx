// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/SnapshotsPage.jsx — Workspace > Snapshots (owner-only).
// Read-only data snapshots, relocated out of the Settings modal to sit beside
// the Databases (Raw Data) area. A snapshot freezes the WHOLE tenant's data, so
// it belongs with the data it copies rather than nested under any single table.
// The list / create / browse / delete UI is SnapshotsTab, reused verbatim; this
// page only supplies the owner gate, page chrome, and a theme-aware palette.
import { Archive } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface } from '../utils/roles';   // T1151: designer reaches Workspace too
import { ACCENT } from '../constants';
import SnapshotsTab from '../components/SnapshotsTab';

export default function SnapshotsPage() {
  const { user } = useAuth();
  const { previewMode } = usePreview() ?? {};
  // T1151 (the maintainer, 2026-08-26): Snapshots is a Workspace surface the DESIGNER
  // capability may reach, not owner-only. Mirrors permissions.can_admin_workspace
  // on the server, which is what actually decides; this only picks what to draw.
  // Kept as one local const so the name below still reads as "may I open this".
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner'
    || canEditInterface(user, previewMode);
  // CSS vars resolve per theme, so one palette works in both light and dark.
  const P = { text: 'var(--fg)', border: 'var(--line)', active: ACCENT, hover: 'var(--surface-2)' };

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center" style={{ color: 'var(--fg-faint)' }}>
        <Archive size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners and designers.</p>
      </div>
    );
  }

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <Archive size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>Snapshots</h1>
        </div>
        <div className="rounded-xl shadow-sm p-5" style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
          <SnapshotsTab user={user} P={P} />
        </div>
      </div>
    </div>
  );
}
