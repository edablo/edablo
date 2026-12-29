// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateDetail.jsx — T2294: one template, opened.
//
// Left: what it is and what using it does. Right: the LIVE preview (decision 2)
// -- the real page widgets on bundled sample data, read-only. The order of the
// ticket is the order of this screen: look first, then use.
//
// Below lg (T2708) the two columns cannot share the height: the whole detail
// scrolls, the preview has its own fixed height, and a bar above the scroller
// keeps "back", "preview" and "use" within reach. From lg up the wrapper is
// `lg:contents` and the bar is hidden, so the desktop layout does not see them.
import { useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, Table2, FileText } from 'lucide-react';
import IconDisplay from '../IconDisplay';
import TemplateUsePanel from './TemplateUsePanel';
import TemplatePreview from './TemplatePreview';
import { createsLine } from './TemplateCard';

const JUMP = 'rounded-lg border border-line px-3 py-1.5 text-xs text-fg-2 hover:border-accent min-h-[40px]';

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
  const previewRef = useRef(null);
  const useSectionRef = useRef(null);
  const jump = (ref) => ref.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
  return (
    <div className="flex flex-1 min-h-0 flex-col lg:flex-row" data-template-detail={`${card.kind}:${card.id}`}>
      <div className="lg:hidden flex items-center gap-2 border-b border-line px-3 py-2" data-toolbar="1" data-template-jumpbar="1">
        <button onClick={onBack} data-template-back-bar="1" title={t('back')} aria-label={t('back')}
          className="flex shrink-0 items-center justify-center gap-1.5 min-w-[40px] min-h-[40px] rounded-lg text-xs text-fg-faint hover:text-fg-2 hover:bg-surface-2">
          <ArrowLeft size={16} /> <span className="max-sm:hidden">{t('back')}</span>
        </button>
        <span className="flex-1" />
        {hasPreview && (
          <button onClick={() => jump(previewRef)} data-template-jump="preview" className={JUMP}>{t('detail.previewTitle')}</button>
        )}
        <button onClick={() => jump(useSectionRef)} data-template-jump="use" className={JUMP}>{t('use.heading')}</button>
      </div>
      <div className="max-lg:flex-1 max-lg:min-h-0 max-lg:overflow-y-auto lg:contents" data-template-scroll="1">
      <div className="lg:w-80 shrink-0 overflow-y-auto border-b lg:border-b-0 lg:border-r border-line p-4 space-y-4">
        <button onClick={onBack} data-template-back="1"
          className="flex items-center gap-1.5 text-xs text-fg-faint hover:text-fg-2 min-h-[40px] max-lg:hidden">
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
        <div ref={useSectionRef} className="border-t border-line pt-3">
          <TemplateUsePanel key={`${card.kind}:${card.id}`} card={card} cards={cards} tableCount={tableCount} lang={lang}
            job={job} follow={follow} onAppApplied={onAppApplied} onPageApplied={onPageApplied} onOpenCard={onOpenCard} />
        </div>
      </div>
      <div ref={previewRef} className={'flex-1 min-w-0 min-h-0 flex flex-col' + (hasPreview ? ' max-lg:h-[70dvh] max-lg:min-h-[320px]' : '')}>
        {hasPreview
          ? <TemplatePreview key={`${card.kind}:${card.id}`} kind={card.kind} id={card.id} lang={lang} />
          : <p className="p-4 text-xs text-fg-faint">{t('detail.noPreview')}</p>}
      </div>
      </div>
    </div>
  );
}
