// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SnapshotsTab.jsx
// Owner-only Snapshots tab rendered inside SettingsModal. Manages read-only
// data snapshots: list / create / browse / delete. Browsing calls enterSnapshot
// (sets the X-EDABLO-Snapshot header + reloads) so all data reads hit the frozen
// copy; SnapshotBanner shows the read-only state app-wide. The parent modal
// owns Escape/click-outside, so this is plain tab content.
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router-dom";
import { Plus, Eye, Trash2, Loader2, RotateCcw, GitCompare, Download } from "lucide-react";
import { apiGet, apiPost, apiPut, apiDelete, getActiveSnapshot, enterSnapshot, exitSnapshot } from "../api/client";
import { DENSITY } from './fieldDensity';
import ConfirmDialog from './ConfirmDialog';
import SchemaDiffModal from './SchemaDiffModal';
import SnapshotRestoresList from './SnapshotRestoresList';
import { realRolesOf } from '../utils/roles';

// T1046 S2: /create now returns as soon as the registry row exists and the copy
// runs server-side, so the request is short again and the progress lives in the
// row's status. The client no longer races a deadline it cannot see — it just
// watches for 'creating' to resolve. S1's raised ceiling stays as a seatbelt for
// the round trip itself.
const CREATE_TIMEOUT_MS = 180_000;
const POLL_EVERY_MS = 4_000;

function fmtSize(b) {
  if (!b) return "";
  const mb = b / 1048576;
  return mb >= 1024 ? (mb / 1024).toFixed(1) + " GB" : mb.toFixed(1) + " MB";
}
function fmtDate(s) { if (!s) return ""; try { return new Date(s).toLocaleString(); } catch { return s; } }

