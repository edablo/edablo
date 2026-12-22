// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ProposalBeforeAfter.jsx -- T2248: the page a proposal writes, AFTER and BEFORE.
//
// ProposalPagePreview draws what the page WILL look like. On its own that shows a
// whole page and leaves the reviewer to find the difference. Here the same preview
// gets (a) the parts the proposal adds or changes outlined, from the `marks` the
// server computed when the proposal was made (backend/proposal_describe.py), and
// (b) a second tab with the page as it is NOW in the draft, the removed parts
// outlined there. Both tabs are the read-only preview: looking writes nothing.
//
// "Before" is the CURRENT draft, so it is offered only while the proposal waits
// (`compare`): once applied, the draft IS the proposal and there is no before to show.
import { useEffect, useMemo, useState } from 'react';
import { apiGet } from '../api/client';
import ProposalPagePreview from './ProposalPagePreview';

const TONES = {
  added: 'var(--success, #16a34a)',
  changed: 'var(--accent)',
  removed: 'var(--danger, #dc2626)',
};
const WORDS = { added: 'added', changed: 'changed', removed: 'removed' };

const esc = (id) => (typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(String(id)) : String(id).replace(/[^\w-]/g, ''));

// One <style> per preview: an outline on the sections and widgets the server
// named (T2260: widget ids too -- `marks` of a changed section carry the ids of
// the parts it gains / loses, and InterfaceCanvas puts data-widget-id on every
// widget). Scoped to this preview's own wrapper, so two previews on one page do
// not paint each other. A widget's outline sits INSIDE its box (negative
// offset): the widget wrapper clips what overflows it.
function outlineCss(scope, marks, kinds) {
  return kinds.flatMap(k => (marks?.[k] || []).flatMap(id => [
    `[data-proposal-diff="${scope}"] [data-section-id="${esc(id)}"]{outline:2px solid ${TONES[k]};outline-offset:2px}`,
    `[data-proposal-diff="${scope}"] [data-widget-id="${esc(id)}"]:not([data-section-id]){outline:2px solid ${TONES[k]};outline-offset:-2px;border-radius:6px}`,
  ])).join('\n');
}

function Legend({ marks, kinds }) {
  const shown = kinds.filter(k => (marks?.[k] || []).length);
  if (!shown.length) return null;
  return (
    <span className="flex items-center gap-3 text-2xs text-fg-muted" data-proposal-legend>
      {shown.map(k => (
        <span key={k} className="inline-flex items-center gap-1">
          <span aria-hidden="true" className="rounded-full" style={{ width: 10, height: 10, border: `2px solid ${TONES[k]}` }} />
          {WORDS[k]}
        </span>
      ))}
    </span>
  );
}

// The After / Before frame both previews share (page: below; record card:
// ProposalCardBeforeAfter). `before` = undefined not asked yet, null = nothing
// stored yet (everything is new), else the current config. `render(config, tab)`
// draws one state; the frame owns the tabs, the legend and the outlines.
export function DiffFrame({ scope, marks = null, compare = false, before, missingText, render }) {
  const [tab, setTab] = useState('after');
  const kinds = tab === 'after' ? ['added', 'changed'] : ['removed', 'changed'];
  const css = useMemo(() => outlineCss(esc(scope), marks, kinds), [scope, marks, tab]);   // eslint-disable-line react-hooks/exhaustive-deps
  const hasBefore = compare && !!before;
  const shownTab = tab === 'before' && hasBefore ? 'before' : 'after';

  return (
    <div data-proposal-diff={esc(scope)} data-proposal-diff-tab={shownTab} className="min-w-0">
      <div className="flex items-center gap-2 flex-wrap mb-2">
        {hasBefore && (
          <div className="flex items-center gap-1" role="tablist">
            {[['after', 'After (proposed)'], ['before', 'Before (current draft)']].map(([id, label]) => (
              <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => setTab(id)}
                className="text-xs px-2.5 py-1 rounded-lg"
                style={{
                  border: '1px solid var(--line, #e5e7eb)',
                  borderBottom: tab === id ? '2px solid var(--accent)' : '1px solid var(--line, #e5e7eb)',
                  fontWeight: tab === id ? 600 : 400,
                  color: tab === id ? 'var(--fg)' : 'var(--fg-muted)',
                  background: 'transparent',
                }}>
                {label}
              </button>
            ))}
          </div>
        )}
        <Legend marks={marks} kinds={kinds} />
        {compare && before === null && <span className="text-2xs text-fg-muted">{missingText}</span>}
      </div>
      {css && <style>{css}</style>}
      <div className="rounded-lg overflow-hidden min-w-0" style={{ border: '1px solid var(--line, #e5e7eb)' }}>
        {render(shownTab === 'before' ? before : null, shownTab)}
      </div>
    </div>
  );
}

export default function ProposalBeforeAfter({ pageId, config, marks = null, compare = false }) {
  const [before, setBefore] = useState(undefined);   // undefined = not asked, null = no such page yet
  useEffect(() => {
    if (!compare || !pageId) { setBefore(undefined); return undefined; }
    let off = false;
    apiGet(`/api/page-config/${encodeURIComponent(pageId)}?draft=1`)
      .then(c => { if (!off) setBefore(c && !c._missing && Array.isArray(c.views) ? c : null); })
      .catch(() => { if (!off) setBefore(null); });
    return () => { off = true; };
  }, [compare, pageId]);

  return (
    <DiffFrame scope={`${pageId}`} marks={marks} compare={compare} before={before}
      missingText="This page does not exist yet — everything on it is new."
      render={(shown, tab) => <ProposalPagePreview key={tab} pageId={pageId} config={shown || config} />} />
  );
}
