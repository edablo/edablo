// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/SampleDataBanner.jsx — T2294: "Remove sample data".
//
// Decision 6: sample rows are tracked by ID on the server, never by a visible
// marker field, and one action removes exactly those rows. A row the customer
// added by hand afterwards is not in that list, so it cannot be touched -- the
// sentence under the button says so, because "remove sample data" next to
// real data is a button people are right to be afraid of.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, Eraser, CalendarClock } from 'lucide-react';
import { removeTemplateSampleData, moveTemplateDates } from '../../api/system';
import { showToast } from '../../utils/toast';
import useTemplateJob from './useTemplateJob';

const BTN = 'inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-2 text-xs text-fg-2 hover:border-accent hover:text-fg disabled:opacity-50 min-h-[40px]';

export default function SampleDataBanner({ items, onChanged }) {
  const { t } = useTranslation('templates');
  const [busy, setBusy] = useState('');
  const [confirming, setConfirming] = useState('');
  const [moving, setMoving] = useState('');
  const { job, follow } = useTemplateJob();
  if (!items || !items.length) return null;
  const remove = async (applyId) => {
    setBusy(applyId); setConfirming('');
    try {
      const res = await removeTemplateSampleData(applyId);
      showToast(t('sample.removed', { count: res.removed || 0 }), 'success');
      onChanged?.(res);
    } catch (e) {
      showToast(e?.message || t('sample.failed'), 'error');
    } finally {
      setBusy('');
    }
  };
  // T2593: the sample dates lie around the day the template was added; this moves them
  // by whole weeks, so the calendar is full again and a Tuesday stays a Tuesday.
  const move = async (applyId) => {
    setMoving(applyId); setConfirming('');
    try {
      const last = await follow(() => moveTemplateDates(applyId));
      if (!last) return;
      showToast(last.ok ? t('sample.moved', { count: last.weeks || 0 }) : (last.message || t('sample.moveFailed')), last.ok ? 'success' : 'error');
      if (last.ok) onChanged?.({ sampleData: items.map(i => (i.applyId === applyId ? { ...i, weeksBehind: 0 } : i)) });
    } catch (e) {
      showToast(e?.message || t('sample.moveFailed'), 'error');
    } finally {
      setMoving('');
    }
  };
  const off = !!busy || !!moving;
  return (
    <div className="space-y-2" data-sample-banner="1">
      {items.map(it => (
        <div key={it.applyId} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface-2 px-3 py-2">
          <span className="text-xs text-fg-2 flex-1 min-w-0 max-sm:basis-full">
            {confirming === it.applyId ? t('sample.confirm') : t('sample.banner', { count: it.rows, name: it.label || it.templateId })}
          </span>
          {!!it.weeksBehind && confirming !== it.applyId && (
            <button disabled={off} data-sample-move={it.applyId} onClick={() => move(it.applyId)}
              title={t('sample.moveHint')} className={BTN}>
              {moving === it.applyId ? <Loader2 size={14} className="animate-spin" /> : <CalendarClock size={14} />}
              {moving === it.applyId ? t('job.move') : t('sample.move')}
              {moving === it.applyId && job?.progress?.total ? ` ${job.progress.done}/${job.progress.total}` : ''}
            </button>
          )}
          <button disabled={off} data-sample-remove={it.applyId}
            onClick={() => (confirming === it.applyId ? remove(it.applyId) : setConfirming(it.applyId))}
            className={BTN}>
            {busy === it.applyId ? <Loader2 size={14} className="animate-spin" /> : <Eraser size={14} />}
            {busy === it.applyId ? t('sample.removing') : t('sample.remove')}
          </button>
        </div>
      ))}
    </div>
  );
}
