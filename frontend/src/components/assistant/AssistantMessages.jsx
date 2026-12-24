// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/AssistantMessages.jsx -- T2108: the conversation body.
// Markdown goes through the Help chat's pipeline (marked + DOMPurify, T1884) --
// one renderer for model text in the panel, not a second one.
import { Loader, Paperclip } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { mdToHtml } from '../../help/helpMarkdown';
import useOpenRecordLink from './useOpenRecordLink';
import ProposalCard from './ProposalCard';
import DataProposalCard from './DataProposalCard';
import DownloadCard from './DownloadCard';
import PublicLinkCard from './PublicLinkCard';
import RecordActionCard from './RecordActionCard';
import { progressLabel } from './assistantState';

// T2150 (Ś-12): the intro and the example prompts are translated at render time.
const EXAMPLE_KEYS = {
  design: ['empty.design.example1', 'empty.design.example2', 'empty.design.example3'],
  ask: ['empty.ask.example1', 'empty.ask.example2', 'empty.ask.example3'],
};

export function EmptyState({ onPick, disabled, mode = 'design' }) {
  const { t } = useTranslation('assistant');
  const m = EXAMPLE_KEYS[mode] ? mode : 'design';
  return (
    <div className="text-sm text-fg-muted py-4 flex flex-col gap-3" data-assistant-empty={mode}>
      <div>{t(m === 'ask' ? 'empty.ask.intro' : 'empty.design.intro')}</div>
      <div className="flex flex-col gap-1.5">
        {EXAMPLE_KEYS[m].map(k => t(k)).map(x => (
          <button key={x} disabled={disabled} onClick={() => onPick(x)} data-tap="1"
            className="text-left text-xs text-fg-2 border border-line rounded-lg px-2.5 py-1.5 hover:bg-surface-2 disabled:opacity-50">
            {x}
          </button>
        ))}
      </div>
    </div>
  );
}

function AssistantBubble({ m, onNavigate }) {
  const { t } = useTranslation('assistant');
  const openLink = useOpenRecordLink();
  const thinking = m.streaming && !m.text && !m.tool;
  // T2134: a record link opens the record card here instead of leaving the page.
  const onClick = (e) => {
    const a = e.target.closest?.('a');
    if (!a || !openLink(a.getAttribute('href'))) return;
    e.preventDefault();
    onNavigate?.();
  };
  return (
    <div className="flex flex-col gap-1.5" data-assistant-msg="assistant">
      {m.text && (
        <div className="help-md bg-surface-2 text-fg rounded-xl rounded-bl-lg px-3 py-2 text-sm break-words"
             style={{ maxWidth: '92%' }} onClick={onClick}
             dangerouslySetInnerHTML={{ __html: mdToHtml(m.text) }} />
      )}
      {/* T2135: a record change is confirmed in the chat; structure goes to the review screen. */}
      {(m.proposals || []).map(p => (p.kind === 'data'
        ? <DataProposalCard key={p.id} proposal={p} onNavigate={onNavigate} />
        : <ProposalCard key={p.id} proposal={p} onNavigate={onNavigate} />))}
      {/* T2579: a button of a record; the person presses it. */}
      {(m.buttons || []).map(b => <RecordActionCard key={b.id} shown={b} onNavigate={onNavigate} />)}
      {/* T2580: a file; made when the person presses it. */}
      {(m.downloads || []).map(d => <DownloadCard key={d.id} shown={d} onNavigate={onNavigate} />)}
      {/* T2580: the settings of a public link; the person creates it. */}
      {(m.links || []).map(k => <PublicLinkCard key={k.id} shown={k} onNavigate={onNavigate} />)}
      {m.streaming && (m.tool || thinking) && (
        <div className="flex items-center gap-2 text-xs text-fg-muted">
          <Loader size={12} className="animate-spin" /> {progressLabel(m)}
        </div>
      )}
      {m.error && (
        <div data-assistant-error="1" className="bg-surface-2 rounded-xl rounded-bl-lg px-3 py-2 text-sm text-danger" style={{ maxWidth: '92%' }}>
          {m.error}
        </div>
      )}
      {m.stopped && <div className="text-xs text-fg-muted">{t('refusal.stopped')}</div>}
    </div>
  );
}

export default function AssistantMessages({ messages, onNavigate }) {
  return messages.map((m, i) => (
    m.role === 'user' ? (
      <div key={i} className="flex justify-end" data-assistant-msg="user">
        <div className="bg-accent text-accent-fg rounded-xl rounded-br-lg px-3 py-1.5 text-sm whitespace-pre-wrap break-words" style={{ maxWidth: '85%' }}>
          {m.text}
          {(m.files || []).map((f, j) => (
            <div key={j} data-assistant-msg-file="1" className="flex items-center gap-1 text-xs"><Paperclip size={12} className="flex-shrink-0" />{f}</div>
          ))}
        </div>
      </div>
    ) : <AssistantBubble key={i} m={m} onNavigate={onNavigate} />
  ));
}
