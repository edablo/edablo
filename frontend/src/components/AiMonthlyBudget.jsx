// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AiMonthlyBudget.jsx -- T2109: the plan's monthly AI credits, as a bar.
// Reads GET /api/ai/budget. No monthly limit recorded = renders nothing (the daily
// budgets below are then the only ones). 80% turns amber and 100% red with the
// sentence the 429 will carry, so the refusal is never the first the owner hears.
//
// T2339 (self-hosted, EDABLO_MODE=single): the answer carries `unit: "usd"` and
// `key_configured`. There is no plan there -- the bar shows the installation's
// estimated spend against AI_MONTHLY_LIMIT_USD from .env, and a missing API key
// is said HERE, on the page the owner opens to turn AI on, instead of only as a
// refusal later. On our servers (multi) neither field is sent and nothing changes.
import { useEffect, useState } from 'react';
import { apiGet } from '../api/client';

const usd = (n) => `$${Number(n || 0).toFixed(2)}`;

export default function AiMonthlyBudget() {
  const [b, setB] = useState(null);
  useEffect(() => {
    let alive = true;
    apiGet('/api/ai/budget').then((r) => { if (alive) setB(r); }).catch(() => {});
    return () => { alive = false; };
  }, []);
  if (!b) return null;
  const isUsd = b.unit === 'usd';
  const noKey = isUsd && b.key_configured === false;
  if (!noKey && b.limit == null) return null;
  const pct = Math.min(100, b.pct ?? 0);
  const color = b.level >= 100 ? 'var(--danger)' : b.level >= 80 ? 'var(--warn)' : 'var(--accent)';
  return (
    <div className="rounded-xl shadow-sm p-5 space-y-3"
         style={{ background: 'var(--surface, #fff)', border: '1px solid var(--line, #e5e7eb)' }}>
      {noKey && (
        <div data-ai-no-key="1">
          <p className="text-2xs uppercase tracking-wide font-semibold mb-1"
             style={{ color: 'var(--fg-muted)' }}>AI is not set up</p>
          <p className="text-xs text-fg-2">
            This installation has no Anthropic API key, so AI features are unavailable. The
            installation administrator adds <code>ANTHROPIC_API_KEY</code> to the <code>.env</code> file
            and runs <code>sudo docker compose up -d</code>. Everything else in the panel works without it.
          </p>
        </div>
      )}
      {b.limit != null && (
        <div>
          <p className="text-2xs uppercase tracking-wide font-semibold mb-3"
             style={{ color: 'var(--fg-muted)' }}>
            {isUsd ? `Monthly AI spending limit (${b.month})` : `Monthly AI credits (${b.month})`}
          </p>
          <div className="h-2 rounded-full overflow-hidden" style={{ background: 'var(--line, #e5e7eb)' }}>
            <div className="h-full" style={{ width: `${pct}%`, background: color }} />
          </div>
          {isUsd ? (
            <p className="text-xs mt-2 text-fg-2">
              {usd(b.used)} of {usd(b.limit)} used ({b.pct}%, estimated).
              {b.level >= 100 && ' AI features are paused until next month. The installation administrator can raise AI_MONTHLY_LIMIT_USD in .env.'}
              {b.level === 80 && ' At 100% AI features pause until next month.'}
            </p>
          ) : (
            <p className="text-xs mt-2 text-fg-2">
              {b.used} of {b.limit} credits used ({b.pct}%).
              {b.level >= 100 && ' AI features are paused until next month. Ask edablo to raise the plan.'}
              {b.level === 80 && ' At 100% AI features pause until next month.'}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
