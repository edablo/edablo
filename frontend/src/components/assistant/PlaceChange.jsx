// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/PlaceChange.jsx -- T2580: where a record goes in the table's own order:
// above or below which record, or to an end. A move also says where the record stands now.
import { useTranslation } from 'react-i18next';
import { safeHref } from '../../utils/safeUrl';

const KEY = { before: 'placeAbove', after: 'placeBelow', first: 'placeFirst', last: 'placeLast' };

export default function PlaceChange({ c, open }) {
  const { t } = useTranslation('assistant');
  const p = c.place;
  return (
    <div className="pl-3" data-assistant-place={p.at}>
      {c.action === 'move' && (
        <div className="text-fg-muted">{c.below ? t('card.placeNow', { record: c.below }) : t('card.placeNowFirst')}</div>
      )}
      <div className="text-fg">
        {t(`card.${KEY[p.at]}`)}
        {p.record && <> {p.link ? <a href={safeHref(p.link)} onClick={e => open(e, p.link)} className="text-accent hover:underline">{p.record}</a> : p.record}</>}
      </div>
      <div className="text-fg-muted">{t('card.placeOrder')}</div>
    </div>
  );
}
