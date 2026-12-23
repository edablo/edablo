// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/rawData/useRawAdminOps.js
// T1479: the owner's admin ACTIONS on the Raw Data page, out of the page.
//
// ONE SUBJECT: changing what exists. Create a table, rename one, duplicate one;
// clone a database, snapshot it, detach it -- and the poll that watches a clone
// job to the end. The page around them lists, searches, filters and renders a
// grid; these are the only calls that CHANGE the workspace, and every one ends
// the same way: refetch, then tell the user.
//
// The hook OWNS the seven pieces of state those actions drive (`creating`,
// `createInBase`, `renamingId`, `menuState`, `dbMenuState`, `cloneJob`,
// `mutErr`) rather than taking setters, because nothing ABOVE this call reads
// them -- their only other readers are in the render, which gets them back from
// here. Same question that decided useTimerEntries one way and useSchemaThenRows
// the other, answered on evidence rather than habit: each of the seven was
// declared and first read on the same line.
//
// What it does NOT take over: table ORDER (sort A-Z, drag to reorder).
// Reordering is a view of the list, not a change to what exists, and it writes
// through a different endpoint with no undo step -- so it stays on the page,
// next to the list it reorders.

import { useState, useEffect, useCallback } from 'react';
import { apiPost, apiPatch } from '../../api/client';
import { cloneDatabase, cloneDatabaseStatus, detachDatabase } from '../../api/builder';
import { showToast, showLoadingToast, dismissToast } from '../../utils/toast';
import { afterTableCreated } from '../../state/tableAccess';   // T2561

