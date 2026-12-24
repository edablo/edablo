// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/ShiftChange.jsx -- T2580: what the card says about a record that is moved
// in time: EVERY record that moves with it, the old and the new dates, and who stays behind.
import { ArrowRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { safeHref } from '../../utils/safeUrl';

export default function ShiftChange({ c, open }) {
  const { t } = useTranslation('assistant');
  return (
    <div className="pl-3 space-y-0.5" data-assistant-shift={c.count}>
      <ul className="space-y-0.5 max-h-64 overflow-y-auto">
        {(c.records || []).map((r, i) => (
          <li key={i} className="break-words" data-assistant-shift-row={i}>
            {r.link ? <a href={safeHref(r.link)} onClick={e => open(e, r.link)} className="text-accent hover:underline">{r.name}</a> : r.name}
            {(r.dates || []).map((d, j) => (
              <div key={j} className="pl-3">
                <span className="text-fg-muted">{d.field}: </span>
                <span className="line-through text-fg-muted">{d.was}</span>
                <ArrowRight size={12} className="inline mx-1 text-fg-muted" />
                <span className="text-fg">{d.will}</span>
              </div>
            ))}
          </li>
        ))}
      </ul>
      {c.stay > 0 && <div className="text-fg-2" data-assistant-stay={c.stay}>{t('card.shiftStay', { count: c.stay })}</div>}
      {c.undated > 0 && <div className="text-fg-2" data-assistant-undated={c.undated}>{t('card.shiftUndated', { count: c.undated })}</div>}
      <div className="text-fg-muted">{t('card.manyQuiet')}</div>
    </div>
  );
}
