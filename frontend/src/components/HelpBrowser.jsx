// SPDX-License-Identifier: AGPL-3.0-or-later
// components/HelpBrowser.jsx — T1747 pt. 1: the guide, for everybody.
//
// WHO THIS IS FOR, and why that is the whole point. The "?" used to render on
// the `designer` capability and its only content was the AI assistant, which the
// backend gated to owners -- so a non-owner designer saw the button and got a
// 403 reading "Owner only", and a Technician saw no help at all. The maintainer's
// decision (2026-09-19): READING the guide is for every role; the ASSISTANT,
// which costs money per question, stays with owners and designers.
//
// So this component is the half that everyone gets: the index, a search, and the
// article. It asks GET /api/help/index and opens GET /api/help/article through
// the existing HelpArticleModal -- the same article the inline "Read more" links
// open, because two renderers for one article is two places for it to look
// different.
//
// THE SEARCH GOES THROUGH THE SERVER, over article BODIES. Filtering titles in
// the client would have been fewer lines and would answer "did you already know
// what this article is called" -- which is the one thing a reader who needs help
// does not know. The server returns the matching line as the excerpt, so the
// list says why each hit is a hit.
import { useEffect, useState } from 'react';
import { Search, FileText, Loader, ChevronLeft } from 'lucide-react';
import { apiGet } from '../api/client';
import HelpArticleModal from '../help/HelpArticleModal';

export default function HelpBrowser() {
  const [q, setQ] = useState('');
  const [articles, setArticles] = useState(null);   // null = loading
  const [open, setOpen] = useState(null);   // { path, title } of the article being read
  const [error, setError] = useState('');

  useEffect(() => {
    let alive = true;
    const t = setTimeout(() => {
      setError('');
      apiGet('/api/help/index' + (q.trim() ? '?q=' + encodeURIComponent(q.trim()) : ''))
        .then(d => { if (alive) setArticles(d?.articles || []); })
        // A guide that cannot be listed says so: an empty list would read as
        // "there is no help", which is a different and more discouraging fact.
        .catch(() => { if (alive) { setArticles([]); setError('The guide could not be loaded.'); } });
    }, q ? 250 : 0);   // debounce typing, but the first paint is immediate
    return () => { alive = false; clearTimeout(t); };
  }, [q]);

  // The parts of the manual in the order the server sends them (its table of contents).
  const bySection = new Map();
  for (const a of articles || []) {
    const part = a.section || 'Other';
    if (!bySection.has(part)) bySection.set(part, []);
    bySection.get(part).push(a);
  }

  // T1882: `flex-1 min-h-0`, NOT `h-full`. The popover has only a max-height, so a
  // percentage height resolved to auto, the list grew to its content and the inner
  // overflow-y-auto never engaged -- the list ran out of the panel instead of scrolling.
  if (open) {
    return (
      <div className="flex flex-col flex-1 min-h-0">
        <button onClick={() => setOpen(null)}
          className="flex items-center gap-1 px-3 py-1.5 text-xs text-fg-2 hover:text-fg border-b border-line flex-shrink-0">
          <ChevronLeft size={12} /> All articles
        </button>
        <div className="flex-1 overflow-hidden">
          <HelpArticleModal path={open.path} title={open.title} onClose={() => setOpen(null)} />
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col flex-1 min-h-0" data-help-browser="1">
      <div className="flex items-center gap-1.5 px-2.5 py-2 border-b border-line flex-shrink-0">
        <Search size={14} className="text-fg-muted flex-shrink-0" />
        <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search the guide…"
          className="flex-1 text-sm outline-none bg-transparent text-fg placeholder-fg-muted" />
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto px-2 py-2" data-help-list="1">
        {articles === null && (
          <div className="flex items-center gap-2 text-xs text-fg-muted py-6 justify-center">
            <Loader size={12} className="animate-spin" /> Loading the guide…
          </div>
        )}
        {error && <p className="text-xs text-danger py-4 text-center">{error}</p>}
        {articles !== null && !error && articles.length === 0 && (
          <p className="text-xs text-fg-muted py-6 text-center">
            {q.trim() ? `Nothing in the guide matches “${q.trim()}”.` : 'The guide is empty.'}
          </p>
        )}
        {[...bySection].map(([sec, list]) => (
          <div key={sec} className="mb-3">
            <div className="text-2xs uppercase tracking-wide text-fg-faint px-1 mb-1">{sec}</div>
            {list.map(a => (
              <button key={a.path} onClick={() => setOpen({ path: a.path, title: a.title })} data-help-article={a.path}
                className="w-full text-left rounded-lg px-2 py-1.5 hover:bg-surface-2">
                <div className="flex items-center gap-1.5 text-sm text-fg">
                  <FileText size={12} className="text-fg-muted flex-shrink-0" />
                  <span className="truncate">{a.title}</span>
                </div>
                {a.excerpt && <div className="text-xs text-fg-muted line-clamp-2 pl-[18px]">{a.excerpt}</div>}
              </button>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}
