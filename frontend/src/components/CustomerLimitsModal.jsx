// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CustomerLimitsModal.jsx — T2273: one customer's plan and EVERY limit
// override, edited from Customers (before this, only AI credits were editable here
// and the rest lived in Raw Data: registry 935 / Plans 1282).
//
// The rule is the server's (plan_limits.resolve): override > plan > legacy. The
// table shows each half next to the result: usage now | from the plan | override
// (editable, empty = use the plan) | effective. "Effective" is computed here for the
// preview only; after Save the roster reloads and shows the server's answer.
//
// Saves are two calls, plan first: POST /api/customers/plan (only when it changed)
// and POST /api/customers/limits with only the overrides that changed. Both are
// EDABLO-owner only on the server; a bad value comes back as 422 with the reason.
import { useEffect, useMemo, useState } from 'react';
import { Gauge, Loader2, Save, X } from 'lucide-react';
import portal from '../utils/portal';
import { apiGet, apiPost } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';

const num = (v) => (v === null || v === undefined || v === '' ? null : Number(v));
const gb = (mb) => (mb === null || mb === undefined ? null : Math.round(Number(mb) / 10) / 100);

// key, label, decimals, minimum, usage -> value in the limit's unit.
// Usage mirrors usage_alerts.METRICS so the numbers match the roster badges.
const ROWS = [
  ['max_users', 'Max users', 0, 1, u => num(u.users_total)],
  ['included_users', 'Included users', 0, 0, u => num(u.users_total)],
  ['max_records', 'Max records', 0, 1, u => num(u.records_total)],
  ['max_storage_gb', 'Storage GB', 1, 0.1, u => (u.storage_files_mb == null && u.storage_db_mb == null
    ? null : gb((Number(u.storage_files_mb) || 0) + (Number(u.storage_db_mb) || 0)))],
  ['traffic_gb', 'Traffic GB / month', 1, 0.1, u => gb(u.traffic_mb_mtd)],
  ['ai_credits', 'AI credits / month', 0, 1, u => num(u.ai_credits_mtd)],
  ['max_databases', 'Databases', 0, 1, u => num(u.databases)],
];

const fmt = (v) => (v === null || v === undefined || Number.isNaN(v) ? '—' : Number(v).toLocaleString('en-US'));
const draftOf = (v) => (v === null || v === undefined ? '' : String(v));

function checkValue(raw, decimals, min) {
  const t = String(raw).trim();
  if (t === '') return { value: null };
  const n = Number(t);
  if (!Number.isFinite(n)) return { error: 'Not a number' };
  if (decimals === 0 && !Number.isInteger(n)) return { error: 'Whole number' };
  if (n < min) return { error: `At least ${min}` };
  return { value: decimals === 0 ? n : Math.round(n * 10) / 10 };
}

