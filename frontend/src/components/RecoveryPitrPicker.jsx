// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/components/RecoveryPitrPicker.jsx  (T71-S3, T1973)
// The point-in-time row of the Recovery tab: the window as a sentence (from
// when, which part sits on this server and which in the offsite copy), the
// second to open, and - once a second is chosen - what opening it will do:
// which copy, from which backup, about how long. Opening only ever builds a
// SEPARATE copy; bringing anything back into live data is a later step with its
// own confirmation (T2417). Split out of RecoveryTab, which sits at its size cap.
import { useEffect, useState } from "react";
import { LifeBuoy, Loader2, AlertTriangle } from "lucide-react";
import { apiGet } from "../api/client";
import { fmtDate, fmtDuration, fmtBytes } from "./recoveryFormat";

const toLocalInput = iso => {
  if (!iso) return undefined;
  const d = new Date(iso); const p = n => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};

export default function PitrPicker({ pitr, pitrTime, setPitrTime, onOpen, opening, building, P, muted }) {
  // T1973: what opening THAT moment will do - which copy it comes from, from
  // which backup, how long. Asked for after the picker settles, never on a click.
  const [pitrPlan, setPitrPlan] = useState(null);
  useEffect(() => {
    setPitrPlan(null);
    if (!pitrTime || !pitr?.available) return undefined;
    let alive = true;
    const t = setTimeout(async () => {
      try {
        const res = await apiGet(`/api/recovery/pitr-plan?target_time=${encodeURIComponent(pitrTime)}`);
        if (alive) setPitrPlan(res || null);
      } catch { if (alive) setPitrPlan(null); }   // the plan is a hint; Open still validates on the server
    }, 500);
    return () => { alive = false; clearTimeout(t); };
  }, [pitrTime, pitr?.available]);
  // T2637: the backups are there, only the end of the window cannot be read yet.
  // T2642: the "few minutes" are a promise, so it is made only right after a restart of
  // the database; every other cause is said as the server gave it.
  if (!pitr?.available) return !pitr?.pending ? null : (
    <div className="mt-1 px-2.5 py-2 rounded-lg text-2xs" data-testid="pitr-pending"
      style={{ border: `1px solid ${P.border}`, color: muted }}>
      <div className="text-xs font-medium mb-1" style={{ color: P.text }}>Point in time</div>
      {pitr.restarted
        ? "The database restarted a moment ago. Available again in a few minutes; your backups are complete. Press Refresh to look again."
        : (pitr.reason || "Not available right now. Your backups are not affected; press Refresh to look again.")}
    </div>
  );
  // The moment from which history is on this server (repo1); older = offsite.
  const pitrLocalFrom = (pitr.repos || []).find(r => !r.offsite)?.earliest || null;
  return (
    <div className="mt-1 px-2.5 py-2 rounded-lg" style={{ border: `1px solid ${P.border}` }}>
      <div className="text-xs font-medium mb-1" style={{ color: P.text }}>Point in time</div>
      <div className="flex items-center gap-2">
        <input type="datetime-local" step="1" value={pitrTime}
          min={toLocalInput(pitr.earliest)} max={toLocalInput(pitr.latest)}
          onChange={e => setPitrTime(e.target.value)}
          className="px-2 py-1.5 text-xs rounded-lg focus:outline-none"
          style={{ border: `1px solid ${P.border}`, background: "var(--surface)", color: P.text }} />
        <button onClick={onOpen}
          disabled={!pitrTime || !!opening || building || pitr.enough_disk === false}
          className="flex items-center gap-1 px-2 py-1 text-2xs font-semibold rounded-lg text-white shrink-0 disabled:opacity-50"
          style={{ background: P.active }}>
          {opening === "__pitr__" ? <Loader2 size={12} className="animate-spin" /> : <LifeBuoy size={12} />}
          {opening === "__pitr__" ? "Opening" : "Open"}
        </button>
      </div>
      <div className="text-2xs mt-1" style={{ color: muted }} data-testid="pitr-window">
        History available: any second from {fmtDate(pitr.earliest)} to {pitr.stalled ? fmtDate(pitr.latest) : "now"}.
      </div>
      {pitr.stalled && pitr.reason && (
        <div className="text-2xs mt-1 flex items-start gap-1 text-warn" data-testid="pitr-stalled">
          <AlertTriangle size={12} className="mt-0.5 shrink-0" /> <span>{pitr.reason}</span>
        </div>
      )}
      {/* T1973: the window is kept in two places; say which part opens fast. */}
      {pitrLocalFrom && new Date(pitrLocalFrom) > new Date(pitr.earliest) && (
        <div className="text-2xs mt-0.5" style={{ color: muted }}>
          From {fmtDate(pitrLocalFrom)} on it is kept on this server and opens fastest;
          older moments come from the offsite backup copy and take longer.
        </div>
      )}
      {pitrPlan?.covered && (
        <div className="text-2xs mt-1" style={{ color: P.text }} data-testid="pitr-plan">
          {pitrPlan.offsite ? "From the offsite backup copy" : "From the copy on this server"}
          {pitrPlan.backup_at ? `: the backup of ${fmtDate(pitrPlan.backup_at)}, then every change up to the chosen second` : ""}
          {pitrPlan.estimate_sec ? ` — usually about ${fmtDuration(pitrPlan.estimate_sec)}.` : "."}
        </div>
      )}
      {pitrPlan && pitrPlan.available && pitrPlan.covered === false && (
        <div className="text-2xs mt-1" style={{ color: "#b91c1c" }}>
          No backup reaches back to that moment.
        </div>
      )}
      <div className="text-2xs mt-1" style={{ color: muted }}>
        {pitr.restore_bytes ? `Opens a separate ${fmtBytes(pitr.restore_bytes)} copy of the database` : "Opens a separate copy of the database"}
        {!pitrPlan?.estimate_sec && pitr.estimate_sec ? `, usually about ${fmtDuration(pitr.estimate_sec)}` : ""}
        {" "}to look at — your live data is not changed. Bringing anything back is a
        separate step with its own confirmation. It can take considerably longer on a
        large database; you can close this tab, the job keeps running and will be here
        when you come back.
      </div>
      {pitr.enough_disk === false && (
        <div className="text-2xs mt-1 flex items-start gap-1" style={{ color: "#b91c1c" }}>
          <AlertTriangle size={12} className="mt-0.5 shrink-0" />
          <span>
            Not enough free disk space for the second copy
            {pitr.need_bytes ? ` (needs about ${fmtBytes(pitr.need_bytes)}, ${fmtBytes(pitr.free_bytes)} free)` : ""}.
          </span>
        </div>
      )}
    </div>
  );
}
