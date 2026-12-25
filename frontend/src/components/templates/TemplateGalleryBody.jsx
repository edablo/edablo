// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplateGalleryBody.jsx — T2294: the gallery's window.
//
// Split from TemplateGallery.jsx (the always-mounted host) so that everything
// the gallery needs -- the cards, the mapping form, the live preview and the
// page engine behind it -- is loaded when somebody opens the gallery, not with
// every page for every user.
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { X, Loader2, LayoutTemplate } from 'lucide-react';
import useEscapeKey from '../../hooks/useEscapeKey';
import { usePreview } from '../../context/PreviewContext';
import { showToast } from '../../utils/toast';
import { getTemplateGallery } from '../../api/system';
import { getBrTables } from '../../api/baserow';
import { setInterfaceMode } from '../../state/interfaceView';
import TemplateCard from './TemplateCard';
import TemplateDetail from './TemplateDetail';
import SampleDataBanner from './SampleDataBanner';
import JobProgress from './JobProgress';
import useTemplateJob from './useTemplateJob';
import { galleryCards, galleryCategories, filterCards } from './templateGalleryModel';

const CHIP = 'rounded-lg border px-2.5 py-1 text-xs min-h-[40px] ';
const chipCls = (on) => CHIP + (on ? 'border-accent text-accent-strong' : 'border-line text-fg-2 hover:border-accent');

function Filters({ kind, setKind, category, setCategory, categories }) {
  const { t } = useTranslation('templates');
  return (
    <div className="flex flex-wrap items-center gap-2" data-toolbar="1">
      {['all', 'app', 'page'].map(k => (
        <button key={k} onClick={() => setKind(k)} data-gallery-kind={k} aria-pressed={kind === k}
          className={chipCls(kind === k)}>{t(`filter.${k}`)}</button>
      ))}
      <span className="mx-1 h-4 w-px bg-line" />
      <button onClick={() => setCategory('')} data-gallery-category="" aria-pressed={!category}
        className={chipCls(!category)}>{t('filter.anyCategory')}</button>
      {categories.map(c => (
        <button key={c} onClick={() => setCategory(c)} data-gallery-category={c} aria-pressed={category === c}
          className={chipCls(category === c)}>{t(`category.${c}`, { defaultValue: c })}</button>
      ))}
    </div>
  );
}

export default function TemplateGalleryBody({ onClose }) {
  const { t, i18n } = useTranslation('templates');
  const { setPreviewMode } = usePreview() ?? {};
  const lang = (i18n.resolvedLanguage || i18n.language || 'en').slice(0, 2);
  const [gallery, setGallery] = useState(null);       // null = loading, false = failed
  const [tableCount, setTableCount] = useState(null); // null = unknown
  const [kind, setKind] = useState('all');
  const [category, setCategory] = useState('');
  const [open, setOpen] = useState(null);             // the opened card
  useEscapeKey(onClose);

  const load = useCallback(() => {
    getTemplateGallery(lang).then(setGallery).catch(() => setGallery(false));
  }, [lang]);
  useEffect(() => {
    load();
    getBrTables().then(r => setTableCount((r?.tables || []).length)).catch(() => setTableCount(null));
  }, [load]);

  // T2593: work started earlier (by a window closed since, or by a colleague) is shown on.
  const { job, follow } = useTemplateJob({ attach: true, onAttachedEnd: (last) => {
    load();
    showToast(last.ok ? t('job.done') : `${t('failed.title')}. ${last.message || ''}`, last.ok ? 'success' : 'error');
  } });

  const cards = useMemo(() => galleryCards(gallery || {}), [gallery]);
  const categories = useMemo(() => galleryCategories(cards), [cards]);
  const shown = useMemo(() => filterCards(cards, { kind, category }), [cards, kind, category]);

  // After an apply the pages are in the DRAFT menu (decision 7), so the reader
  // is taken to the first one in Designer -- with a full navigation, because
  // the menu, the mode and the page all have to be read again together.
  const goToPage = (pageId) => {
    setInterfaceMode('design'); setPreviewMode?.(false);
    window.dispatchEvent(new CustomEvent('edablo:menu-changed'));
    window.location.assign(`/panel/${encodeURIComponent(pageId)}`);
  };
  const onAppApplied = (res) => {
    showToast(t('done.app', { name: open?.label || '', tables: Object.keys(res.tables || {}).length,
      pages: (res.pages || []).length }), 'success');
    goToPage(res.pages[0]);
  };
  const onPageApplied = (res) => {
    showToast(t(res.menu?.created ? 'done.pageNew' : 'done.page',
      { name: res.label, section: res.menu?.sectionLabel || '' }), 'success');
    goToPage(res.pageId);
  };

  return (
    <div className="fixed inset-0 z-modal flex items-stretch justify-center p-3 sm:p-6 bg-backdrop"
      onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }} data-template-gallery="1">
      <div className="bg-popover rounded-2xl shadow-modal w-full max-w-overlay flex flex-col min-h-0 overflow-hidden"
        style={{ maxWidth: 'min(1280px, var(--overlay-max-w))' }}>
        <div className="flex items-center gap-3 px-5 py-3.5 border-b border-line" data-toolbar="1">
          <LayoutTemplate size={16} className="text-accent" />
          <div className="flex-1 min-w-0">
            <h2 className="text-sm font-semibold text-fg">{t('title')}</h2>
            <p className="text-2xs text-fg-faint truncate">{t('subtitle')}</p>
          </div>
          <button onClick={onClose} title={t('close')} data-gallery-close="1"
            className="flex items-center justify-center w-10 h-10 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2">
            <X size={16} />
          </button>
        </div>

        {gallery === null && (
          <div className="flex items-center gap-2 text-xs text-fg-faint py-10 justify-center">
            <Loader2 size={14} className="animate-spin" /> {t('loading')}
          </div>
        )}
        {gallery === false && <p className="text-xs text-danger py-10 text-center">{t('loadFailed')}</p>}

        {gallery && !open && (
          <div className="flex-1 min-h-0 overflow-y-auto px-5 py-4 space-y-4">
            <JobProgress job={job} />
            <SampleDataBanner items={gallery.sampleData || []} onChanged={load} />
            <Filters kind={kind} setKind={setKind} category={category} setCategory={setCategory} categories={categories} />
            {shown.length === 0 && <p className="text-xs text-fg-faint py-6 text-center">{t('empty')}</p>}
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" data-gallery-grid="1">
              {shown.map(c => <TemplateCard key={`${c.kind}:${c.id}`} card={c} onOpen={setOpen} />)}
            </div>
          </div>
        )}

        {gallery && open && (
          <TemplateDetail card={open} cards={cards} tableCount={tableCount} lang={lang}
            onBack={() => setOpen(null)} onOpenCard={setOpen}
            job={job} follow={follow} onAppApplied={onAppApplied} onPageApplied={onPageApplied} />
        )}
      </div>
    </div>
  );
}
