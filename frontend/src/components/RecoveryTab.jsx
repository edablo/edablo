// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecoveryTab.jsx  (T71-S1)
// Owner-only self-service restore. Reuses the Snapshots browser: opening a
// recovery point builds an isolated sandbox schema the owner can browse
// read-only (enterSnapshot), then cherry-pick rows back to LIVE. A bring-back
// auto-snapshots live first and is reversible ("Undo last restore").
//
// All recovery endpoints run against live (the snapshot read-only guard is
// bypassed for /api/recovery) and address the sandbox by explicit schema name,
// so the cherry-pick flow works without entering full-app browse mode.
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import UndoPreviewNote from "./UndoPreviewNote";
import PitrPicker from "./RecoveryPitrPicker";
import { fmtDate, fmtDuration, fmtBytes } from "./recoveryFormat";
import {
  LifeBuoy, Loader2, Eye, Trash2, RotateCcw, Check, ChevronLeft,
  ArrowRightToLine, AlertTriangle, History, RefreshCw, Pencil, X, Plus,
} from "lucide-react";
import { apiGet, apiPost, getActiveSnapshot, enterSnapshot, exitSnapshot } from "../api/client";
const WHITE_ON_STATUS = '#fff'; // edablo-lint-allow-literal (white text on status colours, correct in both themes)

// T2636: a restore and an Undo first keep the present state in a snapshot (tables, pages,
// every automation), which takes longer than the 15 s of an ordinary request. The same limit
// as on the Snapshots page; a "timed out" here invited a second restore while the first ran.
const LONG = { timeoutMs: 600_000, noOfflineReport: true };

// Server-side step names -> what the owner is actually waiting for. Unknown
// phases fall through to the raw value rather than to silence: a step this
// build has not heard of is still more informative than a spinner alone.
const PHASE_LABEL = {
  queued: "Queued",
  preparing: "Preparing",
  loading: "Loading the backup",
  decrypting: "Decrypting the backup",
  restoring: "Restoring the database copy",
  replaying: "Replaying to the exact moment",
  extracting: "Extracting this workspace",
  "cleaning up": "Cleaning up",
};
function cell(v) {
  if (v === null || v === undefined || v === "") return "—";
  const s = String(v);
  return s.length > 60 ? s.slice(0, 57) + "…" : s;
}

// T1748: a row comes back with its links and multi-select choices. What could
// NOT come back has to reach the person who pressed the button -- reporting it
// only in the audit log is the same silence this ticket is about, moved one
// layer down. Pure function of the response, so it lives out here rather than
// inside the component.
function linkFlash(res) {
  const notes = Array.isArray(res?.link_notes) ? res.link_notes : [];
  const moved = Number(res?.links_moved) || 0;
  let out = moved ? ` ${moved} link/choice value(s) restored too.` : "";
  if (notes.length) out += ` Not restored — ${notes.join("; ")}.`;
  return out;
}

// T1888: a moment before the tenant existed cannot hold its data -- the server
// refuses it (400) and, before T1888, the restore ran for minutes and then failed.
// So the picker's lower bound is the LATER of the backup window and the tenant's
// birth, which also corrects the "Any second between ..." sentence under it.
function withBornFloor(pitr, born) {
  if (!pitr || !born || !pitr.earliest) return pitr;
  return new Date(born) > new Date(pitr.earliest) ? { ...pitr, earliest: born } : pitr;
}

