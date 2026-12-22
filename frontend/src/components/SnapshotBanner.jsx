// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SnapshotBanner.jsx
// Fixed top bar shown while browsing a read-only data snapshot. Mirrors the
// update-banner pattern in Layout.jsx. Exiting reloads back to live data.
import { Camera, X } from "lucide-react";
import { getActiveSnapshot, exitSnapshot } from "../api/client";

export default function SnapshotBanner() {
  const snap = getActiveSnapshot();
  if (!snap) return null;
  const when = snap.created_at ? new Date(snap.created_at).toLocaleString() : "";
  return (
    <div className="flex items-center justify-between gap-3 px-4 py-2 bg-amber-500 text-white text-sm shrink-0 z-40">
      <div className="flex items-center gap-2 min-w-0">
        <Camera size={16} className="shrink-0" />
        <span className="truncate">
          Viewing snapshot{snap.label ? ` “${snap.label}”` : ""}{when ? ` from ${when}` : ""} — read-only
        </span>
      </div>
      <button onClick={exitSnapshot}
        className="flex items-center gap-1 px-3 py-1 bg-white text-amber-600 font-semibold rounded-lg text-xs hover:bg-amber-50 transition-colors shrink-0">{/* edablo-lint-allow-literal (white pill on the amber banner) */}
        <X size={12} /> Exit snapshot
      </button>
    </div>
  );
}
