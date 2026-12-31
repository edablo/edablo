// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PublicLinkPassword.jsx -- T2733: what a visitor meets on a public link with
// a password. The page asks once; the note it gets back rides in api/publicLinks.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Lock } from 'lucide-react';
import { unlockPublicForm } from '../api/publicLinks';

export default function PublicLinkPassword({ token, onOpen, onError }) {
  const { t } = useTranslation('common');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    if (busy || !password) return;
    setBusy(true); setError('');
    try { await unlockPublicForm(token, password); onOpen(); }
    catch (err) {
      if (err?.status === 403) { setPassword(''); setError(t('publicForm.passwordWrong')); }
      else if (err?.status === 429) setError(t('publicForm.passwordWait'));
      else if (err?.status === 401 || err?.status === 404) onError(err);
      else setError(t('publicForm.uploadFailed'));
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="text-center py-4">
      <Lock size={28} className="mx-auto mb-3 text-fg-faint" />
      <div className="text-base font-semibold text-fg mb-1">{t('publicForm.passwordHeading')}</div>
      <div className="text-sm text-fg-2 mb-4">{t('publicForm.passwordBody')}</div>
      <input type="password" autoFocus autoComplete="off" aria-label={t('publicForm.passwordLabel')}
             placeholder={t('publicForm.passwordLabel')} value={password} onChange={e => setPassword(e.target.value)}
             className="w-full rounded-lg border border-line bg-surface text-fg text-base sm:text-sm px-3 py-2.5 focus:outline-none focus:border-accent" />
      {error && <div role="alert" className="text-sm text-danger mt-2">{error}</div>}
      <button type="submit" disabled={busy || !password}
              className="mt-4 w-full rounded-xl bg-accent text-accent-fg text-sm font-semibold px-5 py-2.5 disabled:opacity-60">
        {t('publicForm.passwordOpen')}
      </button>
    </form>
  );
}
