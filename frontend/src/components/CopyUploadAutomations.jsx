// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyUploadAutomations.jsx -- T2632: the automations an upload brought in. They
// are switched off; this says so, what to fill in for each one, and links to it.
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';
import { Zap } from 'lucide-react';

export default function CopyUploadAutomations({ items }) {
  const { t } = useTranslation('copies');
  if (!Array.isArray(items) || items.length === 0) return null;
  return (
    <div className="space-y-2 rounded-lg p-3 bg-surface-2" data-testid="copy-put-automations">
      <p className="flex items-center gap-1.5 text-sm font-semibold text-fg"><Zap size={16} /> {t('put.autos.title', { count: items.length })}</p>
      <p className="text-sm text-fg-2">{t('put.autos.why')}</p>
      <p className="text-sm text-fg-2">{t('put.autos.how')}</p>
      <ul className="divide-y divide-line">
        {items.map(a => (
          <li key={a.id} className="py-2 space-y-1" data-testid="copy-put-automation">
            <div className="flex flex-wrap items-baseline gap-x-2">
              <Link to={`/workspace/automations?open=${a.id}`} data-tap className="text-sm font-semibold text-accent-strong underline break-words">{a.name}</Link>
              <span className="text-2xs text-fg-muted">{t(`put.autos.was.${a.was}`)}</span>
            </div>
            {a.todo.length === 0 ? <p className="text-2xs text-fg-muted">{t('put.autos.ready')}</p> : (
              <ul className="text-2xs text-fg-2 list-disc pl-5 space-y-0.5">
                {a.todo.map((x, i) => (
                  <li key={i} className="break-words">
                    {x.step > 0 && <>{t('put.autos.step', { n: x.step })}: </>}{t(`put.autos.todo.${x.what}`, { name: x.name || '', n: x.step })}
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
