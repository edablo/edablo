// SPDX-License-Identifier: AGPL-3.0-or-later
// components/UpdateAvailableBanner.jsx -- T2343 (epic T719): "a newer version of
// EDABLO is available", for the owner of a SELF-HOSTED installation only.
//
// The server decides whether there is one (GET /api/version, `update`; the check
// itself is backend/update_check.py). In `multi` -- our own servers -- nothing is
// rendered and nothing is even asked. Dismissing hides THAT version; the next
// release shows again. A failed request shows nothing: this is a hint, never an
// error.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CircleArrowUp, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { readRaw, writeRaw } from '../utils/storage';
import useLatestRelease from '../hooks/useLatestRelease';
import UpdateHow from './UpdateHow';

const DISMISSED_KEY = 'edablo_update_dismissed';

export default function UpdateAvailableBanner() {
  const { user } = useAuth();
  const { t } = useTranslation('common');
  const release = useLatestRelease(user);
  const latest = release?.latest;
  const [dismissed, setDismissed] = useState(() => readRaw(DISMISSED_KEY));

  if (!latest || latest === dismissed) return null;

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
        <UpdateHow oneFile={release.one_file} />
      </span>
      <button type="button" onClick={dismiss} aria-label={t('update.dismiss')} title={t('update.dismiss')}
              className="shrink-0 p-1 rounded-lg text-fg-muted hover:text-fg-2">
        <X size={14} />
      </button>
    </div>
  );
}
