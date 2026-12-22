// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TwoFactorPolicyPanel.jsx -- T2365 (Workspace > Users, owner only):
// who must use two-factor sign-in, and which active accounts have none.
import { useEffect, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { twofaPolicy, saveTwofaPolicy } from '../api/auth';
import { showToast } from '../utils/toast';

const KINDS = [
  { id: 'owner',     label: 'Owners' },
  { id: 'designer',  label: 'Designers' },
  { id: 'developer', label: 'Developers', devOnly: true },
];

export default function TwoFactorPolicyPanel({ isDevTenant }) {
  const [view, setView] = useState(null);   // {roles, without, self_enabled, suspended}
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    const load = () => twofaPolicy()
      .then((d) => { if (alive) setView(d); })
      .catch((e) => { if (alive) setError(e?.message || 'Could not load'); });
    load();
    // T2517: the settings window lies OVER this page, so your own 2FA can change under it
    window.addEventListener('edablo:own-2fa', load);
    return () => { alive = false; window.removeEventListener('edablo:own-2fa', load); };
  }, []);

  if (!view) return <p className="text-xs text-fg-faint">{error || 'Loading…'}</p>;

  // Switching on needs your own 2FA; switching off never does.
  const blocked = !view.self_enabled && !view.roles.length;

  const toggle = async (id) => {
    const roles = view.roles.includes(id) ? view.roles.filter((r) => r !== id) : [...view.roles, id];
    setBusy(true);
    try {
      setView(await saveTwofaPolicy(roles));
      showToast(roles.length ? 'Two-factor rule saved' : 'Two-factor rule switched off', 'success');
    } catch (e) {
      showToast(e?.message || 'Could not save');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      <p className="text-xs text-fg-muted">
        People you tick must set up an authenticator app before they can go on. API tokens and
        connectors are not affected. Off by default.
      </p>
      <div className="flex flex-wrap gap-4">
        {KINDS.filter((k) => !k.devOnly || isDevTenant || view.roles.includes(k.id)).map((k) => (
          <label key={k.id} className="flex items-center gap-2 text-sm text-fg">
            <input type="checkbox" checked={view.roles.includes(k.id)}
              disabled={busy || blocked} onChange={() => toggle(k.id)} />
            {k.label}
          </label>
        ))}
      </div>
      {view.suspended && (
        <p className="text-xs text-fg-2 font-medium">
          The rule is not in force now: EDABLO_TWOFA_RULE=off is set on the server.
        </p>
      )}
      {blocked && (
        <p className="text-xs text-fg-muted">
          First turn on two-factor sign-in on your own account (Settings → Account).
        </p>
      )}
      {view.without.length === 0 ? (
        <p className="text-xs text-fg-muted flex items-center gap-1.5">
          <ShieldCheck size={14} /> Every active account uses two-factor sign-in.
        </p>
      ) : (
        <div>
          <p className="text-xs font-medium text-fg-2 mb-1">
            Without two-factor sign-in ({view.without.length})
          </p>
          <ul className="text-xs text-fg-muted space-y-0.5 max-h-40 overflow-y-auto">
            {view.without.map((u) => (
              <li key={u.email}>
                {u.name && u.name !== u.email ? `${u.name} · ` : ''}{u.email}
                {u.required && <span className="text-fg-2 font-medium"> · required</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