export default function useRawAdminOps({ tables, activeId, fetchTables, fetchDbInfo, navigate, isOwner }) {
  // S3 table CRUD state
  const [creating,     setCreating]     = useState(false);  // showing the new-table input
  const [createInBase, setCreateInBase] = useState(null);   // T38-S5 multi-base: baseId currently creating a table in
  const [renamingId,   setRenamingId]   = useState(null);   // table id being renamed inline
  const [menuState,    setMenuState]    = useState(null);   // {table, anchor} for the ... menu
  const [dbMenuState,  setDbMenuState]  = useState(null);   // {anchor, base?} for the database ⋯ context menu (base = multi-base node)
  const [cloneJob,     setCloneJob]     = useState(null);   // T30: {jobId, sourceName, progress} while a base clone runs
  const [mutErr,       setMutErr]       = useState(null);    // create/rename error line

  // ── S3 table mutations ──────────────────────────────────────
  const createTable = useCallback(async (rawName, appId = null) => {
    setCreating(false);
    setCreateInBase(null);
    const nm = (rawName || '').trim();
    if (!nm) return;
    setMutErr(null);
    try {
      const created = await apiPost('/api/raw/tables', appId != null ? { name: nm, app_id: appId } : { name: nm });
      fetchTables();
      if (created?.id) navigate(`/workspace/databases/${created.id}`);
      afterTableCreated({ name: nm, ...created }, isOwner);
    } catch (e) {
      setMutErr(e?.message || 'Create failed');
    }
  }, [fetchTables, navigate, isOwner]);

  const commitRename = useCallback(async (id, rawName) => {
    setRenamingId(null);
    const nm   = (rawName || '').trim();
    const orig = tables?.find(t => t.id === id)?.name || '';
    if (!nm || nm === orig) return;
    setMutErr(null);
    try {
      await apiPatch(`/api/raw/tables/${id}`, { name: nm });
      fetchTables();
    } catch (e) {
      setMutErr(e?.message || 'Rename failed');
    }
  }, [tables, fetchTables]);

  const duplicateTable = useCallback(async (table) => {
    setMenuState(null);
    setMutErr(null);
    const toastId = showLoadingToast(`Duplicating "${table.name}"…`);
    try {
      const created = await apiPost(`/api/raw/tables/${table.id}/duplicate`, {});
      dismissToast(toastId);
      showToast(`Table duplicated`, 'success');
      fetchTables();
      if (created?.id) navigate(`/workspace/databases/${created.id}`);
      afterTableCreated({ name: `${table.name} (copy)`, ...created }, isOwner);
    } catch (e) {
      dismissToast(toastId);
      const msg = e?.message || 'Duplicate failed';
      setMutErr(msg);
      showToast(msg, 'error');
    }
  }, [fetchTables, navigate, isOwner]);
  // ── T30 writable base clone (native Baserow duplicate job) + T31.3 snapshot
  // entry from the base ⋮ menu. Fire-and-poll: kick the job, keep a
  // non-blocking corner card while it runs (the rest of the panel stays fully
  // usable), refresh bases+tables once the server confirms the attach.
  const startClone = useCallback(async (base) => {
    setDbMenuState(null);
    if (!base?.id) return;
    try {
      const r = await cloneDatabase(base.id);
      setCloneJob({ jobId: r.job_id, sourceName: base.name || '', progress: 0 });
    } catch (e) {
      showToast(e?.message || 'Duplicate failed', 'error');
    }
  }, []);

  const makeSnapshot = useCallback(async () => {
    // T31.3: snapshot entry point on the base node. Since T38-S6 one snapshot
    // atomically covers EVERY base of the tenant, so this is the same
    // tenant-wide create as the Settings tab — no per-base variant needed.
    setDbMenuState(null);
    const toastId = showLoadingToast('Creating snapshot…');
    try {
      await apiPost('/api/snapshots/create', { label: '' });
      dismissToast(toastId);
      showToast('Snapshot created', 'success');
    } catch (e) {
      dismissToast(toastId);
      showToast(e?.message || 'Snapshot failed', 'error');
    }
  }, []);

  // T1145: detach an extra base — the inverse of AddDatabaseModal's "Connect
  // existing". The server removes only the association (the Baserow base and
  // its rows stay put, re-connectable by id), so this refetches rather than
  // navigating away; the freed slot brings "Add database" back on its own.
  const detachBase = useCallback(async (base) => {
    setDbMenuState(null);
    if (!base?.id) return;
    try {
      await detachDatabase(base.id);
      fetchDbInfo();   // bases[] shrinks + a slot frees up
      fetchTables();   // its tables leave the grouped panel
      // The detached base may have owned the open table — that route 404s now.
      // Resolved from `tables` here, not from the activeTable memo: that memo is
      // declared further down the component, so naming it in the dep array
      // below would read it before its `const` is initialised.
      if (tables?.some(t => t.id === activeId && t.base_id === base.id)) {
        navigate('/workspace/databases', { replace: true });
      }
      showToast(`Base detached${base.name ? ` — ${base.name}` : ''}`, 'success');
    } catch (e) {
      showToast(e?.message || 'Detach failed', 'error');
    }
  }, [fetchDbInfo, fetchTables, tables, activeId, navigate]);

  // T2175: the error line answers ONE create/rename attempt, so it must not
  // outlive it -- it used to stay put through any navigation and clear only on
  // the next "New table". It now clears when the open table changes and on the
  // next click anywhere (armed a tick later, so the click that triggered the
  // failing commit does not clear its own answer).
  useEffect(() => { setMutErr(null); }, [activeId]);
  useEffect(() => {
    if (!mutErr) return;
    const clear = () => setMutErr(null);
    const arm = setTimeout(() => document.addEventListener('pointerdown', clear, { once: true }), 0);
    return () => { clearTimeout(arm); document.removeEventListener('pointerdown', clear); };
  }, [mutErr]);

  // Poll the clone job every 2 s; the attach happens server-side on 'finished'.
  useEffect(() => {
    if (!cloneJob?.jobId) return;
    let stop = false;
    const tick = async () => {
      try {
        const s = await cloneDatabaseStatus(cloneJob.jobId);
        if (stop) return;
        if (s.state === 'finished') {
          setCloneJob(null);
          showToast(`Database cloned${s.name ? ` — ${s.name}` : ''}`, 'success');
          fetchDbInfo();   // new base appears in bases[] (slot consumed)
          fetchTables();   // its tables join the grouped panel
        } else if (s.state === 'failed') {
          setCloneJob(null);
          showToast(s.error || 'Duplicate failed', 'error');
        } else {
          setCloneJob(c => (c ? { ...c, progress: s.progress ?? c.progress } : c));
        }
      } catch (e) {
        if (stop) return;
        setCloneJob(null);
        showToast(e?.message || 'Duplicate failed', 'error');
      }
    };
    const iv = setInterval(tick, 2000);
    tick();
    return () => { stop = true; clearInterval(iv); };
  }, [cloneJob?.jobId, fetchDbInfo, fetchTables]);
  return {
    creating, setCreating, createInBase, setCreateInBase,
    renamingId, setRenamingId, menuState, setMenuState,
    dbMenuState, setDbMenuState, cloneJob, mutErr, setMutErr,
    createTable, commitRename, duplicateTable,
    startClone, makeSnapshot, detachBase,
  };
}
