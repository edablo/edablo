// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateDetail.jsx — T2294: one template, opened.
//
// Left: what it is and what using it does. Right: the LIVE preview (decision 2)
// -- the real page widgets on bundled sample data, read-only. The order of the
// ticket is the order of this screen: look first, then use.
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Table2, FileText } from 'lucide-react';
import IconDisplay from '../IconDisplay';
import TemplateUsePanel from './TemplateUsePanel';
import TemplatePreview from './TemplatePreview';
import { createsLine } from './TemplateCard';

function NameList({ icon: Icon, title, names }) {
  if (!names || !names.length) return null;
  return (
    <div>
      <div className="text-2xs font-medium text-fg-muted mb-1">{title}</div>
      <ul className="space-y-1">
        {names.map((n, i) => (
          <li key={i} className="flex items-center gap-1.5 text-xs text-fg-2"><Icon size={12} className="text-fg-faint shrink-0" /> {n}</li>
        ))}
      </ul>
    </div>
  );
}

export default function TemplateDetail({ card, cards, tableCount, lang, job, follow, onBack, onAppApplied, onPageApplied, onOpenCard }) {
  const { t } = useTranslation('templates');
  const hasPreview = card.kind === 'app' || !!card.previewFrom;
  return (
    <div className="flex flex-1 min-h-0 flex-col lg:flex-row" data-template-detail={`${card.kind}:${card.id}`}>
      <div className="lg:w-80 shrink-0 overflow-y-auto border-b lg:border-b-0 lg:border-r border-line p-4 space-y-4">
        <button onClick={onBack} data-template-back="1"
          className="flex items-center gap-1.5 text-xs text-fg-faint hover:text-fg-2 min-h-[40px]">
          <ArrowLeft size={14} /> {t('back')}
        </button>
        <div className="flex items-center gap-2">
          <IconDisplay iconName={card.icon || 'LayoutTemplate'} size={18} className="text-accent" />
          <h3 className="text-sm font-semibold text-fg">{card.label}</h3>
        </div>
        <p className="text-xs text-fg-2 leading-snug">{card.description}</p>
        <p className="text-2xs text-fg-faint">{createsLine(card, t)}</p>
        {card.kind === 'app' ? (
          <div className="space-y-3">
            <NameList icon={Table2} title={t('detail.tables')} names={card.tableNames} />
            <NameList icon={FileText} title={t('detail.pages')} names={card.pageNames} />
          </div>
        ) : (
          <NameList icon={Table2} title={t('detail.needs')} names={(card.requires || []).map(r => r.label)} />
        )}
        <div className="border-t border-line pt-3">
          <TemplateUsePanel key={`${card.kind}:${card.id}`} card={card} cards={cards} tableCount={tableCount} lang={lang}
            job={job} follow={follow} onAppApplied={onAppApplied} onPageApplied={onPageApplied} onOpenCard={onOpenCard} />
        </div>
      </div>
      <div className="flex-1 min-w-0 min-h-0 flex flex-col">
        {hasPreview
          ? <TemplatePreview key={`${card.kind}:${card.id}`} kind={card.kind} id={card.id} lang={lang} />
          : <p className="p-4 text-xs text-fg-faint">{t('detail.noPreview')}</p>}
      </div>
    </div>
  );
}
