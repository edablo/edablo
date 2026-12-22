// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PublicDemoBanner.jsx -- T2386: the strip every visitor of the PUBLIC demo
// tenant sees under the Topbar. Not dismissable on purpose: the sentence it carries
// ("your changes are gone tomorrow") is the one a visitor must not miss before they
// spend an hour building something. The flag comes from /me (`public_demo`), which
// the server derives from the tenant's PUBLIC_DEMO.json (backend/public_demo.py).
import { useTranslation } from 'react-i18next';
import { FlaskConical } from 'lucide-react';
import { useAuth } from '../context/AuthContext';

export default function PublicDemoBanner() {
  const { user } = useAuth();
  const { t } = useTranslation('common');
  if (!user?.public_demo) return null;
  return (
    <div data-public-demo="1" role="status"
         className="flex-shrink-0 flex items-center gap-2 px-4 py-2 text-sm text-fg-2 bg-accent-bg border-b border-line min-w-0">
      <FlaskConical size={16} className="shrink-0 text-accent" />
      <span className="min-w-0 flex-1">
        <span className="font-semibold">{t('publicDemo.title')}</span>{' '}
        {t('publicDemo.body')}
      </span>
    </div>
  );
}
