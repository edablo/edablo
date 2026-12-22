// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateCard.jsx — T2294: one card in the gallery.
//
// Decision 3 of the ticket: name, one-line purpose, what it creates, and a way
// to look before using. The card says "creates 3 tables · 3 pages" for an app
// template and "maps onto a table you already have" for a page template, so the
// difference between the two kinds is read from the consequence, not from a
// word the reader has to learn.
import { useTranslation } from 'react-i18next';
import { Eye } from 'lucide-react';
import IconDisplay from '../IconDisplay';

export function createsLine(card, t) {
  if (card.kind !== 'app') return t('card.mapsOnto');
  const c = card.creates || {};
  return [t('card.tables', { count: c.tables || 0 }), t('card.pages', { count: c.pages || 0 })].join(' · ');
}

export default function TemplateCard({ card, onOpen }) {
  const { t } = useTranslation('templates');
  return (
    <button onClick={() => onOpen(card)} disabled={!!card.broken}
      data-template-card={`${card.kind}:${card.id}`}
      className="flex flex-col items-start gap-2 rounded-xl border border-line bg-surface p-4 text-left transition-colors hover:border-accent disabled:opacity-50 disabled:hover:border-line">
      <div className="flex w-full items-center gap-2">
        <IconDisplay iconName={card.icon || (card.kind === 'app' ? 'Boxes' : 'LayoutTemplate')} size={18} className="text-accent" />
        <span className="text-sm font-medium text-fg flex-1 min-w-0 truncate">{card.label}</span>
        <span className="text-2xs rounded-lg border border-line px-1.5 py-0.5 text-fg-muted shrink-0">{t(`kind.${card.kind}`)}</span>
      </div>
      <span className="text-xs text-fg-2 leading-snug">{card.description}</span>
      {/* A template whose file failed to parse stays VISIBLE and disabled: one
          that quietly stops being offered is the silence this feature avoids. */}
      {card.broken
        ? <span className="text-xs text-danger">{t('card.broken')}</span>
        : <span className="text-2xs text-fg-faint">{createsLine(card, t)}</span>}
      {!card.broken && (
        <span className="mt-auto flex items-center gap-1 text-xs font-medium text-accent-strong">
          <Eye size={14} /> {t('card.preview')}
        </span>
      )}
    </button>
  );
}
