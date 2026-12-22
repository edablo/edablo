// SPDX-License-Identifier: AGPL-3.0-or-later
// components/HelpPanel.jsx
// The in-panel Help. CircleHelp in the Topbar opens a popover with TWO halves,
// and who gets which is the whole subject of T1747 pt. 1:
//
//   the GUIDE   -- every signed-in role. Reading how the panel works is not a
//                  privilege; a Technician who cannot find out how to filter a
//                  table is a Technician who asks the owner instead.
//   the CHAT    -- owners and designers only, with a per-user daily limit. It
//                  costs money per question, so its audience is the one that
//                  builds the panel (backend: require_ai(current,'help-ask') ->
//                  ai_gate FEATURES['help-ask'] is can_admin_workspace).
//
// ⚠ WHAT WAS WRONG BEFORE, because the shape of the bug explains the shape of
// this file: the button rendered on `editMode` (the designer capability) and the
// backend answered owner-only, so every non-owner designer who clicked it got a
// 403 reading "Owner only" -- a gate that contradicts the control that offers
// it. Meanwhile no other role could reach the guide at all, although
// GET /api/help/article has always been open to any authenticated user. The
// audience is now decided in ONE place per half, and the client's half mirrors
// the server's rather than guessing at it.
import { useState, useRef, useEffect } from 'react';
import { CircleHelp, Send, Loader, X, FileText, Compass } from 'lucide-react';
import { apiPost } from '../api/client';
import useEscapeKey from '../hooks/useEscapeKey';
import SmartPortal from './SmartPortal';
import { MenuItem } from './MenuPrimitives';
import HelpBrowser from './HelpBrowser';
import HelpArticleModal from '../help/HelpArticleModal';
import { useAuth } from '../context/AuthContext';
import { friendlyError } from '../utils/friendlyError';
import { canDesign } from '../utils/roles';
import { mdToHtml, HELP_MD_CSS } from '../help/helpMarkdown';   // T1884: one pipeline

import { Z } from '../constants';   // T1598: the layer scale
import { useTranslation } from 'react-i18next';
const MAX_INPUT_H = 140;
function autosize(el) {
  if (!el) return;
  el.style.height = 'auto';
  el.style.height = Math.min(el.scrollHeight, MAX_INPUT_H) + 'px';
}

