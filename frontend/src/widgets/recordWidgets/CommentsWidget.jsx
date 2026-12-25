// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/CommentsWidget.jsx
// T36 — record comment thread + @mentions.
// Usable as: (a) a record-layout widget (type 'comments', registered in registry.js)
//            (b) embedded in RecordDetailDrawer at the bottom (fallback without a layout)
//
// The thread is the HUMAN conversation layer over the audit log: audit says
// WHAT changed, comments are people talking about it. Storage is
// panel.comments in PG (backend/comments.py); authorship is the panel login.
//
// Mentions: typing @ in the composer opens a tenant-scoped user picker (the
// list comes from /api/auth/users-map — the same tenant-safe source the
// History widget resolves actors from, NOT the leaky workspace-users route).
// A picked user is inserted as <span data-mention="login">@Name</span>; the
// backend parses those spans on save and notifies each login through the T49
// notify() pipeline (kind 'mention', deep link back to this record).
//
// Live refresh: a record drawer is not a "page", so the per-page SSE cannot
// route here — the thread opens its OWN EventSource on
// /api/comments/stream?table_id&row_id (T36 S3). Frames are nudges; every
// frame just refetches the list (single source of truth, server-guarded).

import { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { collatorCompare } from '../../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { MessageSquare, Check, RotateCcw, Pencil, Trash2, Send, CheckCircle2 } from 'lucide-react';
import { apiGet } from '../../api/client';
import { listComments, addComment, editComment, resolveComment, deleteComment } from '../../api/comments';
import { RichTextPreview } from '../../components/RichTextCell';
import RichTextEditor from '../../components/RichTextEditor';
import SmartPortal from '../../components/SmartPortal';
import Spinner from '../../components/Spinner';
import InlineMd from '../../components/InlineMd';
import { stripInlineMd } from '../../utils/inlineMd';
import { useAuth } from '../../context/AuthContext';
import { openStream } from '../../state/streamReconnect';   // T2569
import { showToast } from '../../utils/toast';
import { ActorAvatar, relTime } from './HistoryWidget';
import { useTranslation } from 'react-i18next';   // T1447

// ── mention-aware composer ─────────────────────────────────────
// Wraps the shared RichTextEditor (reuse, no fork) and adds the @-picker as an
// OUTER layer: input/keyup events bubble out of the contentEditable, the caret
// context is read from window.getSelection(), and an accepted mention is
// spliced into the live Range. The editor is then nudged with a native
// bubbling 'input' event so its own onChange keeps flowing. All DOM lookups
// are scoped to this instance's wrapper ref — never document-wide (stacked
// record drawers render several composers at once).

function _mentionCtx(wrapEl) {
  const sel = window.getSelection();
  if (!sel?.rangeCount || !sel.isCollapsed) return null;
  const node = sel.anchorNode;
  if (!node || node.nodeType !== Node.TEXT_NODE) return null;
  if (!wrapEl || !wrapEl.contains(node)) return null;
  const before = (node.textContent || '').slice(0, sel.anchorOffset);
  // "@query" directly before the caret, preceded by start / whitespace
  const m = /(^|[\s\u00A0])@([^\s\u00A0@]{0,40})$/.exec(before);
  if (!m) return null;
  const end = sel.anchorOffset;
  const start = end - m[2].length - 1;   // include the '@'
  return { node, start, end, query: m[2] };
}

function CommentComposer({ users, initial = '', submitLabel = null, busy = false, onSubmit, onCancel = null, autoFocus = false }) {
  const { t } = useTranslation('common');   // T1447: the default label is resolved at render, not in the signature
  const wrapRef = useRef(null);
  const [hasText, setHasText] = useState(!!initial);
  const [ctx, setCtx] = useState(null);          // live @-query context or null
  const [hi, setHi] = useState(0);               // highlighted picker row

  const editorEl = () => wrapRef.current?.querySelector('[contenteditable]');

  const refreshCtx = useCallback(() => {
    setCtx(prev => {
      const next = _mentionCtx(wrapRef.current);
      if (!next && !prev) return prev;           // avoid churn while idle
      return next;
    });
    setHi(0);
  }, []);

  const matches = useMemo(() => {
    if (!ctx) return [];
    const q = ctx.query.toLowerCase();
    return users
      .filter(u => !q || u.name.toLowerCase().includes(q) || (u.login.includes('@') && u.login.toLowerCase().includes(q)))   // T2617: a neutral key is not something to search by
      .slice(0, 6);
  }, [ctx, users]);

  const insertMention = useCallback((user) => {
    const c = _mentionCtx(wrapRef.current);      // re-read: DOM is live
    if (!c) { setCtx(null); return; }
    try {
      const range = document.createRange();
      range.setStart(c.node, c.start);
      range.setEnd(c.node, c.end);
      range.deleteContents();
      const span = document.createElement('span');
      span.className = 'edablo-mention';
      span.setAttribute('data-mention', user.login);
      span.setAttribute('contenteditable', 'false');
      span.textContent = '@' + (user.name || user.login);
      range.insertNode(span);
      const space = document.createTextNode('\u00A0');
      span.after(space);
      const sel = window.getSelection();
      sel.removeAllRanges();
      const after = document.createRange();
      after.setStartAfter(space);
      after.collapse(true);
      sel.addRange(after);
      // let the editor's own onInput/onChange see the new HTML
      editorEl()?.dispatchEvent(new Event('input', { bubbles: true }));
    } catch (_) { /* selection raced away — nothing inserted */ }
    setCtx(null);
  }, []);

  const onKeyDownCapture = (e) => {
    if (!ctx || !matches.length) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); e.stopPropagation(); setHi(h => (h + 1) % matches.length); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); setHi(h => (h - 1 + matches.length) % matches.length); }
    else if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); insertMention(matches[hi]); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setCtx(null); }
  };

  const submit = () => {
    const el = editorEl();
    const html = el?.innerHTML ?? '';
    const text = (el?.textContent ?? '').trim();
    if (!text && !/data-mention=/.test(html)) return;
    onSubmit(html, () => {
      if (el) { el.innerHTML = ''; el.dispatchEvent(new Event('input', { bubbles: true })); }
      setHasText(false);
    });
  };

  useEffect(() => {
    if (autoFocus) editorEl()?.focus();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div
      ref={wrapRef}
      className="relative"
      onInput={() => { setHasText((editorEl()?.textContent ?? '').trim() !== '' || /data-mention=/.test(editorEl()?.innerHTML ?? '')); refreshCtx(); }}
      onKeyUp={refreshCtx}
      onMouseUp={refreshCtx}
      onKeyDownCapture={onKeyDownCapture}
    >
      <div className="border border-line rounded-lg bg-surface">
        <RichTextEditor value={initial} onChange={() => {}} minHeight={44} placeholder={t('comments.placeholder')} />
        <div className="flex items-center justify-end gap-1.5 px-2 pb-1.5">
          {onCancel && (
            <button type="button" onClick={onCancel}
              className="px-2 py-0.5 text-2xs rounded-lg border border-line text-fg-muted hover:border-line">
              {t('comments.cancel')}
            </button>
          )}
          <button type="button" onClick={submit} disabled={busy || !hasText}
            className="flex items-center gap-1 px-2.5 py-0.5 text-2xs rounded-lg bg-accent text-accent-fg hover:bg-accent-strong disabled:opacity-40">
            <Send size={12} /> {busy ? '\u2026' : (submitLabel ?? t('comments.send'))}
          </button>
        </div>
      </div>

      {ctx && matches.length > 0 && (
        <SmartPortal anchor={wrapRef} placement="top-start" zIndex={9500} onClose={() => setCtx(null)}>
          <div data-dropdown-keep
            className="min-w-[220px] max-w-[280px] bg-surface border border-line rounded-lg shadow-menu py-1 overflow-hidden">
            {matches.map((u, i) => (
              <button key={u.login} type="button"
                onMouseDown={(e) => { e.preventDefault(); insertMention(u); }}
                onMouseEnter={() => setHi(i)}
                className={'w-full flex items-center gap-2 px-2.5 py-1.5 text-left ' + (i === hi ? 'bg-surface-2' : '')}>
                <ActorAvatar displayName={u.name} avatarUrl={u.avatarUrl} />
                <span className="min-w-0">
                  <span className="block text-xs font-medium text-fg-base truncate">{u.name}</span>
                  {u.name !== u.login && u.login.includes('@') && <span className="block text-2xs text-fg-faint truncate">{u.login}</span>}
                </span>
              </button>
            ))}
          </div>
        </SmartPortal>
      )}
    </div>
  );
}

