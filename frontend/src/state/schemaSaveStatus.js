// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect } from 'react';

// T192: background schema saves (conditional-rollup edits). The field editor
// closes immediately on Save; the actual GET+PUT runs detached and reports
// here. SchemaSaveIndicator (mounted in Layout) renders the active jobs as a
// small bottom-right pill: spinner while saving, a brief check on success,
// a persistent dismissible error on failure.
//
// enqueueSchemaSave(key, fn) serializes jobs per key (we key by table id):
// the conditional-rollup save is a read-modify-write of the WHOLE per-table
// sidecar (GET current -> merge my entry -> PUT all), so two concurrent saves
// of the same table would race last-writer-wins and silently drop the first
// edit. The queue makes the second save re-GET AFTER the first PUT landed.

const DONE_LINGER_MS = 2500;   // how long the green "Saved" state stays visible

let _seq = 0;
let _jobs = [];                // [{ id, label, state: 'saving'|'done'|'error', error }]
const listeners = new Set();
const emit = () => listeners.forEach(l => { try { l(); } catch { /* noop */ } });

export function beginSchemaSave(label) {
  const id = ++_seq;
  _jobs = [..._jobs, { id, label: label || 'field', state: 'saving', error: null }];
  emit();
  return id;
}

export function endSchemaSave(id, ok, errMsg = null) {
  const job = _jobs.find(j => j.id === id);
  if (!job) return;
  if (ok) {
    _jobs = _jobs.map(j => (j.id === id ? { ...j, state: 'done' } : j));
    emit();
    setTimeout(() => { _jobs = _jobs.filter(j => j.id !== id); emit(); }, DONE_LINGER_MS);
  } else {
    _jobs = _jobs.map(j => (j.id === id ? { ...j, state: 'error', error: errMsg || 'Save failed' } : j));
    emit();
  }
}

export function dismissSchemaSave(id) {
  _jobs = _jobs.filter(j => j.id !== id);
  emit();
}

export function useSchemaSaveJobs() {
  const [, force] = useState(0);
  useEffect(() => {
    const fn = () => force(n => n + 1);
    listeners.add(fn);
    return () => { listeners.delete(fn); };
  }, []);
  return _jobs;
}

// Per-key promise chain. Returns the caller's OWN promise (so a foreground
// caller can await its result / catch its error); the internal chain swallows
// rejections so one failed job never blocks the next.
const _chains = new Map();
export function enqueueSchemaSave(key, fn) {
  const prev = _chains.get(key) || Promise.resolve();
  const run = prev.catch(() => {}).then(() => fn());
  _chains.set(key, run.catch(() => {}));
  return run;
}

// T194: open-field-editor guard. A background save (T192/T193) finishes and
// dispatches `edablo:schema-changed`; RawDataPage remounts the grid on that event
// (schemaVer in the ViewRouter key) so structural column changes appear. But
// FieldEditorModal is a CHILD of the grid, so a remount fired while the user is
// editing ANOTHER field destroys that open editor. This tiny counter lets
// RawDataPage DEFER the remount while any editor is open (the grid still
// refreshes its data in place via its own loadBrData listener) and flush the
// deferred remount once the last editor closes.
let _openEditors = 0;
const _edListeners = new Set();
const _edEmit = () => _edListeners.forEach(l => { try { l(); } catch { /* noop */ } });
export function fieldEditorOpened() { _openEditors += 1; _edEmit(); }
export function fieldEditorClosed() { _openEditors = Math.max(0, _openEditors - 1); _edEmit(); }
export function fieldEditorOpenCount() { return _openEditors; }
export function subscribeFieldEditors(fn) { _edListeners.add(fn); return () => { _edListeners.delete(fn); }; }