export default function CustomerLimitsModal({ customer, onClose, onSaved }) {
  const [plans, setPlans] = useState(null);       // null = loading
  const [planId, setPlanId] = useState(customer.plan_id ?? null);
  const overrides = customer.overrides || {};
  const [drafts, setDrafts] = useState(() =>
    Object.fromEntries(ROWS.map(([k]) => [k, draftOf(overrides[k])])));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');
  useEscapeKey(() => !busy && onClose(), true);

  useEffect(() => {
    apiGet('/api/customers/plans')
      .then(d => setPlans(Array.isArray(d?.plans) ? d.plans : []))
      .catch(() => { setPlans([]); setErr('Could not load plans.'); });
  }, []);

  // The plan's values: the selected plan from the list, or -- while the list loads,
  // or for a plan that is linked but no longer active -- what the roster carried.
  const planLimits = useMemo(() => {
    const p = (plans || []).find(x => x.id === planId);
    if (p) return p.limits || {};
    if (planId === (customer.plan_id ?? null)) return customer.plan_limits || {};
    return {};
  }, [plans, planId, customer]);

  const checked = Object.fromEntries(ROWS.map(([k, , dec, min]) => [k, checkValue(drafts[k], dec, min)]));
  const invalid = Object.values(checked).some(c => c.error);
  const changed = Object.fromEntries(ROWS
    .filter(([k]) => !checked[k].error && checked[k].value !== num(overrides[k]))
    .map(([k]) => [k, checked[k].value]));
  const planChanged = planId !== (customer.plan_id ?? null);
  const dirty = planChanged || Object.keys(changed).length > 0;
  const usage = customer.usage || {};
  const currentPlanInactive = customer.plan_id != null && plans && !plans.some(p => p.id === customer.plan_id);

  const save = async () => {
    if (!dirty || invalid || busy) return;
    setBusy(true); setErr('');
    try {
      if (planChanged) {
        await apiPost('/api/customers/plan', { tenant_id: customer.tenant_id, plan_id: planId });
      }
      if (Object.keys(changed).length) {
        await apiPost('/api/customers/limits', { tenant_id: customer.tenant_id, limits: changed });
      }
      onSaved?.();
      onClose();
    } catch (e) {
      setErr(e?.message || 'Could not save.');
      setBusy(false);
    }
  };

  return portal(
    <div className="fixed inset-0 z-modal flex items-center justify-center p-4 bg-backdrop"
         onMouseDown={() => !busy && onClose()}>
      <div className="w-[720px] max-w-overlay rounded-2xl shadow-modal"
           style={{ background: 'var(--surface)', color: 'var(--fg)' }}
           onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3" style={{ borderBottom: '1px solid var(--line)' }}>
          <div className="flex items-center gap-2">
            <Gauge size={16} style={{ color: 'var(--accent)' }} />
            <h3 className="text-sm font-medium">Plan and limits — {customer.name || customer.tenant_id}</h3>
          </div>
          <button onClick={onClose} aria-label="Close" disabled={busy}
            className="p-1.5 rounded-lg transition-colors hover:bg-surface-2" style={{ color: 'var(--fg-muted)' }}>
            <X size={16} />
          </button>
        </div>

        <div className="px-5 py-4 space-y-4">
          <div className="flex items-center gap-3">
            <label htmlFor="cust-plan" className="text-xs font-medium" style={{ color: 'var(--fg-muted)' }}>Plan</label>
            <select id="cust-plan" data-testid="customer-plan" value={planId ?? ''} disabled={!plans || busy}
              onChange={e => setPlanId(e.target.value === '' ? null : Number(e.target.value))}
              className="px-3 py-1.5 text-sm rounded-lg outline-none bg-canvas"
              style={{ border: '1px solid var(--line)', color: 'var(--fg)' }}>
              <option value="">No plan</option>
              {currentPlanInactive && (
                <option value={customer.plan_id}>{customer.plan} (inactive)</option>)}
              {(plans || []).map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            {!plans && <Loader2 size={14} className="animate-spin" style={{ color: 'var(--fg-faint)' }} />}
          </div>

          <table className="w-full text-sm" data-testid="customer-limits">
            <thead>
              <tr className="text-left text-xs" style={{ color: 'var(--fg-muted)', borderBottom: '1px solid var(--line)' }}>
                <th className="font-medium py-2 pr-4">Limit</th>
                <th className="font-medium py-2 pr-4 text-right">Usage now</th>
                <th className="font-medium py-2 pr-4 text-right">From plan</th>
                <th className="font-medium py-2 pr-4">Override</th>
                <th className="font-medium py-2 text-right">Effective</th>
              </tr>
            </thead>
            <tbody>
              {ROWS.map(([k, label, dec, min, use]) => {
                const c = checked[k];
                const fromPlan = num(planLimits[k]);
                const eff = c.error ? null : (c.value ?? fromPlan ?? (k === 'max_databases' ? customer.max_databases : null));
                return (
                  <tr key={k} style={{ borderBottom: '1px solid var(--line)' }}>
                    <td className="py-1.5 pr-4 whitespace-nowrap">{label}</td>
                    <td className="py-1.5 pr-4 text-right tabular-nums" style={{ color: 'var(--fg-muted)' }}>{fmt(use(usage))}</td>
                    <td className="py-1.5 pr-4 text-right tabular-nums" style={{ color: 'var(--fg-muted)' }}>{fmt(fromPlan)}</td>
                    <td className="py-1.5 pr-4">
                      <input type="number" min={min} step={dec ? 0.1 : 1} value={drafts[k]} disabled={busy}
                        data-testid={`override-${k}`}
                        placeholder={fromPlan == null ? 'no limit' : 'plan'}
                        onChange={e => setDrafts(d => ({ ...d, [k]: e.target.value }))}
                        onKeyDown={e => { if (e.key === 'Enter') save(); }}
                        className={`w-28 px-2 py-1 text-sm rounded-lg outline-none bg-canvas tabular-nums border ${c.error ? 'border-danger' : 'border-line'}`}
                        style={{ color: 'var(--fg)' }} />
                      {c.error && <span className="ml-2 text-xs text-danger">{c.error}</span>}
                    </td>
                    <td className="py-1.5 text-right tabular-nums font-medium">{eff == null ? 'no limit' : fmt(eff)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <p className="text-xs" style={{ color: 'var(--fg-faint)' }}>
            Empty override = the plan&apos;s value applies. Usage is the latest hourly measurement
            {usage.measured_at ? ` (${String(usage.measured_at).replace('T', ' ').slice(0, 16)})` : ' (not measured yet)'}.
          </p>
          {err && <p className="text-xs text-danger">{err}</p>}
        </div>

        <div className="flex items-center justify-end gap-2 px-5 py-3" style={{ borderTop: '1px solid var(--line)' }}>
          <button onClick={onClose} disabled={busy} className="px-3 py-1.5 text-xs rounded-lg transition-colors hover:bg-surface-2"
            style={{ color: 'var(--fg-muted)' }}>Cancel</button>
          <button onClick={save} disabled={!dirty || invalid || busy} data-testid="customer-limits-save"
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-lg font-medium text-accent-fg transition hover:brightness-95 disabled:opacity-50 disabled:cursor-not-allowed"
            style={{ background: 'var(--accent)' }}>
            {busy ? <Loader2 size={14} className="animate-spin" /> : <Save size={14} />}
            Save
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
