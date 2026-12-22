// SPDX-License-Identifier: AGPL-3.0-or-later
// state/sidebarEditStore.js — T849: in-place sidebar editing.
// Tiny module store around the SAME full-config draft the Setup modal edits
// (components/sidebarDraft.js). Loaded lazily on the first edit gesture
// (right-click / drag); every mutation is optimistic (Sidebar re-renders from
// previewFromDraft immediately), persisted through the existing
// POST /api/sidebar/config/full (NS_DRAFT — end users keep seeing LIVE until an
// interface Publish), and pushed onto the global undoStore so Ctrl+Z / the
// Topbar Undo works on nav edits exactly like on data edits.
//
// Staleness contract: `edablo:menu-changed` fired by ANYONE ELSE (Setup-modal
// save, reset) invalidates the draft — the Sidebar falls back to the fresh
// server menu and the next in-place edit re-bootstraps. Our own persists mark
// themselves (selfEvents) so they do not drop the draft they just saved.
import { useEffect, useState } from 'react';
// T1782: saveSidebarWithRev, not saveSidebarFull -- the revision handshake
// lives in sidebarDraft because BOTH writers need it and a guard that
// depends on which screen you saved from is worse than none.
import { loadSidebarDraft, saveSidebarWithRev, staleSidebarMessage } from '../components/sidebarDraft';
import { undoStore } from './undoStore';
import { showToast } from '../utils/toast';

let full = null;      // editable draft once loaded (null = render from server menu)
let loading = null;   // in-flight bootstrap promise
let selfEvents = 0;   // pending menu-changed dispatches we caused ourselves
const listeners = new Set();
const emit = () => { listeners.forEach(l => { try { l(); } catch { /* noop */ } }); };

export const subscribeSidebarEdit = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

// Kick off the lazy bootstrap (first right-click / drag start). Safe to call
// repeatedly. Rejects on an EMPTY seed: a transient fetch failure must never
// let a follow-up mutation persist `sections: []` and wipe the tenant's nav
// (T831 class — fail closed, not open).
export function ensureSidebarDraft() {
  if (full) return Promise.resolve(full);
  if (!loading) {
    loading = loadSidebarDraft()
      .then(({ seed }) => {
        if (!seed.sections.length) throw new Error('sidebar config unavailable');
        full = seed; loading = null; emit(); return full;
      })
      .catch(err => { loading = null; throw err; });
  }
  return loading;
}

// T1859: `deletePagesOnPublish` = page ids the designer chose to delete with
// the next Publish. Not part of the menu: the server queues them and strips the
// key before writing full_config.
async function persist(cfg, deletePagesOnPublish = null) {
  emit();
  try {
    await saveSidebarWithRev({
      ...(deletePagesOnPublish?.length ? { deletePagesOnPublish } : {}),
      sections: cfg.sections,
      globalColor: cfg.globalColor ?? null,
      accentColor: cfg.accentColor ?? null, // T938: in-place saves must not wipe the accent override
      sidebarTone: cfg.sidebarTone ?? null, // T952: ditto for the tone
      panel_roles: cfg.panel_roles ?? {},
      hideLogo: cfg.hideLogo ?? false,
      radius: cfg.radius ?? null, // T1923: in-place saves must not wipe the tenant's corners
      font: cfg.font ?? null,     // T1923: ...nor its font
    });
    // Refresh the canonical menu everywhere (menuCache, Topbar). Marked as self
    // so the invalidation listener below keeps the draft we just saved.
    selfEvents += 1;
    window.dispatchEvent(new CustomEvent('edablo:menu-changed'));
    return true;
  } catch (err) {
    // T1782: a stale 409 is not a failure to retry -- it means somebody saved a
    // newer menu. Say that, and DROP the draft so the next edit gesture
    // re-bootstraps from the server; keeping it would leave the person editing
    // a version that no longer exists and 409-ing on every save after this.
    const stale = staleSidebarMessage(err);
    showToast(stale || ('Sidebar save failed: ' + (err?.message || 'error')), 'error');
    if (stale) full = null;
    return false;
  } finally { emit(); }
}

// Undo/redo replay: set + persist a whole config (no new undo step).
async function applyCfg(cfg, deletePagesOnPublish = null) { full = cfg; emit(); return persist(cfg, deletePagesOnPublish); }

// One in-place edit: fn(prevCfg) -> nextCfg (pure helpers from sidebarDraft).
// Optimistic; reverts + toasts when the save fails; one undo step per call.
// T1859: `opts.deletePagesOnPublish` queues pages with this save. Undo needs no
// counterpart -- the restored menu lists them again and the server drops them
// from the queue on that save; redo queues them again.
export async function mutateSidebar(fn, label, opts = {}) {
  const queue = opts.deletePagesOnPublish || null;
  let prev;
  try { prev = full ?? await ensureSidebarDraft(); }
  catch (err) {
    showToast('Sidebar config load failed: ' + (err?.message || 'error'), 'error');
    return false;
  }
  const next = fn(prev);
  if (!next || next === prev) return false;
  full = next; emit();
  const ok = await persist(next, queue);
  if (!ok) { full = prev; emit(); return false; }
  undoStore.recordAction({
    label: label || 'Edit sidebar',
    kind: 'data', op: 'sidebar',
    undo: () => applyCfg(prev),
    redo: () => applyCfg(next, queue),
  });
  return true;
}

// React binding: re-render on store changes, return the current draft (null
// until the first edit gesture of the session).
export function useSidebarEditDraft() {
  const [, setTick] = useState(0);
  useEffect(() => subscribeSidebarEdit(() => setTick(t => t + 1)), []);
  return full;
}

if (typeof window !== 'undefined') {
  window.addEventListener('edablo:menu-changed', () => {
    if (selfEvents > 0) { selfEvents -= 1; return; }
    if (full) { full = null; emit(); }
  });
}