export default function SnapshotsTab({ user, P }) {
  const [list, setList] = useState([]);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [label, setLabel] = useState("");
  const [err, setErr] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmId, setConfirmId] = useState(null);
  const { t: tr, i18n } = useTranslation('restore');
  const { t: tc } = useTranslation('copies');
  const navigate = useNavigate();
  // T2466: {id, at} when the server says an open Undo needs this snapshot.
  const [undoLoss, setUndoLoss] = useState(null);
  // T1069: which snapshot's structure diff is open. Browsing shows the frozen
  // DATA; this answers the other half — what happened to the SHAPE since.
  const [diffSnap, setDiffSnap] = useState(null);
  // T2417: bumped after a restore so Recent restores (and its Undo) re-reads.
  const [restoredKey, setRestoredKey] = useState(0);
  const owner = realRolesOf(user).includes('owner');   // T2416: /me roles carry 'owner' for a designer now; rewind stays the REAL owner's
  // T1046: the timeout path polls after the component may already be gone
  // (the tab lives in a modal) — never setState on an unmounted tab.
  const aliveRef = useRef(true);
  // T31.2: auto-snapshot schedule (interval + retention), owner-editable.
  const [cfg, setCfg] = useState({ interval: "off", retention: 10 });
  const [cfgSaving, setCfgSaving] = useState(false);
  const [cfgSaved, setCfgSaved] = useState(false);
  const active = getActiveSnapshot();
  const muted = "var(--fg-muted)";

  async function refresh() {
    setLoading(true); setErr(""); setNotice("");
    try { const r = await apiGet("/api/snapshots/"); setList(r?.list || []); }
    catch (e) { setErr(e?.message || "Failed to load snapshots"); }
    finally { setLoading(false); }
  }
  useEffect(() => { refresh(); }, []);
  useEffect(() => () => { aliveRef.current = false; }, []);
  useEffect(() => {
    apiGet("/api/snapshots/auto-config")
      .then(r => { if (r?.interval) setCfg({ interval: r.interval, retention: r.retention ?? 10 }); })
      .catch(() => { /* defaults stand; the save surface reports real errors */ });
  }, []);

  async function onSaveCfg() {
    setCfgSaving(true); setErr(""); setCfgSaved(false);
    try {
      const r = await apiPut("/api/snapshots/auto-config", cfg);
      if (r?.interval) setCfg({ interval: r.interval, retention: r.retention ?? cfg.retention });
      setCfgSaved(true);
      setTimeout(() => setCfgSaved(false), 2500);
    } catch (e) { setErr(e?.message || "Failed to save auto-snapshot settings"); }
    finally { setCfgSaving(false); }
  }

  // While anything is still copying, keep the list moving on its own. The
  // interval is torn down as soon as nothing is 'creating', so an idle tab
  // costs no requests.
  useEffect(() => {
    if (!list.some(s => s.status === 'creating')) return;
    const t = setInterval(() => {
      apiGet("/api/snapshots/", { noOfflineReport: true })
        .then(r => { if (aliveRef.current) setList(r?.list || []); })
        .catch(() => {});
    }, POLL_EVERY_MS);
    return () => clearInterval(t);
  }, [list]);

  async function onCreate() {
    if (creating) return;   // a second click would start a second full copy
    setCreating(true); setErr(""); setNotice("");
    try {
      await apiPost("/api/snapshots/create", { label: label.trim() },
                    { timeoutMs: CREATE_TIMEOUT_MS, noOfflineReport: true });
      setLabel("");
      await refresh();      // the row is already there, marked 'creating'
    } catch (e) {
      setErr(e?.message || "Failed to create snapshot");
    }
    finally { if (aliveRef.current) setCreating(false); }
  }
  async function onDelete(id) {
    if (confirmId !== id) { setConfirmId(id); return; }
    await remove(id, false);
  }
  async function remove(id, undoLossOk) {
    setErr(""); setUndoLoss(null);
    try {
      await apiDelete(`/api/snapshots/${id}${undoLossOk ? "?confirm_undo_loss=true" : ""}`);
      setConfirmId(null); await refresh();
    } catch (e) {
      if (e?.code === "snapshot_undo_needed") setUndoLoss({ id, at: e.params?.at });
      else setErr(e?.message || "Failed to delete snapshot");
    }
  }

  return (
    <div>
      <p className="text-2xs uppercase tracking-wide font-semibold mb-2 opacity-50" style={{ color: P.text }}>
        Read-only data snapshots
      </p>
      <p className="text-2xs mb-3" style={{ color: muted }}>
        Freeze the current data into a snapshot you can browse later, read-only. Live data is never affected.
      </p>

      {active && (
        <div className="flex items-center justify-between gap-2 mb-3 px-2.5 py-2 rounded-lg text-2xs"
             style={{ background: "#fffbeb", color: "#92400e", border: "1px solid #fde68a" }}>
          <span className="truncate">Browsing <b>{active.label || "snapshot"}</b></span>
          <button onClick={exitSnapshot} className="flex items-center gap-1 font-semibold shrink-0" style={{ color: "#b45309" }}>
            <RotateCcw size={12} /> Live
          </button>
        </div>
      )}

      <div className="flex items-center gap-2 mb-3">
        <input value={label} onChange={e => setLabel(e.target.value)}
          placeholder="Optional label"
          onKeyDown={e => { if (e.key === "Enter" && !creating) onCreate(); }}
          className="flex-1 px-2.5 py-1.5 text-xs rounded-lg focus:outline-none"
          style={{ border: `1px solid ${P.border}`, background: "var(--surface)", color: P.text }} />
        <button onClick={onCreate} disabled={creating}
          className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg text-white shrink-0 disabled:opacity-60"
          style={{ background: P.active }}>
          {creating ? <Loader2 size={14} className="animate-spin" /> : <Plus size={14} />}
          {creating ? "Creating" : "New"}
        </button>
      </div>

      {/* T31.2: automatic snapshots — cadence + retention (owner-only tab, so
          no extra gate). Retention prunes ONLY auto snapshots; manual ones and
          the create-row above are untouched. */}
      <div className="mb-3 px-2.5 py-2 rounded-lg" style={{ border: `1px solid ${P.border}` }}>
        <div className="text-2xs uppercase tracking-wide font-semibold mb-1.5 opacity-50" style={{ color: P.text }}>
          Automatic snapshots
        </div>
        <div className="flex items-center gap-2">
          <select value={cfg.interval}
            onChange={e => setCfg(c => ({ ...c, interval: e.target.value }))}
            className={`${DENSITY.inline.box} ${DENSITY.inline.text} ${DENSITY.inline.px} rounded-lg focus:outline-none`}
            style={{ border: `1px solid ${P.border}`, background: "var(--surface)", color: P.text }}>
            <option value="off">Off</option>
            <option value="hourly">Hourly</option>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
          </select>
          <span className="text-2xs" style={{ color: muted }}>keep last</span>
          <input type="number" min={1} max={50} value={cfg.retention}
            onChange={e => setCfg(c => ({ ...c, retention: e.target.value }))}
            className="w-14 px-2 py-1.5 text-xs rounded-lg focus:outline-none"
            style={{ border: `1px solid ${P.border}`, background: "var(--surface)", color: P.text }} />
          <button onClick={onSaveCfg} disabled={cfgSaving}
            className="flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold rounded-lg text-white shrink-0 disabled:opacity-60"
            style={{ background: P.active }}>
            {cfgSaving ? <Loader2 size={14} className="animate-spin" /> : "Save"}
          </button>
          {cfgSaved && <span className="text-2xs font-semibold" style={{ color: "#16a34a" }}>Saved</span>}
        </div>
        <p className="text-2xs mt-1.5" style={{ color: muted }}>
          Automatic snapshots beyond the limit are deleted oldest-first. Manual snapshots are never touched.
        </p>
      </div>

      {err && <div className="text-2xs mb-2 px-2 py-1.5 rounded-lg" style={{ color: "#dc2626", background: "#fef2f2" }}>{err}</div>}
      {notice && <div className="text-2xs mb-2 px-2 py-1.5 rounded-lg" style={{ color: "#92400e", background: "#fffbeb", border: "1px solid #fde68a" }}>{notice}</div>}

      {loading ? (
        <div className="flex items-center justify-center gap-2 py-8 text-xs" style={{ color: muted }}>
          <Loader2 size={14} className="animate-spin" /> Loading
        </div>
      ) : list.length === 0 ? (
        <div className="py-8 text-center text-xs" style={{ color: muted }}>No snapshots yet.</div>
      ) : (
        <div className="space-y-1">
          {list.map(s => {
            const isActive = active && active.id === s.id;
            const isCreating = s.status === 'creating';
            const isFailed = s.status === 'failed';
            return (
              <div key={s.id} className="flex items-center gap-2 px-2.5 py-2 rounded-lg"
                   style={{ border: `1px solid ${P.border}`, background: isActive ? "#fffbeb" : "transparent" }}>
                <div className="flex-1 min-w-0">
                  <div className="text-xs font-medium truncate" style={{ color: P.text }}>
                    {s.label || <span style={{ color: muted, fontStyle: "italic" }}>Untitled</span>}
                    {s.auto && (
                      <span className="ml-1.5 text-2xs uppercase font-semibold px-1 py-px rounded-lg"
                            style={{ color: muted, border: `1px solid ${P.border}` }}>auto</span>
                    )}
                    {isActive && <span className="ml-1.5 text-2xs uppercase font-semibold" style={{ color: "#b45309" }}>browsing</span>}
                    {isCreating && <span className="ml-1.5 text-2xs uppercase font-semibold" style={{ color: muted }}>creating</span>}
                    {isFailed && <span className="ml-1.5 text-2xs uppercase font-semibold" style={{ color: "#dc2626" }}>failed</span>}
                  </div>
                  <div className="text-2xs" style={{ color: muted }}>
                    {/* T1046: table_count and size are 0 until the copy lands, and
                        showing "0 tbl · 0 B" next to a spinner reads as an empty
                        snapshot rather than one in progress. */}
                    {isCreating
                      ? <>{fmtDate(s.created_at)} · copying, this can take a minute</>
                      : <>{fmtDate(s.created_at)} · {s.table_count} tbl · {fmtSize(s.size_bytes)}</>}
                  </div>
                </div>
                {isCreating ? (
                  <span className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold shrink-0" style={{ color: muted }}>
                    <Loader2 size={12} className="animate-spin" />
                  </span>
                ) : isActive ? (
                  <button onClick={exitSnapshot} title="Back to live"
                    className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                    style={{ color: "#b45309", border: "1px solid #fde68a" }}>
                    <RotateCcw size={12} /> Exit
                  </button>
                ) : !isFailed && (
                  <button onClick={() => enterSnapshot(s)} title="Browse this snapshot"
                    className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                    style={{ color: P.text, border: `1px solid ${P.border}` }}>
                    <Eye size={12} /> Browse
                  </button>
                )}
                {/* T1069: offered for a browsable snapshot only — a copy still
                    running has no frozen structure to compare against yet. */}
                {!isCreating && !isFailed && (
                  <button onClick={() => setDiffSnap(s)} title="Structure changes since this snapshot"
                    className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                    style={{ color: P.text, border: `1px solid ${P.border}` }}>
                    <GitCompare size={12} /> Structure
                  </button>
                )}
                {/* T2436: the whole company as one encrypted file; owner only, like /api/copies. */}
                {owner && !isCreating && !isFailed && (
                  <button onClick={() => navigate('/workspace/my-copy', { state: { snapshot: { id: s.id, created_at: s.created_at } } })}
                    className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                    style={{ color: P.text, border: `1px solid ${P.border}` }}>
                    <Download size={12} /> {tc('fromSnapshot')}
                  </button>
                )}
                {/* A running copy owns its schema — deleting it mid-flight is a
                    409 from the server, so the button is not offered at all. */}
                <button onClick={() => onDelete(s.id)} disabled={isCreating} title={isCreating ? "Still copying" : "Delete snapshot"}
                  className="flex items-center px-2 py-1 text-2xs font-semibold rounded-lg shrink-0"
                  style={confirmId === s.id ? { background: "#ef4444", color: "#fff" /* edablo-lint-allow-literal (white on danger) */ } : { color: muted, border: `1px solid ${P.border}` }}>
                  {confirmId === s.id ? "Confirm" : <Trash2 size={12} />}
                </button>
              </div>
            );
          })}
        </div>
      )}

      {owner && <SnapshotRestoresList reloadKey={restoredKey} />}

      {undoLoss && (
        <ConfirmDialog
          message={tr('undo.anchorDelete', { at: undoLoss.at ? new Date(undoLoss.at).toLocaleString(i18n.language) : '' })}
          confirmLabel={tr('undo.anchorDeleteConfirm')}
          onConfirm={() => remove(undoLoss.id, true)}
          onCancel={() => { setUndoLoss(null); setConfirmId(null); }} />
      )}

      {diffSnap && (
        <SchemaDiffModal snapshot={diffSnap}
          onRestored={() => setRestoredKey(k => k + 1)}
          onClose={() => { setDiffSnap(null); refresh(); }} />
      )}
    </div>
  );
}
