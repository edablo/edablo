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
import { Loader2, Eraser } from 'lucide-react';
import { removeTemplateSampleData } from '../../api/system';
import { showToast } from '../../utils/toast';

export default function SampleDataBanner({ items, onChanged }) {
  const { t } = useTranslation('templates');
  const [busy, setBusy] = useState('');
  const [confirming, setConfirming] = useState('');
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
  return (
    <div className="space-y-2" data-sample-banner="1">
      {items.map(it => (
        <div key={it.applyId} className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface-2 px-3 py-2">
          <span className="text-xs text-fg-2 flex-1 min-w-0">
            {confirming === it.applyId ? t('sample.confirm') : t('sample.banner', { count: it.rows, name: it.label || it.templateId })}
          </span>
          <button disabled={!!busy} data-sample-remove={it.applyId}
            onClick={() => (confirming === it.applyId ? remove(it.applyId) : setConfirming(it.applyId))}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line px-3 py-2 text-xs text-fg-2 hover:border-accent hover:text-fg disabled:opacity-50 min-h-[40px]">
            {busy === it.applyId ? <Loader2 size={14} className="animate-spin" /> : <Eraser size={14} />}
            {busy === it.applyId ? t('sample.removing') : t('sample.remove')}
          </button>
        </div>
      ))}
    </div>
  );
}
