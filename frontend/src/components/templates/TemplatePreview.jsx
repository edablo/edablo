// SPDX-License-Identifier: AGPL-3.0-or-later
// components/templates/TemplatePreview.jsx — T2294: the LIVE preview.
//
// Decision 2 of the ticket: not a screenshot. The real page widgets -- the same
// SectionedCanvas and registry every page uses, through ProposalPagePreview,
// which is read-only by construction (no page editor, no autosave) -- drawn on
// sample data that travels with the template and stays in the browser.
//
// THE DATA NEVER TOUCHES THE TENANT. The server renders the template on fake
// table ids; setPreviewData registers the sample rows under them, and the API
// client answers every request for those ids from memory (api/previewData.js).
// The dataset is registered BEFORE the first widget mounts and cleared when the
// preview goes away, so there is no moment in which a widget could ask the
// server about a table that does not exist.
//
// `pageId` is null on purpose: with no page id the widgets open no SSE stream
// (usePageSSE returns early) -- there is nothing on the server to subscribe to.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { getTemplatePreview } from '../../api/system';
import { setPreviewData, clearPreviewData } from '../../api/previewData';
import ProposalPagePreview from '../ProposalPagePreview';
import WidgetErrorBoundary from '../WidgetErrorBoundary';

export default function TemplatePreview({ kind, id, lang }) {
  const { t } = useTranslation('templates');
  const [data, setData] = useState(null);       // null = loading, false = failed
  const [page, setPage] = useState(0);

  useEffect(() => {
    let live = true;
    setData(null); setPage(0);
    getTemplatePreview(kind, id, lang)
      .then(res => { if (!live) return; setPreviewData(res); setData(res); })
      .catch(() => { if (live) setData(false); });
    return () => { live = false; clearPreviewData(); };
  }, [kind, id, lang]);

  if (data === null) {
    return (
      <div className="flex items-center gap-2 text-xs text-fg-faint p-6 justify-center">
        <Loader2 size={14} className="animate-spin" /> {t('detail.previewLoading')}
      </div>
    );
  }
  if (data === false) return <p className="p-6 text-xs text-danger text-center">{t('detail.previewFailed')}</p>;
  const pages = data.pages || [];
  const current = pages[Math.min(page, pages.length - 1)];
  return (
    <div className="flex flex-1 min-h-0 flex-col" data-template-preview={`${kind}:${id}`}>
      <div className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-2" data-toolbar="1">
        {/* two groups: when both do not fit on one line the page buttons go below, the note is never squeezed */}
        <div className="flex flex-auto min-w-0 items-baseline gap-2" data-preview-note="1">
          <span className="shrink-0 text-xs font-medium text-fg">{t('detail.previewTitle')}</span>
          <span className="min-w-0 text-2xs text-fg-faint">{t('detail.previewNote')}</span>
        </div>
        {pages.length > 1 && (
          <div className="flex flex-wrap items-center gap-2">
            {pages.map((p, i) => (
              <button key={i} onClick={() => setPage(i)} aria-pressed={i === page} data-preview-page={i}
                className={'rounded-lg border px-2.5 py-1 text-xs ' + (i === page
                  ? 'border-accent text-accent-strong' : 'border-line text-fg-2 hover:border-accent')}>
                {p.label}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="flex-1 min-h-0 overflow-auto bg-canvas p-3" data-preview-canvas="1">
        {current && (
          <WidgetErrorBoundary key={page} variant="panel" widgetType="template_preview" widgetId={`${id}:${page}`}>
            <ProposalPagePreview key={page} pageId={null} config={current.pageConfig} />
          </WidgetErrorBoundary>
        )}
      </div>
    </div>
  );
}