export default function HelpPanel() {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const { user } = useAuth();
  // canDesign, NOT canEditInterface: the assistant's audience is a CAPABILITY,
  // not a mode. An owner reading their panel in Live is still entitled to ask --
  // gating on the mode would have reproduced the old bug from the other side,
  // offering nothing to the very people the backend allows.
  const mayAsk = canDesign(user);
  // T1885: the getting-started guide is offered to the audience the tour itself
  // runs for (Layout.jsx: owner, not kiosk -- and kiosk has no Topbar, so no Help).
  // Offering it to a role the tour never mounts for would be a button that does
  // nothing.
  const mayReplayTour = user?.role === 'owner';
  const [tab, setTab]           = useState('guide');
  const [open, setOpen]         = useState(false);
  const [input, setInput]       = useState('');
  const [messages, setMessages] = useState([]); // {role, content, sources?, error?}
  const [loading, setLoading]   = useState(false);
  const [reading, setReading]   = useState(null);   // the source opened from an answer
  const btnRef    = useRef(null);
  const scrollRef = useRef(null);
  const inputRef  = useRef(null);

  function close() { setOpen(false); }

  useEscapeKey(close, open && !reading);   // Escape closes the chapter first

  useEffect(() => { if (open) inputRef.current?.focus(); }, [open]);
  useEffect(() => {
    if (open && scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, loading, open]);
  useEffect(() => { autosize(inputRef.current); }, [input, open]);

  async function send() {
    const q = input.trim();
    if (!q || loading) return;
    const history = messages.filter(m => !m.error).map(m => ({ role: m.role, content: m.content }));
    setMessages(prev => [...prev, { role: 'user', content: q }]);
    setInput('');
    setLoading(true);
    try {
      const d = await apiPost('/api/help/ask', { question: q, history });
      setMessages(prev => [...prev, { role: 'assistant', content: d.answer || '', sources: d.sources || [] }]);
    } catch (e) {
      const msg = friendlyError(e, { owner: mayReplayTour, fallback: 'Something went wrong. Please try again.' });
      setMessages(prev => [...prev, { role: 'assistant', content: '', error: msg }]);
    } finally {
      setLoading(false);
    }
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  }

  return (
    <div className="flex-shrink-0" data-tour="help">
      <button
        ref={btnRef}
        onClick={() => setOpen(o => !o)}
        title={tc('chrome.help')}
        className={'p-1.5 rounded-lg flex items-center justify-center transition-colors ' +
          (open ? 'bg-accent-bg text-accent' : 'text-fg-muted hover:text-fg hover:bg-surface-2')}
      >
        <CircleHelp size={16} />
      </button>

      {open && (
        <SmartPortal anchor={btnRef} onClose={close} placement="bottom-end">
          <style>{HELP_MD_CSS}</style>
          {/* T1882: both caps follow the ROOM SmartPortal measured (--sp-max-*), not
              a fixed 520px -- at 200% zoom a 720px window is 360 CSS px tall and the
              fixed cap ran the list off the screen. */}
          <div className="bg-popover border border-line rounded-xl shadow-menu flex flex-col overflow-hidden"
               data-help-panel="1"
               style={{ width: 'min(384px, var(--sp-max-w, 384px))', maxHeight: 'min(520px, var(--sp-max-h, 520px))', zIndex: Z.panel }}>

            {/* Header */}
            <div className="flex items-center gap-2 px-3 py-2 border-b border-line flex-shrink-0">
              <CircleHelp size={14} className="text-accent" />
              <span className="text-sm font-semibold text-fg">Help</span>
              {/* The tabs appear only when there IS a choice. A reader who can
                  only read the guide should not be shown a switch with one
                  position -- that reads as something withheld. */}
              {mayAsk && (
                <div className="flex items-center gap-1 ml-1">
                  {[['guide', 'Guide'], ['ask', 'Ask']].map(([id, label]) => (
                    <button key={id} onClick={() => setTab(id)} data-help-tab={id}
                      className={'text-xs px-2 py-0.5 rounded-lg transition-colors '
                        + (tab === id ? 'bg-accent text-accent-fg' : 'text-fg-2 hover:bg-surface-2')}>
                      {label}
                    </button>
                  ))}
                </div>
              )}
              <button onClick={close} className="ml-auto text-fg-muted hover:text-fg flex-shrink-0"><X size={14} /></button>
            </div>
            {/* The guide: every role. Rendered instead of the chat, not beside
                it -- the popover is small, and two scrollers in it compete. */}
            {(!mayAsk || tab === 'guide') && <HelpBrowser />}
            {mayReplayTour && (!mayAsk || tab === 'guide') && (
              <div className="border-t border-line py-1 flex-shrink-0">
                <MenuItem icon={Compass} data-help-tour="1"
                  onClick={() => { close(); import('./PanelTour').then(({ replayTour }) => replayTour()); }}>
                  Show getting started guide
                </MenuItem>
              </div>
            )}
            {mayAsk && tab === 'ask' && (<>

            {/* Messages */}
            <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto px-3 py-2.5 space-y-3" style={{ minHeight: 120 }}>
              {messages.length === 0 && !loading && (
                <div className="text-sm text-fg-muted py-6 text-center">
                  Ask how to do something in the panel.
                  <div className="text-xs mt-1">e.g. How do I filter a table? or How do I publish changes?</div>
                </div>
              )}
              {messages.map((m, i) => (
                m.role === 'user' ? (
                  <div key={i} className="flex justify-end">
                    <div className="bg-accent text-accent-fg rounded-xl rounded-br-lg px-3 py-1.5 text-sm whitespace-pre-wrap" style={{ maxWidth: '85%' }}>{m.content}</div>
                  </div>
                ) : (
                  <div key={i} className="flex flex-col gap-1.5">
                    {m.error ? (
                      <div className="bg-surface-2 rounded-xl rounded-bl-lg px-3 py-2 text-sm" style={{ maxWidth: '92%' }}>
                        <span className="text-red-500">{m.error}</span>
                      </div>
                    ) : (
                      <div className="help-md bg-surface-2 text-fg rounded-xl rounded-bl-lg px-3 py-2 text-sm"
                           style={{ maxWidth: '92%' }}
                           dangerouslySetInnerHTML={{ __html: mdToHtml(m.content) }} />
                    )}
                    {m.sources && m.sources.length > 0 && (
                      <div className="flex flex-wrap gap-1 pl-0.5">
                        {m.sources.map(s => (
                          <button key={s.path + '#' + s.anchor} onClick={() => setReading(s)} data-help-source={s.path}
                            title={s.section ? s.title + ' > ' + s.section : s.title}
                            className="inline-flex items-center gap-1 text-xs text-fg-muted hover:text-fg bg-canvas border border-line rounded-lg px-1.5 py-0.5 max-w-full">
                            <FileText size={12} className="flex-shrink-0" />
                            <span className="truncate">{s.section ? s.title + ' > ' + s.section : s.title}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )
              ))}
              {loading && (
                <div className="flex items-center gap-2 text-sm text-fg-muted">
                  <Loader size={14} className="animate-spin" /> Thinking...
                </div>
              )}
            </div>

            {/* Input */}
            <div className="flex items-end gap-1.5 p-2 border-t border-line flex-shrink-0">
              <textarea
                ref={inputRef}
                value={input}
                rows={1}
                onChange={e => setInput(e.target.value)}
                onKeyDown={onKeyDown}
                placeholder="Ask the Help..."
                className="flex-1 resize-none text-sm outline-none bg-surface border border-line focus:border-accent rounded-lg px-2.5 py-1.5 text-fg placeholder-fg-muted"
                style={{ maxHeight: MAX_INPUT_H, overflowY: 'auto' }}
              />
              <button onClick={send} disabled={!input.trim() || loading} title="Send"
                className={'p-2 rounded-lg flex-shrink-0 transition-colors ' +
                  (input.trim() && !loading ? 'bg-accent text-accent-fg hover:bg-accent-strong' : 'bg-surface-2 text-fg-faint cursor-default')}>
                <Send size={14} />
              </button>
            </div>
            </>)}
            {reading && (
              <HelpArticleModal path={reading.path} anchor={reading.anchor} title={reading.title}
                onClose={() => setReading(null)} />
            )}
          </div>
        </SmartPortal>
      )}
    </div>
  );
}
