// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/ManyChange.jsx -- T2579: what the card says about the same values in
// many records: the first names, per field what they hold now and what they will hold.
import { ArrowRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { safeHref } from '../../utils/safeUrl';

export default function ManyChange({ c, open }) {
  const { t } = useTranslation('assistant');
  const rest = c.count - (c.records || []).length;
  return (
    <div className="pl-3 space-y-0.5" data-assistant-many={c.count}>
      <div className="text-fg-2 break-words">
        {(c.records || []).map((r, i) => (
          <span key={i}>{i > 0 && ', '}{r.link
            ? <a href={safeHref(r.link)} onClick={e => open(e, r.link)} className="text-accent hover:underline">{r.name}</a> : r.name}</span>
        ))}
        {rest > 0 && ` ${t('card.manyMore', { count: rest })}`}
      </div>
      {(c.fields || []).map((f, i) => (
        <div key={i} className="break-words" data-assistant-field={f.field}>
          <span className="text-fg-muted">{f.field}: </span>
          <span className="text-fg-muted">
            {(f.was || []).map(w => `${w.value || t('card.empty')} (${w.count})`).join(', ')}
            {f.was_more > 0 && ` ${t('card.manyOther', { count: f.was_more })}`}
          </span>
          <ArrowRight size={12} className="inline mx-1 text-fg-muted" />
          <span className="text-fg">{f.will || t('card.empty')}</span>
        </div>
      ))}
      {c.same > 0 && <div className="text-fg-muted" data-assistant-same={c.same}>{t('card.manySame', { count: c.same })}</div>}
      <div className="text-fg-muted">{t('card.manyQuiet')}</div>
    </div>
  );
}
