// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/HelpArticleModal.jsx
// T1112 S6b: the long form. A tooltip answers "what does this do"; the article
// answers "how do I actually work with it". Opened from the Read more link on
// any registry entry that carries a `kb` path.
//
// The article is a chapter of the user manual (T2380). Links between chapters open
// here as well; `anchor` scrolls to one heading, for a source of a Help answer.
//
// Read-only by construction: it fetches GET /api/help/article and renders it.
// There is no edit path and no AI call here.
import { useState, useEffect, useRef } from 'react';
import { X, Loader, FileText, ExternalLink } from 'lucide-react';
import { apiGet } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';
import { manualToHtml, stripLeadingH1, headingAnchor, HELP_MD_CSS } from './helpMarkdown';   // T1884: shared with HelpPanel
import { helpLink, docsHref } from './helpLink';   // T2491
import { useTranslation } from 'react-i18next';

/** `title` is optional: the guide list passes the one it already shows; a "Read
 *  more" link does not have it, and then the server's answer supplies it. The
 *  header is the TITLE, never the file path (T1884, tester #7) -- the path is
 *  kept as a tooltip for whoever maintains the KB. */
export default function HelpArticleModal({ path: firstPath, anchor: firstAnchor = '', title: knownTitle, onClose }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const [at, setAt] = useState({ path: firstPath, anchor: firstAnchor });
  const { path, anchor } = at;
  const [state, setState] = useState({ loading: true, html: '', error: '', title: '', url: '' });
  const bodyRef = useRef(null);
  useEscapeKey(onClose);

  useEffect(() => {
    let alive = true;
    setState({ loading: true, html: '', error: '', title: '', url: '' });
    apiGet(`/api/help/article?path=${encodeURIComponent(path)}`)
      .then(d => { if (alive) setState({ loading: false, html: manualToHtml(stripLeadingH1(d?.content)), error: '', title: d?.title || '', url: d?.url || '' }); })
      .catch(() => {
        // A missing article is a broken registry link, not a user error. Say so
        // plainly rather than showing an empty panel that reads as a slow load.
        if (alive) setState({ loading: false, html: '', error: 'This help article could not be loaded.', title: '', url: '' });
      });
    return () => { alive = false; };
  }, [path]);

  useEffect(() => {
    const body = bodyRef.current;
    if (!body || state.loading) return;
    const heading = anchor && [...body.querySelectorAll('h2,h3,h4')].find(h => headingAnchor(h.textContent) === anchor);
    if (heading) heading.scrollIntoView({ block: 'start' });
    else body.scrollTop = 0;
  }, [state.loading, anchor, path]);

  // A link to another chapter ("views/table.md#freeze") opens in this window. Any other
  // link leaves the panel, so it gets its own tab.
  const docsUrl = docsHref(state.url, anchor);
  function onBodyClick(e) {
    const href = e.target.closest?.('a')?.getAttribute('href');
    if (!href) return;
    e.preventDefault();
    const to = helpLink(href);
    if (to?.url) window.open(to.url, '_blank', 'noopener,noreferrer');
    else if (to) setAt({ path: to.path || path, anchor: to.anchor });
  }

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center bg-backdrop p-4"
      onClick={onClose}
    >
      <div
        className="bg-surface border border-line rounded-xl shadow-menu w-full max-w-2xl max-h-[80vh] flex flex-col"
        onClick={e => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label="Help article"
      >
        <div className="flex items-center gap-2 px-4 py-3 border-b border-line shrink-0">
          <FileText size={14} className="text-fg-faint shrink-0" />
          <span className="text-sm font-semibold text-fg truncate flex-1" title={path} data-help-article-title="1">
            {state.title || knownTitle || tc('chrome.help')}
          </span>
          {docsUrl && (
            <a href={docsUrl} target="_blank" rel="noopener noreferrer"
              title="Open in the documentation" className="text-fg-faint hover:text-fg-2">
              <ExternalLink size={14} />
            </a>
          )}
          <button onClick={onClose} aria-label="Close" className="text-fg-faint hover:text-fg-2">
            <X size={16} />
          </button>
        </div>
        <style>{HELP_MD_CSS}</style>
        <div ref={bodyRef} className="overflow-y-auto px-5 py-4" onClick={onBodyClick}>
          {state.loading && (
            <div className="flex items-center gap-2 text-xs text-fg-faint py-6">
              <Loader size={14} className="animate-spin" /> Loading…
            </div>
          )}
          {state.error && <p className="text-xs text-fg-faint py-6">{state.error}</p>}
          {!state.loading && !state.error && (
            <div className="help-article text-sm text-fg-2 leading-relaxed"
                 dangerouslySetInnerHTML={{ __html: state.html }} />
          )}
        </div>
      </div>
    </div>
  );
}
