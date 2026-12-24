// SPDX-License-Identifier: AGPL-3.0-or-later
// components/assistant/AssistantPanel.jsx -- T2108 (AI Builder G3): the side
// chat behind the "Help me build" icon. Mounted once, in Layout.
//
// The engine is T2107's (streamed chat over the shared AI Builder tools, history
// per tenant+user, daily limits); this file is only the window onto it. What it
// must never do is change anything itself: a proposal is a card with a link to
// the T2073 review screen, and Apply lives there.
//
// LAYOUT: a fixed column under the Topbar on the right, `min(420px, 100vw)`
// wide -- an overlay rather than a push, so no page layout has to make room for
// it, and on a phone it simply becomes the full width (no horizontal scroll).
// The Topbar stays clickable, so the same icon closes it.
//
// MODES (T2134): Ask (data) and Designer (structure) in one panel. The switch in
// the header shows only when the server offers both (/status `modes`); each mode
// keeps its own conversation and history, and the counter shows the budget BOTH
// modes spend (the tenant's monthly AI credits) next to today's count.
// No click-outside close, on purpose: this is a side panel the user works NEXT
// to (reads a page, then asks), not a popover; Escape and the icon close it.
import { useTranslation } from 'react-i18next';
import i18next from 'i18next';
import { useAuth } from '../../context/AuthContext';
import { isRealOwner } from '../../utils/roles';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Sparkles, X, Plus, History, Send, Square, ArrowLeft, ClipboardCheck, Paperclip } from 'lucide-react';
import { usePendingProposals } from '../../state/aiProposalPending';
import useEscapeKey from '../../hooks/useEscapeKey';
import useNarrowViewport from '../../hooks/useNarrowViewport';
import { Z } from '../../constants';
import { HELP_MD_CSS } from '../../help/helpMarkdown';
import { streamChat, getThread } from '../../api/assistant';
import { useAssistantAudience } from './AssistantButton';
import useAssistantStatus, { refreshAssistantStatus, patchAssistantUsage, blockedReason } from './useAssistantStatus';
import {
  useAssistantOpen, setAssistantOpen, rememberThread, rememberedThread, refusalText, BLOCKING,
  useAssistantMode, setAssistantMode, pickMode, modeLabel,
} from './assistantState';
import { startTurn, applyEvent, endTurn, fromThread } from './chatEvents';
import AssistantMessages, { EmptyState } from './AssistantMessages';
import ThreadList from './ThreadList';
import useChatFiles, { MAX_CHAT_FILES } from './useChatFiles';   // T2578
import ChatFileChips from './ChatFileChips';
import { clipboardFilesWithTimestamp } from '../../utils/clipboardFiles';
import { readPanelW, savePanelW, clampPanelW, touchAssistantActivity, assistantIdleExpired, suggestNewTopic } from './assistantState';

const MAX_INPUT_H = 160;

function UsageLine({ status }) {
  const { t } = useTranslation('assistant');
  if (!status || status.used == null) return null;
  // T2107 `counts`: which measure the limit is -- the assistant's own messages, or
  // every AI request of this person (Workspace > AI "per user"). Two different
  // numbers must not share one label, or the counter jumps when a limit is set.
  const allAi = status.counts === 'all_ai';
  const txt = status.limit != null
    ? (allAi ? t('usage.allAiOfLimit', { used: status.used, limit: status.limit })
             : t('usage.messagesOfLimit', { used: status.used, limit: status.limit }))
    : t('usage.messages', { count: status.used });
  const full = status.limit != null && status.used >= status.limit;
  // T2134: the ONE monthly budget every AI feature of the workspace spends (T2109).
  const b = status.budget;
  // T2339: a self-hosted install has a dollar cap from .env, not plan credits.
  const month = b && b.limit != null ? t(b.unit === 'usd' ? 'usage.spendMonth' : 'usage.creditsMonth', { pct: b.pct }) : '';
  return (<>
    <span data-assistant-usage="1" className={'text-xs ' + (full ? 'text-danger' : 'text-fg-muted')}>{txt}</span>
    {month && <span data-assistant-budget="1" className={'ml-auto text-xs ' + (b.pct >= 100 ? 'text-danger' : 'text-fg-muted')}
      title={t('usage.creditsTip')}>{month}</span>}
  </>);
}

