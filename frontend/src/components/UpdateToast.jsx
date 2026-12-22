// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UpdateToast.jsx - persistent "a new build is available" prompt (T875).
// Replaces the old Topbar VersionPill, which collided with the topbar icons on narrow
// screens and was easy to miss. This one slides up from the bottom on EVERY width
// (mobile and desktop) and is deliberately a little insistent: it cannot be dismissed
// for good - "remind me later" only snoozes it for a few minutes, then it comes back.
// It never blocks the UI (no backdrop), so the user can keep working and refresh when
// they reach a natural pause. Reads the versionStatus singleton (fed by DbHealthContext's
// build-version check + the app_update SSE event). Forced reloads still win: markForced()
// clears `available`, so this unmounts and ForceReloadOverlay takes over.
// Bottom-left (full width on mobile) to stay clear of SchemaSaveIndicator's bottom-right
// pills; the ephemeral Toast sits bottom-centre with a higher z-index and may briefly
// overlap on narrow screens, which is acceptable for a few seconds.
import { useEffect, useRef, useState } from 'react';
import { RotateCcw, Clock } from 'lucide-react';
import { versionStatus, useVersionStatus } from '../state/versionStatus';

const SNOOZE_MS = 5 * 60 * 1000;   // "Later" buys the user five minutes, not silence

export default function UpdateToast() {
  const { available } = useVersionStatus();
  const [snoozed, setSnoozed] = useState(false);
  const [shown, setShown]     = useState(false);   // drives the slide-up transition
  const timer = useRef(null);

  // Slide in on the frame after mount so the transition actually runs.
  useEffect(() => {
    if (!available || snoozed) { setShown(false); return undefined; }
    const id = requestAnimationFrame(() => setShown(true));
    return () => cancelAnimationFrame(id);
  }, [available, snoozed]);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  if (!available || snoozed) return null;

  const snooze = () => {
    setShown(false);
    setSnoozed(true);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setSnoozed(false), SNOOZE_MS);
  };

  return (
    <div
      className="fixed bottom-3 left-3 right-3 sm:bottom-4 sm:left-4 sm:right-auto sm:w-96"
      style={{
        zIndex: 9700,
        transform: shown ? 'translateY(0)' : 'translateY(150%)',
        transition: 'transform 220ms ease-out',
      }}
      role="status"
    >
      <div className="flex items-center gap-3 rounded-xl bg-accent text-accent-fg shadow-menu px-4 py-3">
        <RotateCcw size={18} className="shrink-0" />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold leading-tight">A new version is available</div>
          <div className="text-xs opacity-80 leading-tight mt-0.5">Refresh to get the latest changes.</div>
        </div>
        <button
          onClick={() => versionStatus.refreshNow()}
          className={"flex-shrink-0 rounded-lg bg-popover text-fg px-3 py-1.5 text-xs font-semibold hover:opacity-90 transition-opacity" /* edablo-lint-allow-radius: the Refresh BUTTON inside the toast -- a control (lg) using the popover token to stand out against the toast surface. */}
        >
          Refresh
        </button>
        <button
          onClick={snooze}
          aria-label="Remind me later"
          title="Remind me in 5 minutes"
          className="flex-shrink-0 p-1.5 rounded-lg opacity-70 hover:opacity-100 transition-opacity"
        >
          <Clock size={16} />
        </button>
      </div>
    </div>
  );
}
