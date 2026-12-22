// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CustomerUsageCell.jsx — T723 S4/S7: one customer's plan and the
// limits it is close to, in the Customers roster.
//
// DISPLAY ONLY. The levels arrive computed by the server (usage_alerts.levels:
// >= 80% amber, >= 100% red, effective limits = override > plan > legacy), so
// this cell never decides anything -- a customer over a limit keeps working.
// Counters and metadata only (T83): the numbers are the hourly measurement.
import { AlertTriangle } from 'lucide-react';

const FULL = 100;

export default function CustomerUsageCell({ customer }) {
  const all = Array.isArray(customer?.alerts) ? customer.alerts : [];
  // T2109: the AI credits get their OWN line under the plan name, always -- also
  // below 80% and with no limit -- so a roster of interns reads "0 / 7000" and not
  // silence. At >= 80% the server's level badge (same one as the other limits) is
  // used as is; below it the same numbers show without the badge.
  const aiBadge = all.find(a => a.key === 'ai');
  const alerts = all.filter(a => a.key !== 'ai');
  const aiLimit = Number(customer?.limits?.ai_credits);
  const aiUsed = Number(customer?.usage?.ai_credits_mtd) || 0;
  const measured = customer?.usage?.measured_at;
  return (
    <div className="flex flex-col gap-1 min-w-[9rem]"
         title={measured ? `Last measured ${String(measured).replace('T', ' ').slice(0, 16)}` : 'Not measured yet'}>
      <span className="text-xs" style={{ color: customer?.plan ? 'var(--fg)' : 'var(--fg-faint)' }}>
        {customer?.plan || 'No plan'}
      </span>
      <div className="flex items-center gap-1">
        {aiBadge ? (
          <span className={`inline-flex items-center gap-1 text-xs tabular-nums ${aiBadge.level >= FULL ? 'text-danger' : 'text-warn'}`}>
            <AlertTriangle size={12} />
            AI: {aiBadge.used} / {aiBadge.limit} ({aiBadge.pct}%)
          </span>
        ) : (
          <span className="text-xs tabular-nums" style={{ color: 'var(--fg-faint)' }}>
            {aiLimit > 0
              ? `AI: ${aiUsed} / ${aiLimit} (${Math.round(100 * aiUsed / aiLimit)}%)`
              : 'AI: no limit'}
          </span>
        )}
      </div>
      {alerts.map(a => (
        <span key={a.key}
              className={`inline-flex items-center gap-1 text-xs tabular-nums ${a.level >= FULL ? 'text-danger' : 'text-warn'}`}>
          <AlertTriangle size={12} />
          {a.label}: {a.used} / {a.limit} ({a.pct}%)
        </span>
      ))}
    </div>
  );
}