// T2166: the Topbar badge counts proposals waiting for review (T2150), but the icon
// opens THIS panel -- which said nothing about them, so the count had no door on a
// phone (no tooltip, sidebar collapsed). One bar, both modes and both views, gone at 0.
function PendingBar({ onGo }) {
  const { t } = useTranslation('assistant');
  const n = usePendingProposals();
  if (!n) return null;
  return (
    <button onClick={onGo} data-assistant-pending={n} data-tap="1"
      className="mx-2 mt-2 px-3 py-2 rounded-lg bg-accent-bg text-xs text-fg-2 flex items-center gap-2 flex-shrink-0 text-left hover:bg-surface-2">
      <ClipboardCheck size={14} className="text-accent flex-shrink-0" />
      <span className="min-w-0">{t('panel.pending', { count: n })}</span>
      <span className="ml-auto font-medium text-accent whitespace-nowrap">{t('panel.review')}</span>
    </button>
  );
}

function ModeSwitch({ modes, mode, onChange, disabled }) {
  const { t } = useTranslation('assistant');
  if (!modes || modes.length < 2) return null;
  return (
    <div role="tablist" aria-label={t('panel.modeAria')} className="flex items-center gap-0.5 p-0.5 rounded-lg bg-surface-2 flex-shrink-0">
      {modes.map(m => (
        <button key={m} role="tab" aria-selected={m === mode} disabled={disabled} data-assistant-mode={m}
          onClick={() => onChange(m)}
          className={'px-2 py-0.5 rounded-lg text-xs font-medium disabled:opacity-50 '
            + (m === mode ? 'bg-surface text-fg shadow-sm' : 'text-fg-muted hover:text-fg')}>
          {modeLabel(m)}
        </button>
      ))}
    </div>
  );
}

export default function AssistantPanel() {
  const audience = useAssistantAudience();
  const open = useAssistantOpen();
  if (!audience || !open) return null;
  return <PanelBody />;
}

