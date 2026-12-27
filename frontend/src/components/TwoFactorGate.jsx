// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TwoFactorGate.jsx -- T2365: a company may require 2FA. A person the
// rule names and who has none sees this screen instead of the app (the server
// refuses everything else anyway). Held until the setup is FINISHED: /me stops
// reporting it as soon as the code is accepted, and the recovery codes, shown
// once, are still on the screen then (a tab regaining focus re-asks /me).
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { LogOut } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ACCENT } from '../constants';
import { lazyDialog } from './lazyPart';

const P = { text: 'var(--fg)', border: 'var(--line)', active: ACCENT, hover: 'var(--surface-2)' };

const TwoFactorSection = lazyDialog(() => import('./AccountTab').then(m => m && { default: m.TwoFactorSection }), 'twofactor');   // T2647

export default function TwoFactorGate({ children }) {
  const { user, logout, refreshUser } = useAuth();
  const { t } = useTranslation('settings');
  const [held, setHeld] = useState(false);
  const required = !!user?.twofa_setup_required;
  if (required && !held) setHeld(true);
  if (!required && !held) return children;

  const finished = async () => { await refreshUser(); setHeld(false); };

  return (
    <div className="h-full overflow-y-auto p-6 flex justify-center items-start">
      <div className="w-full max-w-md rounded-xl shadow-sm p-6"
           style={{ background: 'var(--surface)', border: '1px solid var(--line)' }}>
        <h1 className="text-xl font-semibold" style={{ color: 'var(--fg)' }}>
          {t('account.twofaRequiredTitle')}
        </h1>
        <p className="text-sm mt-1" style={{ color: 'var(--fg-muted)' }}>
          {t('account.twofaRequiredDesc')}
        </p>
        <TwoFactorSection P={P} t={t} onChanged={finished} />
        <button onClick={logout}
          className="flex items-center gap-1.5 mt-5 text-xs"
          style={{ color: 'var(--fg-muted)', background: 'transparent', border: 'none', cursor: 'pointer' }}>
          <LogOut size={14} /> {t('account.twofaRequiredSignOut')}
        </button>
      </div>
    </div>
  );
}
