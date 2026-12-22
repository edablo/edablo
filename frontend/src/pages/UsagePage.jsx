// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/UsagePage.jsx — Workspace > Usage (owner-only). T723 S8.
//
// The customer's own "used of allotted": one bar per metric, from GET /api/usage.
// The numbers are the SAME the operator's Monitoring page and the 80/100% alerts
// read (hourly measurement + effective limits: override > plan), and the levels
// arrive computed by the server (usage_alerts.meters), so this page never
// decides anything -- amber from 80%, red from 100%, and nothing is blocked.
import { useEffect, useState } from 'react';
import { Gauge } from 'lucide-react';
import { ACCENT } from '../constants';
import { useAuth } from '../context/AuthContext';
import { apiGet } from '../api/client';
import { isSingleMode } from '../config/systemSections';   // T2338

const FULL = 100;
const WARN = 80;

// How each metric prints its numbers. Storage and traffic arrive in GB.
const UNIT = { storage: ' GB', traffic: ' GB' };

function fmt(key, v) {
  if (v === null || v === undefined || v === '') return '–';
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  const s = UNIT[key]
    ? n.toLocaleString('en-US', { maximumFractionDigits: 2 })
    : Math.round(n).toLocaleString('en-US');
  return s + (UNIT[key] || '');
}

function when(ts) {
  return ts ? String(ts).replace('T', ' ').slice(0, 16) : null;
}

function Meter({ m, includedUsers }) {
  const hasLimit = m.limit !== null && m.limit !== undefined;
  const pct = hasLimit && m.pct !== null ? Math.min(100, Math.max(0, m.pct)) : 0;
  const tone = m.level >= FULL ? 'bg-danger' : m.level >= WARN ? 'bg-warn' : '';
  const toneText = m.level >= FULL ? 'text-danger' : m.level >= WARN ? 'text-warn' : 'text-fg-faint';
  return (
    <div className="py-2.5">
      <div className="flex items-baseline justify-between gap-3">
        <span className="text-sm font-medium text-fg">{m.label}</span>
        <span className="text-sm tabular-nums text-fg">
          {fmt(m.key, m.used)}
          <span className="text-fg-faint"> / {hasLimit ? fmt(m.key, m.limit) : 'no limit'}</span>
        </span>
      </div>
      <div className="mt-1.5 h-2 rounded-full overflow-hidden" style={{ background: 'var(--line, #e5e7eb)' }}>
        {hasLimit && (
          <div className={`h-full rounded-full ${tone}`}
               style={{ width: `${pct}%`, ...(tone ? {} : { background: 'var(--accent)' }) }} />
        )}
      </div>
      <div className="mt-1 flex justify-between text-2xs">
        <span className="text-fg-faint">
          {m.key === 'users' && includedUsers != null ? `${fmt('users', includedUsers)} included in the plan` : ''}
        </span>
        {hasLimit && m.pct !== null && <span className={`tabular-nums ${toneText}`}>{m.pct}%</span>}
      </div>
    </div>
  );
}

export default function UsagePage() {
  const { user } = useAuth();
  const isOwner = user?.real_role === 'owner' || user?.role === 'owner';
  // T2338: plans and limits do not exist in a self-hosted installation; the
  // route stays (a bookmark lands here) but asks the API nothing -- it is 404.
  const single = isSingleMode(user);
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');

  useEffect(() => {
    if (!isOwner || single) return;
    let alive = true;
    apiGet('/api/usage')
      .then((d) => { if (alive) setData(d); })
      .catch((e) => { if (alive) setErr(e?.message || 'Could not load usage.'); });
    return () => { alive = false; };
  }, [isOwner, single]);

  if (single) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3 px-6 text-center">
        <Gauge size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">Plans and usage limits do not apply to this installation.</p>
      </div>
    );
  }

  if (!isOwner) {
    return (
      <div className="flex flex-col items-center justify-center h-full text-fg-faint gap-3 px-6 text-center">
        <Gauge size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">This page is available to workspace owners only.</p>
      </div>
    );
  }

  const meters = Array.isArray(data?.meters) ? data.meters : [];
  const measured = when(data?.measured_at);

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <Gauge size={20} style={{ color: ACCENT }} />
          <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>Usage</h1>
        </div>

        {err && <p className="text-sm text-danger">{err}</p>}
        {!data && !err && <p className="text-sm text-fg-faint">Loading…</p>}

        {data && (
          <div className="rounded-xl shadow-sm p-5"
               style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
            <div className="flex items-baseline justify-between gap-3 mb-2">
              <p className="text-sm text-fg">
                Plan: <span className="font-semibold">{data.plan || 'No plan'}</span>
              </p>
              <p className="text-2xs text-fg-faint">
                {measured ? `Measured ${measured}` : 'Not measured yet'}
              </p>
            </div>
            {meters.map((m) => <Meter key={m.key} m={m} includedUsers={data.included_users} />)}
            <p className="text-2xs text-fg-faint mt-3">
              Measured every hour. AI credits and traffic count from the 1st of the month.
              Two limits do block: with no databases left you cannot add one, and at 100% of AI credits AI pauses until next month. Other limits block nothing.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
