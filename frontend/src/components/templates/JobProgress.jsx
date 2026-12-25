// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/JobProgress.jsx — T2593: what the server is doing right now.
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { jobPercent } from './templateGalleryModel';

export default function JobProgress({ job, note = true }) {
  const { t } = useTranslation('templates');
  if (!job) return null;
  const percent = jobPercent(job.progress);
  const step = job.progress?.step || 'start';
  return (
    <div className="rounded-xl border border-line bg-surface-2 p-3 space-y-2" data-template-job={step} role="status">
      <div className="flex items-center gap-2 text-xs text-fg-2">
        <Loader2 size={14} className="animate-spin shrink-0" />
        <span className="flex-1 min-w-0">{t(`job.${step}`, { defaultValue: t('job.start') })}</span>
        {percent !== null && <span className="tabular-nums" data-template-job-percent={percent}>{percent}%</span>}
      </div>
      {percent !== null && (
        <div className="h-1.5 rounded-full bg-line overflow-hidden">
          <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${percent}%` }} />
        </div>
      )}
      {note && <p className="text-2xs text-fg-faint">{t('job.note')}</p>}
    </div>
  );
}