export default function RecoveryTab({ user, P }) {
  const muted = "var(--fg-muted)";
  const [points, setPoints] = useState([]);
  // T71-S3: any-second point-in-time window {available, earliest, latest}
  const [pitr, setPitr] = useState(null);
  const [installation, setInstallation] = useState(null);   // T2642: self-hosted level, disk, warnings
  const [pitrTime, setPitrTime] = useState("");
  const [jobs, setJobs] = useState([]);
  const [restores, setRestores] = useState([]);
  const [undoConfirm, setUndoConfirm] = useState(null);   // T2417: restore id awaiting its 2nd click
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [opening, setOpening] = useState("");        // point_id being opened
  const [confirmDiscard, setConfirmDiscard] = useState("");
  const active = getActiveSnapshot();

  // cherry-pick sub-state
  const [pickSchema, setPickSchema] = useState("");   // sandbox being cherry-picked
  const [tables, setTables] = useState(null);
  const [pickTable, setPickTable] = useState(null);   // {id,name,row_count}
  const [rowsData, setRowsData] = useState(null);     // {fields,rows,total}
  const [sel, setSel] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [confirmRestore, setConfirmRestore] = useState(false);
  const [flash, setFlash] = useState("");
  // T71-S2: diff vs live + full-table restore
  const [diffData, setDiffData] = useState(null);    // {lost,changed,added,snap_total,live_total}
  const [onlyFilter, setOnlyFilter] = useState("");  // '' | 'lost' | 'changed'
  const [confirmTable, setConfirmTable] = useState(false);
  const [busyTable, setBusyTable] = useState(false);
  // T71-S4: what-if edits inside the sandbox (live untouched)
  const [editRow, setEditRow] = useState(null);      // {id, values:{fieldId->string}}
  const [savingEdit, setSavingEdit] = useState(false);
  const [confirmSbxDel, setConfirmSbxDel] = useState(false);
  const [addingRow, setAddingRow] = useState(false);
  // T71-S5: full workspace rewind (type-to-confirm; the server re-checks)
  const [tenantOpen, setTenantOpen] = useState(false);
  const [tenantConfirm, setTenantConfirm] = useState("");
  const [busyTenant, setBusyTenant] = useState(false);

  const pollRef = useRef(null);

  async function loadAll() {
    setErr("");
    try {
      const [p, j, r] = await Promise.all([
        apiGet("/api/recovery/points"),
        apiGet("/api/recovery/jobs"),
        apiGet("/api/recovery/restores"),
      ]);
      setPoints(p?.list || []);
      setPitr(withBornFloor(p?.pitr, p?.born) || null);   // T1888
      setInstallation(p?.installation || null);
      setJobs(j?.list || []);
      setRestores(r?.list || []);
    } catch (e) {
      setErr(e?.message || "Failed to load recovery state");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => { loadAll(); return () => pollRef.current && clearInterval(pollRef.current); }, []);

  // Poll while a job is building. The interval BACKS OFF once a job has been
  // going for a couple of minutes (T1072): a point-in-time restore can run for
  // an hour, and a 3 s poll would mean over a thousand requests to watch one
  // progress bar. Fast while it is plausibly nearly done, calm afterwards.
  const building = jobs.some(j => j.status === "running");
  const pollMs = jobs.some(j => j.status === "running" && (j.elapsed_sec || 0) > 120) ? 10000 : 3000;
  useEffect(() => {
    if (!building) {
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
      return undefined;
    }
    const id = setInterval(async () => {
      try { const j = await apiGet("/api/recovery/jobs"); setJobs(j?.list || []); } catch {}
    }, pollMs);
    pollRef.current = id;
    return () => { clearInterval(id); if (pollRef.current === id) pollRef.current = null; };
  }, [building, pollMs]);

  async function onOpen(pointId) {
    setOpening(pointId); setErr("");
    try { await apiPost("/api/recovery/open", { source: "nightly", point_id: pointId }); await loadAll(); }
    catch (e) { setErr(e?.message || "Failed to open recovery point"); }
    finally { setOpening(""); }
  }
  // T71-S3: open an exact moment (datetime-local value, server validates window)
  async function onOpenPitr() {
    if (!pitrTime) return;
    setOpening("__pitr__"); setErr("");
    try { await apiPost("/api/recovery/open", { source: "pitr", target_time: pitrTime }); await loadAll(); }
    catch (e) { setErr(e?.message || "Failed to open point in time"); }
    finally { setOpening(""); }
  }
  async function onDiscard(schema) {
    if (confirmDiscard !== schema) { setConfirmDiscard(schema); return; }
    setErr("");
    try {
      await apiPost("/api/recovery/discard", { snap_schema: schema });
      if (pickSchema === schema) resetPick();
      setConfirmDiscard(""); await loadAll();
    } catch (e) { setErr(e?.message || "Failed to discard sandbox"); }
  }
  function onBrowse(j) {
    enterSnapshot({ id: j.id, schema_name: j.snap_schema, label: "Recovery · " + (j.point_label || ""), created_at: j.ready_at });
  }

  function resetPick() {
    setPickSchema(""); setTables(null); setPickTable(null); setRowsData(null);
    setSel(new Set()); setDiffData(null); setOnlyFilter(""); setConfirmTable(false); setConfirmRestore(false);
    setEditRow(null); setConfirmSbxDel(false);
    setTenantOpen(false); setTenantConfirm(""); setBusyTenant(false);
  }
  async function onPick(schema) {
    resetPick(); setPickSchema(schema); setErr("");
    try { const t = await apiGet(`/api/recovery/tables?schema=${encodeURIComponent(schema)}`); setTables(t?.list || []); }
    catch (e) { setErr(e?.message || "Failed to load tables"); }
  }
  async function loadRows(t, only) {
    setRowsData(null); setSel(new Set()); setEditRow(null); setConfirmSbxDel(false);
    try {
      const q = `schema=${encodeURIComponent(pickSchema)}&table_id=${t.id}&limit=500` + (only ? `&only=${only}` : "");
      const d = await apiGet(`/api/recovery/rows?${q}`);
      setRowsData(d);
    } catch (e) { setErr(e?.message || "Failed to load rows"); }
  }
  async function refreshDiff(t) {
    try {
      const d = await apiGet(`/api/recovery/diff?schema=${encodeURIComponent(pickSchema)}&table_id=${t.id}`);
      setDiffData(d);
    } catch { setDiffData(null); }
  }
  async function onOpenTable(t) {
    setPickTable(t); setRowsData(null); setSel(new Set()); setErr("");
    setDiffData(null); setOnlyFilter(""); setConfirmTable(false); setConfirmRestore(false);
    loadRows(t, "");
    refreshDiff(t);
  }
  function onFilter(t, only) {
    const next = onlyFilter === only ? "" : only;
    setOnlyFilter(next); setConfirmRestore(false);
    loadRows(t, next);
  }
  function toggle(id) {
    setSel(prev => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  }
  function toggleAll() {
    if (!rowsData) return;
    setSel(prev => prev.size === rowsData.rows.length ? new Set() : new Set(rowsData.rows.map(r => r.id)));
  }
  async function onRestore() {
    if (!confirmRestore) { setConfirmRestore(true); return; }
    setBusy(true); setErr(""); setFlash("");
    try {
      const res = await apiPost("/api/recovery/restore-rows", {
        snap_schema: pickSchema, table_id: pickTable.id, row_ids: Array.from(sel),
      }, LONG);
      setFlash(`Restored ${res.restored} row(s) to live — ${res.inserted} re-added, ${res.updated} updated.${linkFlash(res)} Undo available below.`);
      setSel(new Set()); setConfirmRestore(false);
      await loadAll();
      refreshDiff(pickTable);
      loadRows(pickTable, onlyFilter);
    } catch (e) { setErr(e?.message || "Restore failed"); }
    finally { setBusy(false); }
  }
  async function onUndo(id) {
    // T2417: the first click says what this Undo removes; the second runs it.
    if (undoConfirm !== id) { setUndoConfirm(id); return; }
    setUndoConfirm(null);
    setErr("");
    try {
      await apiPost("/api/recovery/undo", { restore_id: id }, LONG);
      await loadAll();
      if (pickTable) { refreshDiff(pickTable); loadRows(pickTable, onlyFilter); }
    } catch (e) { setErr(e?.message || "Undo failed"); }
  }
  // T71-S2: full-table restore (bring-back option C) — replace live content
  async function onRestoreTable() {
    if (!confirmTable) { setConfirmTable(true); return; }
    setBusyTable(true); setErr(""); setFlash("");
    try {
      const res = await apiPost("/api/recovery/restore-table", {
        snap_schema: pickSchema, table_id: pickTable.id,
      }, LONG);
      setFlash(`Table replaced from backup — ${res.inserted} re-added, ${res.updated} updated, ${res.deleted} deleted.${linkFlash(res)} Undo available below.`);
      setConfirmTable(false); setSel(new Set());
      await loadAll();
      refreshDiff(pickTable);
      loadRows(pickTable, onlyFilter);
    } catch (e) { setErr(e?.message || "Table restore failed"); setConfirmTable(false); }
    finally { setBusyTable(false); }
  }

  // T71-S4: what-if edits — every write below touches ONLY the sandbox copy.
  // The way an edit reaches live is the existing diff/cherry-pick pipeline.
  function startEdit(r) {
    if (!rowsData) return;
    const vals = {};
    rowsData.fields.forEach(f => {
      const v = r.cells[String(f.id)];
      vals[f.id] = v === null || v === undefined ? "" : String(v);
    });
    setEditRow({ id: r.id, values: vals });
  }
  async function saveEdit() {
    if (!editRow || savingEdit) return;
    setSavingEdit(true); setErr("");
    try {
      await apiPost("/api/recovery/sandbox/edit", {
        snap_schema: pickSchema, table_id: pickTable.id,
        row_id: editRow.id, values: editRow.values,
      });
      setEditRow(null);
      refreshDiff(pickTable);
      await loadRows(pickTable, onlyFilter);
    } catch (e) { setErr(e?.message || "Sandbox edit failed"); }
    finally { setSavingEdit(false); }
  }
  async function onAddRow() {
    if (addingRow) return;
    setAddingRow(true); setErr(""); setFlash("");
    try {
      const res = await apiPost("/api/recovery/sandbox/add-row", {
        snap_schema: pickSchema, table_id: pickTable.id, values: {},
      });
      refreshDiff(pickTable);
      await loadRows(pickTable, onlyFilter);
      setFlash(`Row ${res.row_id} added to the sandbox copy — fill it in, then restore to bring it to live.`);
    } catch (e) { setErr(e?.message || "Add row failed"); }
    finally { setAddingRow(false); }
  }
  async function onDeleteFromSandbox() {
    if (!confirmSbxDel) { setConfirmSbxDel(true); return; }
    setErr(""); setFlash("");
    try {
      const res = await apiPost("/api/recovery/sandbox/delete-rows", {
        snap_schema: pickSchema, table_id: pickTable.id, row_ids: Array.from(sel),
      });
      setConfirmSbxDel(false); setSel(new Set());
      refreshDiff(pickTable);
      await loadRows(pickTable, onlyFilter);
      setFlash(`${res.deleted} row(s) removed from the sandbox copy. Live is untouched.`);
    } catch (e) { setErr(e?.message || "Sandbox delete failed"); setConfirmSbxDel(false); }
  }

  // T71-S5: rewind EVERY table to this recovery point. The type-to-confirm is
  // enforced server-side too; one tenant-wide auto-snapshot backs the undo.
  async function onRestoreTenant() {
    setBusyTenant(true); setErr(""); setFlash("");
    try {
      const res = await apiPost("/api/recovery/restore-tenant", {
        snap_schema: pickSchema, confirm: tenantConfirm,
      }, LONG);
      setTenantOpen(false); setTenantConfirm("");
      setFlash(`Workspace rewound to this point — ${res.touched} of ${res.tables} table(s) changed `
        + `(${res.inserted} re-added, ${res.updated} updated, ${res.deleted} deleted).${linkFlash(res)} Undo available below.`);
      await loadAll();
      await onPick(pickSchema);
    } catch (e) { setErr(e?.message || "Workspace restore failed"); }
    finally { setBusyTenant(false); }
  }

  const readySandboxes = jobs.filter(j => j.status === "ready");
  const buildingSandboxes = jobs.filter(j => j.status === "running");
  const errorSandboxes = jobs.filter(j => j.status === "error");

  return (
    <div>
      <p className="text-2xs uppercase tracking-wide font-semibold mb-2 opacity-50" style={{ color: P.text }}>
        Restore data from a backup
      </p>
      <p className="text-2xs mb-3" style={{ color: muted }}>
        Load a backup point into an isolated sandbox you can inspect and even edit
        (what-if — the copy only), then bring selected rows back to live. Live data
        is never overwritten — every bring-back is snapshotted first and can be undone.
      </p>

      {active && (
        <div className="flex items-center justify-between gap-2 mb-3 px-2.5 py-2 rounded-lg text-2xs"
             style={{ background: "#fffbeb", color: "#92400e", border: "1px solid #fde68a" }}>
          <span className="truncate">Browsing <b>{active.label || "sandbox"}</b> — read-only</span>
          <button onClick={exitSnapshot} className="flex items-center gap-1 font-semibold shrink-0" style={{ color: "#b45309" }}>
            <RotateCcw size={12} /> Live
          </button>
        </div>
      )}

      {err && <div className="text-2xs mb-2 px-2 py-1.5 rounded-lg" style={{ color: "#dc2626", background: "#fef2f2" }}>{err}</div>}
      {flash && <div className="text-2xs mb-2 px-2 py-1.5 rounded-lg flex items-center gap-1.5" style={{ color: "#166534", background: "#f0fdf4" }}><Check size={12} /> {flash}</div>}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-8 text-xs" style={{ color: muted }}>
          <Loader2 size={14} className="animate-spin" /> Loading
        </div>
      ) : (
        <>
          {/* T2642: a self-hosted installation says what its own backups take and when one cannot be opened */}
          {installation && (
            <div className="mb-4 px-2.5 py-2 rounded-lg text-2xs space-y-1" style={{ border: `1px solid ${P.border}`, color: muted }}>
              <div style={{ color: P.text }}>
                <span className="font-semibold">Backups of this installation:</span> every night
                {installation.backup_at ? ` at ${installation.backup_at} UTC` : ""}
                {installation.keep_nights ? `, the ${installation.keep_nights} newest stay` : ""}.
                {installation.level === "minute" && (installation.history_from
                  ? ` Every change is recorded: any minute from ${fmtDate(installation.history_from)} to ${installation.history_to ? fmtDate(installation.history_to) : "now"}${installation.keep_days ? ` (${installation.keep_days} days stay)` : ""}.`
                  : " Every change will be recorded from when the first base copy is made.")}
              </div>
              {installation.free_bytes != null && (
                <div>
                  {installation.points} on the server, {fmtBytes(installation.backups_bytes) || "0 B"} of disk.
                  {" "}Free: {fmtBytes(installation.free_bytes) || "0 B"}.
                  {" "}Opening one needs about {fmtBytes(installation.open_needs_bytes)} for a while.
                  {installation.level === "minute" && ` The record of changes takes ${fmtBytes(installation.history_bytes) || "0 B"}; opening a minute needs about ${fmtBytes(installation.open_minute_needs_bytes)}.`}
                </div>
              )}
              {(installation.warnings || []).map(w => (
                <div key={w} className="flex items-start gap-1.5 text-warn">
                  <AlertTriangle size={12} className="shrink-0 mt-0.5" /> <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {/* Recovery points */}
          <div className="mb-4">
            <div className="flex items-center justify-between mb-1.5">
              <span className="text-2xs font-semibold" style={{ color: P.text }}>Recovery points</span>
              <button onClick={loadAll} title="Refresh" className="flex items-center gap-1 text-2xs" style={{ color: muted }}>
                <RefreshCw size={12} /> Refresh
              </button>
            </div>
            {points.length === 0 ? (
              <div className="text-2xs py-2" style={{ color: muted }}>No local backups available.</div>
            ) : (
              <div className="space-y-1">
                {points.map(pt => (
                  <div key={pt.id} className="flex items-center gap-2 px-2.5 py-2 rounded-lg"
                       style={{ border: `1px solid ${P.border}` }}>
                    <div className="flex-1 min-w-0">
                      <div className="text-xs font-medium truncate" style={{ color: P.text }}>{pt.label}</div>
                      <div className="text-2xs" style={{ color: muted }}>{pt.before_tenant ? "nightly backup · taken before this workspace existed" : (pt.refused || "nightly backup")}</div>
                    </div>
                    <button onClick={() => onOpen(pt.id)} disabled={!!opening || buildingSandboxes.length > 0 || pt.before_tenant || !!pt.refused}
                      className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg text-white shrink-0 disabled:opacity-50"
                      style={{ background: P.active }}>
                      {opening === pt.id ? <Loader2 size={12} className="animate-spin" /> : <LifeBuoy size={12} />}
                      {opening === pt.id ? "Opening" : "Open"}
                    </button>
                  </div>
                ))}
              </div>
            )}
            {/* T71-S3: any second within the backup window (pgBackRest PITR).
                Building takes a few minutes — the whole cluster is replayed to
                that exact moment in an isolated throwaway first. */}
            <PitrPicker pitr={pitr} pitrTime={pitrTime} setPitrTime={setPitrTime}
              onOpen={onOpenPitr} opening={opening} building={buildingSandboxes.length > 0} P={P} muted={muted} />
          </div>

          {/* Building / error sandboxes */}
          {buildingSandboxes.map(j => (
            <div key={j.id} className="flex items-center gap-2 px-2.5 py-2 mb-1 rounded-lg text-2xs"
                 style={{ border: `1px solid ${P.border}`, color: muted }}>
              <Loader2 size={14} className="animate-spin shrink-0" />
              <div className="flex-1 min-w-0">
                <div className="truncate">
                  {PHASE_LABEL[j.phase] || j.phase || "Building sandbox"} — {j.point_label}
                </div>
                <div className="mt-0.5" style={{ opacity: 0.8 }}>
                  {fmtDuration(j.elapsed_sec)} elapsed
                  {j.estimate_sec ? ` · usually about ${fmtDuration(j.estimate_sec)}` : ""}
                  {j.estimate_sec && j.elapsed_sec > j.estimate_sec
                    ? " · still working, a large database takes longer"
                    : ""}
                </div>
              </div>
            </div>
          ))}
          {errorSandboxes.map(j => (
            <div key={j.id} className="flex items-start gap-2 px-2.5 py-2 mb-1 rounded-lg text-2xs"
                 style={{ border: "1px solid #fecaca", background: "#fef2f2", color: "#b91c1c" }}>
              <AlertTriangle size={14} className="mt-0.5 shrink-0" />
              <div className="flex-1">Failed to open {j.point_label}{j.error ? `: ${String(j.error).replace(/\.+$/, "")}` : ""}.</div>
              <button onClick={() => onDiscard(j.snap_schema)} className="font-semibold shrink-0">
                {confirmDiscard === j.snap_schema ? "Confirm" : "Dismiss"}
              </button>
            </div>
          ))}

          {/* Ready sandboxes */}
          {readySandboxes.length > 0 && (
            <div className="mb-4">
              <span className="text-2xs font-semibold block mb-1.5" style={{ color: P.text }}>Open sandboxes</span>
              <div className="space-y-1">
                {readySandboxes.map(j => {
                  const isPicking = pickSchema === j.snap_schema;
                  return (
                    <div key={j.id} className="rounded-lg" style={{ border: `1px solid ${isPicking ? P.active : P.border}` }}>
                      <div className="flex items-center gap-2 px-2.5 py-2">
                        <div className="flex-1 min-w-0">
                          <div className="text-xs font-medium truncate" style={{ color: P.text }}>{j.point_label}</div>
                          <div className="text-2xs" style={{ color: muted }}>ready · expires in 24h</div>
                        </div>
                        <button onClick={() => isPicking ? resetPick() : onPick(j.snap_schema)}
                          className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                          style={isPicking ? { background: P.active, color: WHITE_ON_STATUS } : { color: P.text, border: `1px solid ${P.border}` }}>
                          <ArrowRightToLine size={12} /> {isPicking ? "Close" : "Restore rows"}
                        </button>
                        <button onClick={() => onBrowse(j)} title="Browse read-only"
                          className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                          style={{ color: P.text, border: `1px solid ${P.border}` }}>
                          <Eye size={12} /> Browse
                        </button>
                        <button onClick={() => onDiscard(j.snap_schema)} title="Discard sandbox"
                          className="flex items-center px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                          style={confirmDiscard === j.snap_schema ? { background: "#ef4444", color: WHITE_ON_STATUS } : { color: muted, border: `1px solid ${P.border}` }}>
                          {confirmDiscard === j.snap_schema ? "Confirm" : <Trash2 size={12} />}
                        </button>
                      </div>

                      {/* cherry-pick panel */}
                      {isPicking && (
                        <div className="px-2.5 pb-2.5 pt-1 border-t" style={{ borderColor: P.border }}>
                          {!pickTable ? (
                            tables === null ? (
                              <div className="flex items-center gap-2 py-3 text-2xs" style={{ color: muted }}>
                                <Loader2 size={12} className="animate-spin" /> Loading tables
                              </div>
                            ) : tables.length === 0 ? (
                              <div className="py-3 text-2xs" style={{ color: muted }}>No tables in this sandbox.</div>
                            ) : (
                              <div>
                                <div className="text-2xs mb-1.5" style={{ color: muted }}>Pick a table to restore rows from:</div>
                                <div className="space-y-1">
                                  {tables.map(t => (
                                    <button key={t.id} onClick={() => onOpenTable(t)}
                                      className="w-full flex items-center justify-between gap-2 px-2 py-1.5 text-2xs rounded-lg text-left"
                                      style={{ border: `1px solid ${P.border}`, color: P.text }}>
                                      <span className="truncate font-medium">{t.name}</span>
                                      <span className="shrink-0" style={{ color: muted }}>{t.row_count} rows</span>
                                    </button>
                                  ))}
                                </div>
                                {/* T71-S5: full workspace rewind — bring-back option D.
                                    Deliberately heavy: expand -> type the workspace id ->
                                    confirm; the server re-checks the typed id. */}
                                <div className="mt-3 pt-2 border-t" style={{ borderColor: "#fecaca" }}>
                                  {!tenantOpen ? (
                                    <button onClick={() => { setTenantOpen(true); setTenantConfirm(""); }}
                                      className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg"
                                      style={{ color: "#b91c1c", border: "1px solid #fecaca", background: "#fef2f2" }}>
                                      <AlertTriangle size={12} /> Restore entire workspace to this point…
                                    </button>
                                  ) : (
                                    <div className="px-2.5 py-2 rounded-lg" style={{ background: "#fef2f2", border: "1px solid #fecaca" }}>
                                      <div className="text-2xs font-semibold mb-1" style={{ color: "#b91c1c" }}>
                                        Rewind EVERY table to this recovery point
                                      </div>
                                      <div className="text-2xs mb-2" style={{ color: "#92400e" }}>
                                        All changes made after this point will be lost (a safety snapshot is
                                        taken first, so one Undo brings everything back). Type the workspace id
                                        {user?.tenant_id ? <> — <b>{user.tenant_id}</b> —</> : " "} to confirm.
                                      </div>
                                      <div className="flex items-center gap-2">
                                        <input value={tenantConfirm} onChange={e => setTenantConfirm(e.target.value)}
                                          placeholder={user?.tenant_id || "workspace id"}
                                          className="px-2 py-1 text-2xs rounded-lg focus:outline-none"
                                          style={{ border: "1px solid #fecaca", background: "var(--surface)", color: P.text, width: 140 }} />
                                        <button onClick={onRestoreTenant}
                                          disabled={busyTenant || !tenantConfirm.trim() ||
                                            (user?.tenant_id && tenantConfirm.trim().toLowerCase() !== String(user.tenant_id).toLowerCase())}
                                          className="flex items-center gap-1 px-2.5 py-1 text-2xs font-semibold rounded-lg text-white disabled:opacity-50"
                                          style={{ background: "#dc2626" }}>
                                          {busyTenant ? <Loader2 size={12} className="animate-spin" /> : <AlertTriangle size={12} />}
                                          {busyTenant ? "Rewinding" : "Rewind workspace"}
                                        </button>
                                        <button onClick={() => { setTenantOpen(false); setTenantConfirm(""); }}
                                          className="px-2 py-1 text-2xs font-semibold rounded-lg"
                                          style={{ color: P.text, border: `1px solid ${P.border}` }}>
                                          Cancel
                                        </button>
                                      </div>
                                    </div>
                                  )}
                                </div>
                              </div>
                            )
                          ) : (
                            <div>
                              <div className="flex items-center gap-2 mb-2">
                                <button onClick={() => { setPickTable(null); setRowsData(null); setSel(new Set()); setConfirmRestore(false); setDiffData(null); setOnlyFilter(""); setConfirmTable(false); }}
                                  className="flex items-center gap-1 text-2xs font-semibold" style={{ color: P.text }}>
                                  <ChevronLeft size={14} /> Tables
                                </button>
                                <span className="text-2xs font-semibold truncate" style={{ color: P.text }}>{pickTable.name}</span>
                              </div>

                              {/* T71-S2: diff vs live — discovery + category filters */}
                              {diffData && (
                                <div className="flex items-center flex-wrap gap-1 mb-2">
                                  <button onClick={() => onFilter(pickTable, "lost")}
                                    title="Rows in the backup that are gone from live (deleted since)"
                                    className="px-2 py-0.5 text-2xs font-semibold rounded-full"
                                    style={onlyFilter === "lost"
                                      ? { background: "#dc2626", color: WHITE_ON_STATUS }
                                      : { background: "#fef2f2", color: "#b91c1c", border: "1px solid #fecaca" }}>
                                    {diffData.lost} lost
                                  </button>
                                  <button onClick={() => onFilter(pickTable, "changed")}
                                    title="Rows present in both, but the data differs"
                                    className="px-2 py-0.5 text-2xs font-semibold rounded-full"
                                    style={onlyFilter === "changed"
                                      ? { background: "#d97706", color: WHITE_ON_STATUS }
                                      : { background: "#fffbeb", color: "#92400e", border: "1px solid #fde68a" }}>
                                    {diffData.changed} changed
                                  </button>
                                  <span className="px-2 py-0.5 text-2xs rounded-full"
                                    title="Rows created in live after this backup — they exist only in live. A full-table restore deletes them."
                                    style={{ color: muted, border: `1px solid ${P.border}` }}>
                                    {diffData.added} added after backup
                                  </span>
                                  {onlyFilter && (
                                    <button onClick={() => onFilter(pickTable, onlyFilter)}
                                      className="px-2 py-0.5 text-2xs font-semibold rounded-full"
                                      style={{ color: P.text, border: `1px solid ${P.border}` }}>
                                      Show all
                                    </button>
                                  )}
                                </div>
                              )}

                              {rowsData === null ? (
                                <div className="flex items-center gap-2 py-3 text-2xs" style={{ color: muted }}>
                                  <Loader2 size={12} className="animate-spin" /> Loading rows
                                </div>
                              ) : rowsData.rows.length === 0 ? (
                                <div className="py-3 text-2xs" style={{ color: muted }}>
                                  {onlyFilter ? "No rows in this category." : "This table is empty in the backup."}
                                </div>
                              ) : (
                                <>
                                  <div className="overflow-auto rounded-lg" style={{ border: `1px solid ${P.border}`, maxHeight: 280 }}>
                                    <table className="w-full text-2xs" style={{ borderCollapse: "collapse" }}>
                                      <thead>
                                        <tr style={{ background: "var(--surface-2, #f9fafb)" }}>
                                          <th className="px-2 py-1.5 text-left sticky top-0" style={{ background: "var(--surface-2, #f9fafb)" }}>
                                            <input type="checkbox" checked={sel.size === rowsData.rows.length && sel.size > 0} onChange={toggleAll} />
                                          </th>
                                          <th className="px-2 py-1.5 text-left font-semibold sticky top-0" style={{ color: muted, background: "var(--surface-2, #f9fafb)" }}>id</th>
                                          {rowsData.fields.map(f => (
                                            <th key={f.id} className="px-2 py-1.5 text-left font-semibold sticky top-0 whitespace-nowrap"
                                                style={{ color: muted, background: "var(--surface-2, #f9fafb)" }}>{f.name}</th>
                                          ))}
                                          <th className="px-2 py-1.5 sticky top-0" style={{ background: "var(--surface-2, #f9fafb)" }}></th>
                                        </tr>
                                      </thead>
                                      <tbody>
                                        {rowsData.rows.map(r => {
                                          const on = sel.has(r.id);
                                          const editing = editRow && editRow.id === r.id;
                                          return (
                                            <tr key={r.id} onClick={() => { if (!editing) toggle(r.id); }}
                                                style={{ cursor: editing ? "default" : "pointer", background: on ? "rgb(var(--accent-tint-rgb) / 0.08)"
                                                  : r.status === "lost" ? "#fef2f2"
                                                  : r.status === "changed" ? "#fffbeb" : "transparent" }}>
                                              <td className="px-2 py-1 align-top" style={{ borderTop: `1px solid ${P.border}` }}>
                                                <input type="checkbox" checked={on} onChange={() => toggle(r.id)} onClick={e => e.stopPropagation()} />
                                              </td>
                                              <td className="px-2 py-1 align-top" style={{ borderTop: `1px solid ${P.border}`, color: muted }}>{r.id}</td>
                                              {rowsData.fields.map(f => (
                                                <td key={f.id} className="px-2 py-1 align-top whitespace-nowrap" style={{ borderTop: `1px solid ${P.border}`, color: P.text }}>
                                                  {editing ? (
                                                    <input value={editRow.values[f.id] ?? ""}
                                                      onChange={e => setEditRow(er => ({ ...er, values: { ...er.values, [f.id]: e.target.value } }))}
                                                      onClick={e => e.stopPropagation()}
                                                      onKeyDown={e => { if (e.key === "Enter") saveEdit(); if (e.key === "Escape") setEditRow(null); }}
                                                      className="px-1 py-0.5 text-2xs rounded-lg w-full"
                                                      style={{ border: `1px solid ${P.border}`, background: "var(--surface)", color: P.text, minWidth: 80 }} />
                                                  ) : cell(r.cells[String(f.id)])}
                                                </td>
                                              ))}
                                              <td className="px-2 py-1 align-top" style={{ borderTop: `1px solid ${P.border}` }}>
                                                {editing ? (
                                                  <span className="flex items-center gap-1">
                                                    <button onClick={e => { e.stopPropagation(); saveEdit(); }} disabled={savingEdit} title="Save to sandbox">
                                                      {savingEdit ? <Loader2 size={12} className="animate-spin" /> : <Check size={12} color="#16a34a" />}
                                                    </button>
                                                    <button onClick={e => { e.stopPropagation(); setEditRow(null); }} title="Cancel">
                                                      <X size={12} color="#b91c1c" />
                                                    </button>
                                                  </span>
                                                ) : (
                                                  <button onClick={e => { e.stopPropagation(); startEdit(r); }} title="Edit in sandbox (what-if — live untouched)">
                                                    <Pencil size={12} color="var(--fg-muted)" />
                                                  </button>
                                                )}
                                              </td>
                                            </tr>
                                          );
                                        })}
                                      </tbody>
                                    </table>
                                  </div>
                                  <div className="flex items-center justify-between gap-2 mt-2">
                                    <div className="flex items-center gap-2 flex-wrap">
                                      <span className="text-2xs" style={{ color: muted }}>
                                        {sel.size} selected{rowsData.total > rowsData.rows.length ? ` · showing first ${rowsData.rows.length} of ${rowsData.total}` : ""}
                                      </span>
                                      <button onClick={onAddRow} disabled={addingRow || busy}
                                        title="Add an empty what-if row to the SANDBOX copy (live untouched)"
                                        className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg disabled:opacity-50"
                                        style={{ color: P.text, border: `1px solid ${P.border}` }}>
                                        {addingRow ? <Loader2 size={12} className="animate-spin" /> : <Plus size={12} />}
                                        Add row
                                      </button>
                                      {sel.size > 0 && (
                                        <button onClick={onDeleteFromSandbox}
                                          title="Delete the selected rows from the SANDBOX copy only — live is untouched"
                                          className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg"
                                          style={confirmSbxDel
                                            ? { background: "#dc2626", color: WHITE_ON_STATUS }
                                            : { color: "#b91c1c", border: "1px solid #fecaca", background: "#fef2f2" }}>
                                          <Trash2 size={12} />
                                          {confirmSbxDel ? `Confirm — remove ${sel.size} from sandbox` : "Remove from sandbox"}
                                        </button>
                                      )}
                                    </div>
                                    <button onClick={onRestore} disabled={sel.size === 0 || busy}
                                      className="flex items-center gap-1 px-2.5 py-1.5 text-2xs font-semibold rounded-lg text-white shrink-0 disabled:opacity-50"
                                      style={{ background: confirmRestore ? "#dc2626" : P.active }}>
                                      {busy ? <Loader2 size={12} className="animate-spin" /> : <ArrowRightToLine size={12} />}
                                      {busy ? "Restoring" : confirmRestore ? `Confirm — restore ${sel.size} to live` : `Restore ${sel.size} to live`}
                                    </button>
                                  </div>

                                  {/* T71-S2: full-table restore (option C) — replace live content */}
                                  <div className="flex items-center justify-between gap-2 mt-2 pt-2 border-t" style={{ borderColor: P.border }}>
                                    <span className="text-2xs" style={{ color: muted }}>
                                      Replace the whole live table with this backup version.
                                      {diffData && diffData.added > 0 ? ` Deletes ${diffData.added} row(s) added after the backup.` : ""}
                                    </span>
                                    <button onClick={onRestoreTable} disabled={busyTable}
                                      className="flex items-center gap-1 px-2.5 py-1.5 text-2xs font-semibold rounded-lg shrink-0 disabled:opacity-50"
                                      style={confirmTable
                                        ? { background: "#dc2626", color: WHITE_ON_STATUS }
                                        : { color: "#b91c1c", border: "1px solid #fecaca", background: "#fef2f2" }}>
                                      {busyTable ? <Loader2 size={12} className="animate-spin" /> : <AlertTriangle size={12} />}
                                      {busyTable ? "Replacing" : confirmTable
                                        ? `Confirm — replace live table${diffData && diffData.added > 0 ? ` (deletes ${diffData.added})` : ""}`
                                        : "Restore entire table"}
                                    </button>
                                  </div>
                                </>
                              )}
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Recent restores (T2417: own component, with the two-click Undo) */}
          {restores.length > 0 && (
            <RecentRestores restores={restores} P={P} muted={muted}
              undoConfirm={undoConfirm} onUndo={onUndo} />
          )}
        </>
      )}
    </div>
  );
}

// T2634: the name of the table; the number only when the table no longer exists.
function tableLabel(r) { return r.table_name ? `"${r.table_name}"` : r.table_id; }

// T2417: "Recent restores" of the Recovery screen. The first Undo click says
// what this Undo removes (a whole-table or workspace Undo also drops rows
// created after the restore); the second one runs it.
function RecentRestores({ restores, P, muted, undoConfirm, onUndo }) {
  const { t: tr } = useTranslation("restore");
  return (
    <div>
      <span className="text-2xs font-semibold flex items-center gap-1 mb-1.5" style={{ color: P.text }}>
        <History size={12} /> Recent restores
      </span>
      <div className="space-y-1">
        {restores.map(r => (
          <div key={r.id} className="flex items-center gap-2 px-2.5 py-1.5 rounded-lg text-2xs"
               style={{ border: `1px solid ${P.border}`, opacity: r.undone ? 0.55 : 1 }}>
            <div className="flex-1 min-w-0" style={{ color: P.text }}>
              {/* T1069: a structure restore is workspace-wide, so it
                  carries no single table_id — labelling it by one would
                  print "table 0". */}
              {r.mode === "schema+rows"
                ? `Restored structure and rows to a snapshot point (${r.schema_fields} field(s), ${r.row_count} row(s) changed)`
                : r.mode === "schema"
                ? `Restored the structure to a snapshot point (${r.schema_fields} field(s))`
                : r.mode === "tenant"
                ? `Rewound entire workspace (${r.row_count} row(s) changed)`
                : r.mode === "table"
                ? `Replaced table ${tableLabel(r)} from backup (${r.inserted} re-added, ${r.updated} updated, ${r.deleted} deleted)`
                : `Restored ${r.row_count} row(s) to table ${tableLabel(r)}`}
              <span style={{ color: muted }}> · {fmtDate(r.created_at)}</span>
              {r.undone && <span className="ml-1" style={{ color: muted }}>· undone</span>}
              {undoConfirm === r.id && (
                <div className="mt-0.5 text-warn">
                  {r.mode === "tenant" || r.mode === "schema+rows" ? tr("undo.warnData")
                    : r.mode === "schema" ? tr("undo.warnStructure") : tr("undo.warnTable")}
                  <UndoPreviewNote restoreId={r.id} className="mt-1 text-fg" />
                </div>
              )}
            </div>
            {!r.undone && (
              <button onClick={() => onUndo(r.id)}
                className="flex items-center gap-1 px-2 py-1 font-semibold rounded-lg shrink-0"
                style={{ color: P.text, border: `1px solid ${P.border}` }}>
                <RotateCcw size={12} /> {undoConfirm === r.id ? tr("undo.confirm") : "Undo"}
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
