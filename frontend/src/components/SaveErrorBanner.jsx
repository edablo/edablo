// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * components/SaveErrorBanner.jsx -- T834 S1, carved out of InterfacePage under T1534.
 *
 * A failed save has to stay on screen. The toast fires once and fades; this
 * banner is the STATE, and it lives exactly as long as the draft on disk is
 * behind what the designer is looking at.
 *
 * Two branches, and the split is about IDENTITY rather than severity: 409 (the
 * config names a different page) and 'stale' (the edit belongs to a different
 * page) are both conflicts a Retry cannot help, because a retry re-sends exactly
 * the body that was just refused -- so they offer Reload. Everything else keeps
 * the work and offers Retry. (T862 joined 'stale' to that branch.)
 *
 * WHY IT IS A COMPONENT: it left InterfacePage because that function stands at
 * its size cap with zero headroom, and a measured window scan named this block
 * as the cleanest remaining seam -- zero names leaving, four entering
 * (`saveError`, `retrySave`, `clearSaveError`, plus the `editMode` guard that
 * stays at the host), and not one of them is STATE owned by the page (KL-943).
 * It is a whole thing on its own terms: "what the designer sees when a save
 * fails" can be described without mentioning anything else on that page.
 */
import { AlertTriangle, RotateCw } from 'lucide-react';

export default function SaveErrorBanner({ error, onRetry, onDismiss }) {
  if (!error) return null;
  // The host used to guard on `editMode && saveError`; the editMode half stays
  // there (it is the page's mode, not the banner's business) and the null check
  // moves here, so a caller cannot render an empty red bar by forgetting it.
  const saveError = error;
  const retrySave = onRetry;
  const clearSaveError = onDismiss;
  return (
      <div className="flex items-center justify-between gap-3 px-4 py-2 bg-red-500 text-white text-sm shrink-0 z-40">
        <div className="flex items-center gap-2 min-w-0">
          <AlertTriangle size={16} className="shrink-0" />
          <span className="truncate">
            {/* T1767: 409 has TWO causes now and they read as opposite things to
                the person in front of it. `stale_page_config` means a colleague
                saved -- normal, their work is intact, load it. The older 409
                means THIS browser holds a config naming another page, which is
                a fault. Showing the fault wording for a colleague's edit sends a
                designer hunting a corrupt file that does not exist, so the CODE
                decides and the status no longer does. */}
            {saveError.code === 'stale_page_config'
              ? 'Not saved: someone else changed this page after you opened it. Nothing of theirs was overwritten — load their version, or compare the snapshots in .history.'
              : saveError.status === 409
              ? 'Not saved: this page config declares a different page ID, so the server refused the write. Reload the page; if it repeats, the config file needs fixing.'
              : saveError.status === 'stale'
              ? 'Not saved: that edit belongs to a different page, so it was discarded before it was sent. Reload the page if anything looks wrong.'
              : saveError.status === 403
              ? 'Not saved: you do not have permission to edit this interface.'
              : `Not saved${saveError.status && saveError.status !== 'unknown' && saveError.status !== 'network' ? ` (error ${saveError.status})` : ''}. Your changes are still here — retry or keep editing.`}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          {/* T862: 'stale' joins 409 on the Reload branch — both are identity
              conflicts, and a Retry would re-send exactly the body that was
              just refused. */}
          {(saveError.status === 409 || saveError.status === 'stale') ? (
            /* Reload is the right verb for all three: a retry re-sends the body
               that was just refused. For a stale config it also fetches the
               colleague's version, which is what the designer needs next. */
            <button onClick={() => window.location.reload()}
              className="px-3 py-1 rounded-lg text-xs font-semibold bg-red-600 hover:bg-red-700 transition-colors">
              Reload
            </button>
          ) : (
            <button onClick={retrySave}
              className="flex items-center gap-1 px-3 py-1 rounded-lg text-xs font-semibold bg-red-600 hover:bg-red-700 transition-colors">
              <RotateCw size={12} /> Retry
            </button>
          )}
          <button onClick={clearSaveError} title="Dismiss this warning (it returns on the next failed save)"
            className="px-2 py-1 rounded-lg text-xs bg-red-600 hover:bg-red-700 transition-colors">
            Dismiss
          </button>
        </div>
      </div>
  );
}
