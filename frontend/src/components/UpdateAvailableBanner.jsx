// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UpdateAvailableBanner.jsx -- T2343 (epic T719): "a newer version of
// EDABLO is available", for the owner of a SELF-HOSTED installation only.
//
// The server decides whether there is one (GET /api/version, `update`; the check
// itself is backend/update_check.py). In `multi` -- our own servers -- nothing is
// rendered and nothing is even asked. Dismissing hides THAT version; the next
// release shows again. A failed request shows nothing: this is a hint, never an
// error.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CircleArrowUp, X } from 'lucide-react';
import { apiGet } from '../api/client';
import { useAuth } from '../context/AuthContext';
import { readRaw, writeRaw } from '../utils/storage';
import { isInstallationAdmin } from '../config/systemSections';

const DISMISSED_KEY = 'edablo_update_dismissed';
const EVERY_MS = 6 * 60 * 60 * 1000;

export default function UpdateAvailableBanner() {
  const { user } = useAuth();
  const { t } = useTranslation('common');
  const [latest, setLatest] = useState(null);
  const [dismissed, setDismissed] = useState(() => readRaw(DISMISSED_KEY));
  // Owner or developer (the same two the server answers), not while previewing a role.
  const audience = isInstallationAdmin(user)   // T2358: with many companies, the operator only
    && (user?.real_role === 'owner' || !!user?.developer)
    && !user?.view_as?.length;

  useEffect(() => {
    if (!audience) return undefined;
    let alive = true;
    const ask = () => apiGet('/api/version', { noOfflineReport: true })
      .then((r) => { if (alive) setLatest(r?.update?.latest || null); })
      .catch(() => {});
    ask();
    const timer = setInterval(ask, EVERY_MS);
    return () => { alive = false; clearInterval(timer); };
  }, [audience]);

  if (!audience || !latest || latest === dismissed) return null;

  const dismiss = () => {
    writeRaw(DISMISSED_KEY, latest);
    setDismissed(latest);
  };

  return (
    <div data-update-available={latest} data-toolbar="1" role="status"
         className="flex-shrink-0 flex items-center gap-2 px-4 py-2 text-sm text-fg-2 bg-accent-bg border-b border-line min-w-0">
      <CircleArrowUp size={16} className="shrink-0 text-accent" />
      <span className="min-w-0 flex-1">
        <span className="font-semibold">{t('update.available', { version: latest })}</span>{' '}
        {t('update.how')}
      </span>
      <button type="button" onClick={dismiss} aria-label={t('update.dismiss')} title={t('update.dismiss')}
              className="shrink-0 p-1 rounded-lg text-fg-muted hover:text-fg-2">
        <X size={14} />
      </button>
    </div>
  );
}
