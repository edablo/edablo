// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pendingPageSave.js
// Singleton bridge so the interface Publish control can flush any in-flight,
// debounced page-config save BEFORE it snapshots the draft -> live.
//
// Why this exists: usePageEditor batches config edits (e.g. column visibility
// toggles) behind a ~600ms debounced save. The Publish button lives in a
// separate component and used to POST /api/interface/publish immediately, so a
// toggle still sitting in the debounce timer was never written to the draft —
// publish copied the stale draft, and the post-publish reload then read that
// stale draft back, blanking the change ("columns went empty after publish").
//
// The active page editor registers its flush fn here; Publish awaits
// flushPendingPageSave() first, guaranteeing the draft on disk reflects the
// latest edit before it is promoted to live.

let _flush = null;

// Register the active editor's flush function. Returns an unregister fn for the
// effect cleanup so a stale (unmounted) editor never lingers as the registrant.
export function registerPageSaveFlush(fn) {
  _flush = fn;
  return () => { if (_flush === fn) _flush = null; };
}

// Await any pending page-config save and REPORT the verdict as { ok, status }.
// No-op (resolves { ok: true }) when nothing is registered or nothing is
// pending. Never throws — a flush failure must not block the publish the user
// explicitly asked for.
//
// T834 S2: it used to resolve void, which left publish unable to tell "nothing
// was pending" apart from "the write was refused". Since T830 save() reports
// and resolves false rather than throwing, that gap meant a rejected draft
// write was invisible here and publish promoted a stale draft while reporting
// success. Only an EXPLICIT { ok: false } from the registered editor blocks a
// publish: an editor that throws, or no editor at all, still resolves ok so the
// original never-block-the-publish contract holds.
export async function flushPendingPageSave() {
  const fn = _flush;
  if (!fn) return { ok: true };
  try { return (await fn()) ?? { ok: true }; } catch { return { ok: true }; /* best-effort */ }
}
