// SPDX-License-Identifier: AGPL-3.0-or-later
// T764 group B (the maintainer, 2026-08-26): the system overlays stop being an
// exception -- card, spinner and status all ride theme tokens. The card was
// already on bg-popover; what stayed literal was the spinner (#f97316), the
// circle behind it (bg-orange-100) and the status glyphs. Accepted with the
// trade-off named at decision time: the spinner now follows the TENANT's
// accent, so these screens no longer look identical across tenants.
// components/ForceReloadOverlay.jsx — blocking "updating" plansza for a FORCED
// refresh. When an update or an interface Publish was marked "Force refresh",
// DbHealthContext flips versionStatus.forced and this overlay covers the screen
// (blur, no dismiss) while versionStatus reloads the tab onto the new version.
// Unlike the gentle UpdateToast the user gets no choice — used when stale content
// must not stay on screen (e.g. a permissions fix).
import { Loader2 } from 'lucide-react';
import { Z } from '../constants';   // T1600: the layer scale
import { useVersionStatus } from '../state/versionStatus';

export default function ForceReloadOverlay() {
  const { forced } = useVersionStatus();
  if (!forced) return null;
  return (
    <div
      className="fixed inset-0 flex items-center justify-center"
      // T1600: Z.alert -- "you must reload" is unreadable under the dialog it is
      // about, and a dialog opened FROM a modal used to sit higher than this.
      style={{ zIndex: Z.alert, background: 'rgba(15, 23, 42, 0.65)', backdropFilter: 'blur(4px)' }}
    >
      <div className="bg-popover rounded-2xl shadow-modal p-10 flex flex-col items-center w-full max-w-sm mx-4 text-center">
        <div className="w-16 h-16 rounded-full bg-accent-bg flex items-center justify-center mb-6">
          <Loader2 size={30} className="animate-spin" stroke="var(--accent)" strokeWidth={2} />
        </div>
        <h2 className="text-lg font-semibold text-fg mb-2">
          Updating to the latest version
        </h2>
        <p className="text-sm text-fg-faint leading-relaxed">
          Applying an update now — your work is saved. This page will refresh in a moment.
        </p>
        <p className="text-xs text-fg-faint mt-6">Reloading…</p>
      </div>
    </div>
  );
}