// ── one comment row ────────────────────────────────────────────
function CommentRow({ c, userMap, me, isOwner, users, busyId, onResolve, onDelete, onEditSave }) {
  const { t } = useTranslation('common');   // T1447
  const [editing, setEditing] = useState(false);
  const resolved = userMap[c.author] || {};
  const displayName = resolved.name || c.author_name || c.author;
  const mine = me && c.author === me;
  const busy = busyId === c.id;

  return (
    <div className={'group/cm flex gap-2.5 py-2 border-b border-line last:border-0' + (c.resolved ? ' opacity-60' : '')}>
      <div className="shrink-0 mt-0.5">
        <ActorAvatar displayName={displayName} avatarUrl={resolved.avatarUrl || null} />
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-2xs font-semibold text-fg-base">{displayName}</span>
          <span className="text-2xs text-fg-faint">{relTime(c.created_at * 1000)}</span>
          {c.edited_at && <span className="text-2xs text-fg-faint italic">edited</span>}
          {c.resolved && (
            <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-lg text-2xs font-medium bg-green-100 text-green-700">
              <CheckCircle2 size={12} /> {t('comments.resolved')}
            </span>
          )}
          <span className="ml-auto flex items-center gap-0.5 opacity-0 group-hover/cm:opacity-100 [@media(hover:none)]:opacity-100 transition-opacity">
            <button type="button" disabled={busy}
              title={c.resolved ? t('comments.unresolve') : t('comments.resolve')}
              onClick={() => onResolve(c)}
              className="p-1 rounded-lg text-fg-faint hover:text-green-600 hover:bg-surface-2 disabled:opacity-40">
              {c.resolved ? <RotateCcw size={12} /> : <Check size={12} />}
            </button>
            {mine && !editing && (
              <button type="button" title={t('comments.edit')} onClick={() => setEditing(true)}
                className="p-1 rounded-lg text-fg-faint hover:text-accent hover:bg-surface-2">
                <Pencil size={12} />
              </button>
            )}
            {(mine || isOwner) && (
              <button type="button" disabled={busy} title={t('comments.delete')} onClick={() => onDelete(c)}
                className="p-1 rounded-lg text-fg-faint hover:text-red-500 hover:bg-surface-2 disabled:opacity-40">
                <Trash2 size={12} />
              </button>
            )}
          </span>
        </div>
        <div className="mt-0.5">
          {editing ? (
            <CommentComposer
              users={users}
              initial={c.body}
              submitLabel={t('comments.save')}
              busy={busy}
              autoFocus
              onCancel={() => setEditing(false)}
              onSubmit={(html) => onEditSave(c, html, () => setEditing(false))}
            />
          ) : (
            <RichTextPreview value={c.body} className="text-xs" />
          )}
        </div>
      </div>
    </div>
  );
}