function PanelBody() {
  const { t } = useTranslation('assistant');
  const owner = isRealOwner(useAuth().user);   // T2416: the REAL owner   // T2150: budget sentence differs for who can act on it
  const st = useAssistantStatus(true);
  const wish = useAssistantMode();
  const mode = pickMode(wish, st.status);
  const modes = st.status?.modes || [];
  const [view, setView] = useState('chat');
  const [threadId, setThreadId] = useState(() => rememberedThread(mode));
  const [title, setTitle] = useState('');
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [loadErr, setLoadErr] = useState('');
  const [autoNew, setAutoNew] = useState(false);
  const [hintOff, setHintOff] = useState(false);
  // T2145: desktop width, dragged by the left edge and remembered. Below 768 px the
  // panel stays full width (T2111 owns the phone layout).
  const [panelW, setPanelW] = useState(readPanelW);
  const narrow = useNarrowViewport();
  useEffect(() => {
    const h = () => setPanelW(w => clampPanelW(w));
    window.addEventListener('resize', h);
    return () => window.removeEventListener('resize', h);
  }, []);
  // The active drag's teardown, so a panel that unmounts mid-drag (Esc) leaves no
  // listeners on window (T2156).
  const dragEndRef = useRef(null);
  useEffect(() => () => dragEndRef.current?.(), []);
  const startResize = (e) => {
    e.preventDefault();
    dragEndRef.current?.();
    const x0 = e.clientX, w0 = panelW;
    let last = w0;
    const move = (ev) => { last = clampPanelW(w0 + (x0 - ev.clientX)); setPanelW(last); };
    const end = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      dragEndRef.current = null;
    };
    const up = () => { end(); savePanelW(last); };
    dragEndRef.current = end;
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  };
  const abortRef = useRef(null);
  const pickRef = useRef(null);
  const att = useChatFiles();   // T2578: Ask mode only
  const scrollRef = useRef(null);
  const inputRef = useRef(null);

  const close = useCallback(() => setAssistantOpen(false), []);
  const navigate = useNavigate();
  const goProposals = () => { navigate('/ai-proposals'); if (narrow) close(); };
  useEscapeKey(close, true);
  useEffect(() => { refreshAssistantStatus(); }, []);
  useEffect(() => () => abortRef.current?.abort(), []);

  const openThread = useCallback(async (id) => {
    setView('chat');
    setLoadErr('');
    setAutoNew(false); setHintOff(false);
    if (!id) { setThreadId(null); setTitle(''); setMessages([]); rememberThread(null, mode); return; }
    try {
      const t = await getThread(id);
      if (t?.mode && t.mode !== mode) throw Object.assign(new Error('other mode'), { status: 404 });
      setThreadId(id); setTitle(t?.title || ''); setMessages(fromThread(t)); rememberThread(id, mode);
    } catch (e) {
      // A thread deleted elsewhere (or another user's id in storage) starts fresh.
      setThreadId(null); setTitle(''); setMessages([]); rememberThread(null, mode);
      if (e?.status !== 404) setLoadErr(refusalText(e, owner));
    }
  }, [mode]);

  // Reopen the remembered conversation of the current mode -- once per mode.
  // T2111: after a 30-minute break the remembered conversation is NOT reopened.
  useEffect(() => {
    const id = rememberedThread(mode);
    if (id && assistantIdleExpired()) { openThread(null); setAutoNew(true); } else openThread(id);
  }, [openThread, mode]);

  const switchMode = (m) => {
    if (m === mode || busy) return;
    setAssistantMode(m);
    att.clear();
    refreshAssistantStatus();
  };

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, view]);
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = Math.min(el.scrollHeight, MAX_INPUT_H) + 'px';
  }, [input, view]);
  useEffect(() => { if (view === 'chat') inputRef.current?.focus(); }, [view]);

  const blocked = blockedReason(st);
  const hardBlocked = blocked && BLOCKING.has(blocked);

  const canAttach = mode === 'ask' && !hardBlocked;
  const tooMany = att.files.length > MAX_CHAT_FILES;
  const canSend = !hardBlocked && !att.uploading && !tooMany && (!!input.trim() || att.ready.length > 0);
  const takeFiles = (list, e) => {
    if (!canAttach || !list.length) return;
    e?.preventDefault();
    att.add(list);
  };

  const send = async (textArg) => {
    const text = (textArg ?? input).trim();
    const files = canAttach ? att.ready : [];
    if ((!text && !files.length) || busy || hardBlocked || att.uploading || tooMany) return;
    setInput('');
    att.clear();
    // Panel left open through a break: same rule as reopening it.
    const fresh = threadId && assistantIdleExpired();
    touchAssistantActivity();
    if (fresh) { setAutoNew(true); rememberThread(null, mode); }
    setMessages(m => startTurn(fresh ? [] : m, text, files.map(f => f.label)));
    setBusy(true);
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    let failure = null;
    let stopped = false;
    try {
      await streamChat({
        threadId: fresh ? null : threadId, message: text, mode, files: files.map(f => f.name), signal: ctrl.signal,
        onEvent: (ev) => {
          if (ev.type === 'thread' && ev.data?.thread_id) {
            setThreadId(ev.data.thread_id); rememberThread(ev.data.thread_id, mode);
            if (ev.data.title) setTitle(ev.data.title);
          } else if (ev.type === 'usage') {
            patchAssistantUsage(ev.data);
          }
          setMessages(m => applyEvent(m, ev));
        },
      });
    } catch (e) {
      if (e?.name === 'AbortError') stopped = true;
      else failure = e;
    } finally {
      abortRef.current = null;
      setMessages(m => endTurn(m, { stopped, error: failure }));
      setBusy(false);
      touchAssistantActivity();
      refreshAssistantStatus();
    }
  };

  const onKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); }
  };

  return (
    <aside data-assistant-panel="1" data-assistant-current-mode={mode} aria-label={t('panel.ariaLabel')}
      className="fixed right-0 bottom-0 flex flex-col bg-popover border-l border-line shadow-modal"
      style={{ top: 'var(--topbar-h)', width: narrow ? '100vw' : panelW + 'px', zIndex: Z.panel }}>
      {!narrow && (
        <div data-assistant-resize="1" onPointerDown={startResize} title={t('panel.resize')}
          className="edablo-drag-surface absolute left-0 top-0 bottom-0 w-2 -ml-1 cursor-col-resize z-10 group select-none">
          <div className="absolute inset-y-0 left-1 w-px bg-transparent group-hover:bg-accent transition-colors" />
        </div>
      )}
      <style>{HELP_MD_CSS}</style>

      <div data-toolbar="1" className="flex items-center gap-1.5 px-3 py-2 border-b border-line flex-shrink-0">
        {view === 'history'
          ? <button onClick={() => setView('chat')} title={t('panel.back')} className="p-1 rounded-lg text-fg-muted hover:text-fg hover:bg-surface-2"><ArrowLeft size={14} /></button>
          : <Sparkles size={14} className="text-accent flex-shrink-0" />}
        <span className="text-sm font-semibold text-fg truncate min-w-0">
          {view === 'history' ? t('panel.conversations') : (title || (mode === 'ask' ? t('panel.titleAsk') : t('panel.titleDesign')))}
        </span>
        <ModeSwitch modes={modes} mode={mode} onChange={switchMode} disabled={busy} />
        <div className="ml-auto flex items-center gap-0.5 flex-shrink-0">
          {/* T2162: on touch there is no tooltip, so below md the icon carries a visible label */}
          <button onClick={() => setView(v => (v === 'history' ? 'chat' : 'history'))} disabled={busy} title={t('panel.history')} aria-label={t('panel.history')} data-assistant-history="1"
            className={'inline-flex items-center gap-1 p-1.5 rounded-lg hover:bg-surface-2 disabled:opacity-50 ' + (view === 'history' ? 'text-accent' : 'text-fg-muted hover:text-fg')}><History size={14} /><span className="md:hidden text-xs font-medium">{t('panel.conversations')}</span></button>
          <button onClick={close} title={t('panel.close')} aria-label={t('panel.close')} className="p-1.5 rounded-lg text-fg-muted hover:text-fg hover:bg-surface-2"><X size={14} /></button>
        </div>
      </div>

      <div data-toolbar="1" className="px-3 py-1 border-b border-line flex items-center gap-x-2 gap-y-1 flex-wrap flex-shrink-0 min-h-[26px]">
        {view === 'chat' && <UsageLine status={st.status} />}
        <button onClick={() => openThread(null)} disabled={busy} data-assistant-new="1"
          className="ml-auto inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1 rounded-lg border border-line text-fg hover:bg-surface-2 disabled:opacity-50 flex-shrink-0">
          <Plus size={14} /> {t('panel.newConversation')}
        </button>
      </div>

      <PendingBar onGo={goProposals} />

      {view === 'history' ? (
        <ThreadList mode={mode} currentId={threadId} onOpen={openThread}
          onDeleted={(id) => { if (id === threadId) openThread(null); }} />
      ) : (<>
        <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden px-3 py-3 space-y-3">
          {loadErr && <div className="text-sm text-danger">{loadErr}</div>}
          {autoNew && <div data-assistant-auto-new="1" className="text-xs text-fg-muted">{t('panel.autoNew')}</div>}
          {messages.length === 0 && <EmptyState mode={mode} onPick={(x) => send(x)} disabled={busy || !!hardBlocked} />}
          <AssistantMessages messages={messages} onNavigate={() => { if (window.innerWidth < 768) close(); }} />
        </div>

        {blocked && (
          <div data-assistant-blocked={blocked} className="mx-2 mb-1 px-3 py-2 rounded-lg bg-surface-2 text-xs text-fg-2 flex-shrink-0">
            {refusalText(st.error || { code: blocked, message: blocked === 'limit' && st.status?.counts === 'all_ai'
              ? i18next.t('refusal.limitAllAi', { ns: 'assistant' }) : st.status?.message }, owner)}
          </div>
        )}

        {!busy && !hintOff && suggestNewTopic(messages) && (
          <div data-assistant-new-topic="1" className="mx-2 mb-1 px-3 py-2 rounded-lg bg-surface-2 text-xs text-fg-2 flex-shrink-0 flex items-center gap-2 flex-wrap">
            <span className="min-w-0">{t('panel.newTopic')}</span>
            <button onClick={() => openThread(null)} data-tap="1" className="font-medium text-accent hover:text-accent-strong ml-auto">{t('panel.startNew')}</button>
            <button onClick={() => setHintOff(true)} title={t('panel.dismiss')} data-tap="1" className="p-0.5 text-fg-muted hover:text-fg"><X size={12} /></button>
          </div>
        )}

        {canAttach && <ChatFileChips files={att.files} onRemove={att.remove} tooMany={tooMany ? MAX_CHAT_FILES : 0} />}
        <div data-toolbar="1" className={'flex items-end gap-1.5 p-2 flex-shrink-0 ' + (att.files.length && canAttach ? '' : 'border-t border-line')}
          onDragOver={e => { if (canAttach) e.preventDefault(); }} onDrop={e => takeFiles(Array.from(e.dataTransfer?.files || []), e)}>
          {canAttach && (<>
            <input ref={pickRef} type="file" multiple className="hidden" data-assistant-file-input="1"
              onChange={e => { takeFiles(Array.from(e.target.files || [])); e.target.value = ''; }} />
            <button onClick={() => pickRef.current?.click()} disabled={busy} title={t('files.attach')} aria-label={t('files.attach')} data-assistant-attach="1"
              className="p-2 rounded-lg flex-shrink-0 text-fg-muted hover:text-fg hover:bg-surface-2 disabled:opacity-50"><Paperclip size={14} /></button>
          </>)}
          <textarea ref={inputRef} value={input} rows={1} data-assistant-input="1"
            disabled={!!hardBlocked}
            onChange={e => setInput(e.target.value)} onKeyDown={onKeyDown}
            onPaste={e => takeFiles(clipboardFilesWithTimestamp(e.clipboardData), e)}
            placeholder={hardBlocked ? t('panel.unavailable') : (mode === 'ask' ? t('panel.placeholderAsk') : t('panel.placeholderDesign'))}
            className="flex-1 min-w-0 resize-none text-sm outline-none bg-surface border border-line focus:border-accent rounded-lg px-2.5 py-1.5 text-fg placeholder-fg-muted disabled:opacity-60"
            style={{ maxHeight: MAX_INPUT_H, overflowY: 'auto' }} />
          {busy ? (
            <button onClick={() => abortRef.current?.abort()} title={t('panel.stop')} data-assistant-stop="1"
              className="p-2 rounded-lg flex-shrink-0 bg-surface-2 text-fg hover:bg-line"><Square size={14} /></button>
          ) : (
            <button onClick={() => send()} disabled={!canSend} title={t('panel.send')} data-assistant-send="1"
              className={'p-2 rounded-lg flex-shrink-0 transition-colors '
                + (canSend ? 'bg-accent text-accent-fg hover:bg-accent-strong' : 'bg-surface-2 text-fg-faint cursor-default')}>
              <Send size={14} />
            </button>
          )}
        </div>
      </>)}
    </aside>
  );
}