// ── main widget ────────────────────────────────────────────────
export default function CommentsWidget({ tableId, rowId, config = {}, isDesigner = false }) {
  const { t } = useTranslation('common');   // T1447
  const { user } = useAuth();
  const me = (user?.email || '').toLowerCase();
  const isOwner = (user?.real_role || user?.role) === 'owner';

  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [sending, setSending] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [userMap, setUserMap] = useState({});
  const [more, setMore] = useState(false);   // T2578: older comments than the list holds
  const bodyRef = useRef(null);
  const mountedRef = useRef(false);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  // Tenant-scoped user map: avatars for authors + the mention picker source.
  useEffect(() => {
    apiGet('/api/auth/users-map')
      .then(d => setUserMap(d.map || {}))
      .catch(() => {});
  }, []);

  const users = useMemo(() =>
    Object.entries(userMap)
      .map(([login, v]) => ({ login, name: v?.name || login, avatarUrl: v?.avatarUrl || null }))
      .sort((a, b) => collatorCompare(a.name, b.name)),
  [userMap]);

  const refresh = useCallback(async () => {
    if (!tableId || !rowId) return;
    try {
      const r = await listComments(tableId, rowId);
      if (!mountedRef.current || !r) return;
      setItems(Array.isArray(r.items) ? r.items : []);
      setMore(!!r.more);
      setError(null);
    } catch (_) {
      if (mountedRef.current) setError(t('comments.loadFailed'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [tableId, rowId, t]);

  // Initial load + live channel (T36 S3). The stream is a nudge: every frame
  // refetches the guarded list. Same reconnect contract as the bell stream.
  useEffect(() => {
    if (!tableId || !rowId) { setLoading(false); return; }
    setLoading(true);
    refresh();
    const stream = openStream({   // T2569: shared reconnect rule
      url: `/api/comments/stream?table_id=${encodeURIComponent(tableId)}&row_id=${encodeURIComponent(rowId)}`,
      listen: (es) => es.addEventListener('comment', () => refresh()),
    });
    return () => stream.close();
  }, [tableId, rowId, refresh]);

  // Chat flow: keep the newest comment in view when the list grows.
  const lastLenRef = useRef(0);
  useEffect(() => {
    if (items.length !== lastLenRef.current) {
      lastLenRef.current = items.length;
      const el = bodyRef.current;
      if (el) el.scrollTop = el.scrollHeight;
    }
  }, [items.length]);

  const handleSend = async (html, clear) => {
    setSending(true);
    try {
      await addComment(tableId, rowId, html);
      clear?.();
      refresh();
    } catch (e) {
      if (!e?.isDbError) showToast(t('comments.postFailed', { reason: e.message ?? t('comments.checkConnection') }));
    } finally {
      setSending(false);
    }
  };

  const handleEditSave = async (c, html, done) => {
    setBusyId(c.id);
    try {
      await editComment(c.id, html);
      done?.();
      refresh();
    } catch (e) {
      if (!e?.isDbError) showToast(t('comments.saveFailed', { reason: e.message ?? t('comments.checkConnection') }));
    } finally {
      setBusyId(null);
    }
  };

  const handleResolve = async (c) => {
    setBusyId(c.id);
    try {
      await resolveComment(c.id, !c.resolved);
      refresh();
    } catch (_) { /* nudge/next refetch reconciles */ }
    finally { setBusyId(null); }
  };

  const handleDelete = async (c) => {
    if (!window.confirm(t('comments.confirmDelete'))) return;
    setBusyId(c.id);
    try {
      await deleteComment(c.id);
      refresh();
    } catch (e) {
      if (!e?.isDbError) showToast(t('comments.deleteFailed', { reason: e.message ?? t('comments.checkConnection') }));
    } finally {
      setBusyId(null);
    }
  };

  // S0 config conventions (CommonFields): optional title/description.
  const _title = (config?.title ?? '').trim() || t('comments.title');
  const _titleMode = config?.titleMode ?? 'visible';
  const _desc = (config?.description ?? '').trim();
  const _descMode = config?.descriptionMode ?? 'visible';

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* Toolbar */}
      <div className="flex items-center gap-1.5 px-2 py-1.5 shrink-0 border-b border-line">
        <MessageSquare size={12} className="text-fg-muted shrink-0" title={_titleMode === 'tooltip' ? _title : undefined} />
        {_titleMode !== 'off' && (
          <span className="text-2xs font-semibold text-fg-base">{_title}</span>
        )}
        {!loading && (
          <span className="text-2xs text-fg-faint">{items.length}{more ? '+' : ''} {items.length === 1 ? 'comment' : 'comments'}</span>
        )}
      </div>
      {_desc && _descMode !== 'off' && (
        /* T269: markdown in the line, PLAIN text in title= (native tooltip). */
        <p className="text-2xs text-fg-faint px-2 pt-1 shrink-0 truncate" title={stripInlineMd(_desc)}><InlineMd value={_desc} /></p>
      )}

      {/* Thread */}
      <div ref={bodyRef} className="flex-1 overflow-y-auto px-2">
        {loading ? (
          <div className="py-8"><Spinner /></div>
        ) : error ? (
          <p className="text-xs text-red-500 py-4 text-center">{error}</p>
        ) : !rowId ? (
          <p className="text-xs text-fg-faint text-center py-6">{t('comments.needsRecord')}</p>
        ) : items.length === 0 ? (
          <p className="text-xs text-fg-faint text-center py-6">{t('comments.empty')}</p>
        ) : (
          <>
            {more && <p className="text-2xs text-fg-faint text-center pt-2">{t('comments.onlyNewest', { n: items.length })}</p>}
            {items.map(c => (
              <CommentRow key={c.id} c={c} userMap={userMap} me={me} isOwner={isOwner}
                users={users} busyId={busyId}
                onResolve={handleResolve} onDelete={handleDelete} onEditSave={handleEditSave} />
            ))}
          </>
        )}
      </div>

      {/* Composer — hidden in the designer (the preview thread is read-only) */}
      {!isDesigner && rowId && (
        <div className="shrink-0 px-2 py-2 border-t border-line">
          <CommentComposer users={users} busy={sending} onSubmit={handleSend} />
        </div>
      )}
    </div>
  );
}
