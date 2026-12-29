// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/recordWidgets/HistoryWidget.jsx
// Record history block — paginated timeline from panel.audit_log, merged
// server-side with Baserow's row history (T1980, router_audit + row_history.py).
// Usable as: (a) a record-layout widget (type 'history', registered in registry.js)
//            (b) embedded in RecordDetailDrawer at the bottom
//
// Props from RecordLayoutEngine: tableId, rowId, pageId, widgetId, config.
// Fetches /api/audit/record on mount; auto-refreshes on SSE update for this record.
//
// Actor resolution: audit_log.actor stores the LOGIN (e.g. "jan"), not the display
// name (T2617: for everybody but the owner a neutral key instead of the login, the same
// key in both answers). /api/auth/users-map returns {key -> {name, avatarUrl}} so we can resolve
// to the full display name and photo at render time — rename-resilient.

import { freshFileUrl } from '../../state/fileLinks';   // T2615
import { useFileLinks } from '../../hooks/useFileLinks';
import { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { History, ChevronDown, Lock, Search, X } from 'lucide-react';
import { usePageSSE } from '../../hooks/usePageSSE';
import { apiGet } from '../../api/client';
import useEscapeKey from '../../hooks/useEscapeKey';
import Spinner from '../../components/Spinner';
import InlineMd from '../../components/InlineMd';
import { stripInlineMd } from '../../utils/inlineMd';
import { SERIES_COLORS } from '../../utils/categoricalColors';
import { useTranslation } from 'react-i18next';   // T1447
import { fmtHistoryValue as _fmtVal, snapshotMatches } from '../../utils/historyValue';   // T1421: an attachment logs its NAME, not its storage id

const PAGE_SIZE = 30;

// T1146: marker left by audit retention once a create/delete snapshot has been
// stripped. Mirrors PRUNED_KEY in backend/audit.py — keep the two in step.
const PRUNED_KEY = '__pruned__';
// T2071: provenance of a write made for an AI proposal (who proposed, at whose
// request). Mirrors PROVENANCE_KEY in backend/provenance.py. Not a field: skip
// it in the diff list, show it as a line.
const PROVENANCE_KEY = '__origin__';
const BUTTON_KEY = '__button__';   // T2700: the button this change was made with (VIA_KEY in backend/button_press.py)

// ── helpers ────────────────────────────────────────────────────
function _initials(name = '') {
  return (name || '').trim().split(/\s+/).map(w => w[0]).slice(0, 2).join('').toUpperCase() || '?';
}

const _PALETTE = SERIES_COLORS.slice(0, 8); // T954: shared categorical source

function _hashColor(str = '') {
  let h = 0;
  for (let i = 0; i < str.length; i++) h = (h * 31 + str.charCodeAt(i)) & 0xffffffff;
  return _PALETTE[Math.abs(h) % _PALETTE.length];
}

function _relTime(ts) {
  if (!ts) return '';
  const diff = Date.now() - new Date(ts).getTime();
  const s = Math.floor(diff / 1000);
  if (s < 60)  return 'just now';
  const m = Math.floor(s / 60);
  if (m < 60)  return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24)  return `${h}h ago`;
  const d = Math.floor(h / 24);
  if (d < 30)  return `${d}d ago`;
  return new Date(ts).toLocaleDateString();
}

// Exported for reuse by CommentsWidget (T36) — one relative-time voice.
// T1537: ActionBadge and FieldDiff are exported for the same reason, to the
// activity stream (widgets/Activity) — the record timeline and the page-wide
// stream read the SAME audit payload, so a second renderer would be a second
// place for the redaction sentinel {redacted:true} to be handled differently.
export const relTime = _relTime;

// T2292: ONE formatter for every entry. Date#toLocaleString with options builds a
// new Intl.DateTimeFormat on every call -- measured on northwind (Panel Pracownika,
// table 859) as ~50 ms of a 1.2 s main-thread task at CPU 4x when a record with
// an expanded history was switched, because every entry formats on every render.
// Same output: the formatter is the one toLocaleString(undefined, opts) builds.
let _fullTsFmt = null;
function _fullTs(ts) {
  if (!ts) return '';
  try {
    if (!_fullTsFmt) {
      _fullTsFmt = new Intl.DateTimeFormat(undefined, {
        year: 'numeric', month: '2-digit', day: '2-digit',
        hour: '2-digit', minute: '2-digit',
      });
    }
    return _fullTsFmt.format(new Date(ts));
  } catch (_) { return ts; }
}

// ── sub-components ─────────────────────────────────────────────
export function ActionBadge({ action }) {
  const { t } = useTranslation('common');   // T1447
  // T1447: the colour is structural, the word is text -- so the map keeps the
  // class and the label is resolved through t() by the SAME key as the action.
  const MAP = {
    create: 'bg-green-100 text-green-700',
    update: 'bg-blue-100  text-blue-700',
    delete: 'bg-red-100   text-red-700',
  };
  const cls = MAP[action] ?? 'bg-surface-2 text-fg-2';
  // T1773: EVERY action gets a word. This used to resolve a label only for the
  // three actions in MAP above -- which is a colour map, not a vocabulary -- and
  // rendered the RAW KEY for anything else, so a reader would have met
  // `restore` (a real row action with no label, found by check_audit_actions)
  // and would meet the next one too. The i18n key is the same as the action, and
  // the fallback humanises rather than passing the key through, so a label that
  // has not been translated yet reads as words instead of as a symbol.
  const label = t('history.action.' + action, {
    defaultValue: String(action ?? '').replace(/[._]/g, ' ').replace(/^./, c => c.toUpperCase()),
  });
  return (
    <span className={`inline-block px-1.5 py-0.5 rounded-lg text-2xs font-medium leading-tight ${cls}`}>
      {label}
    </span>
  );
}

export function FieldDiff({ fname, diff }) {
  const { t } = useTranslation('common');   // T2475
  // T20-S3: role-blocked field. The server sent {redacted:true} instead of the
  // values (router_audit._redact_changes) -> show that it changed, never the value.
  if (diff?.redacted) {
    return (
      <div className="flex flex-wrap items-center gap-x-1 gap-y-0 text-2xs leading-relaxed">
        <span className="font-medium text-fg-base shrink-0">{fname}</span>
        <Lock size={12} className="text-fg-faint shrink-0" />
        <span className="text-fg-faint italic">changed</span>
      </div>
    );
  }
  // T1980: a link change from Baserow's row history carries the rows that
  // MOVED -- two full lists side by side hide which one it was.
  const added   = Array.isArray(diff?.added)   ? diff.added   : null;
  const removed = Array.isArray(diff?.removed) ? diff.removed : null;
  if ((added && added.length) || (removed && removed.length)) {
    return <LinkDiff fname={fname} added={added || []} removed={removed || []} />;
  }
  const oldVal = _fmtVal(diff?.old);
  const newVal = _fmtVal(diff?.new);
  return (
    <div className="flex flex-wrap items-baseline gap-x-1 gap-y-0 text-2xs leading-relaxed">
      <span className="font-medium text-fg-base shrink-0">{fname}</span>
      {oldVal !== null && (
        <span className="text-fg-faint line-through shrink-0">{oldVal}</span>
      )}
      {oldVal !== null && <span className="text-fg-faint shrink-0">→</span>}
      {newVal !== null
        ? <span className="text-fg-muted">{newVal}</span>
        : <span className="text-fg-faint italic">empty</span>
      }
      {/* T2475: nobody edited this record -- the field's option list changed */}
      {(diff?.reason === 'option_removed' || diff?.reason === 'option_restored') && (
        <span className="text-fg-faint">· {t(diff.reason === 'option_removed' ? 'history.optionRemoved' : 'history.optionRestored')}</span>
      )}
    </div>
  );
}

function LinkDiff({ fname, added, removed }) {
  const { t } = useTranslation('common');   // T1980
  return (
    <div className="flex flex-wrap items-baseline gap-x-1 gap-y-0 text-2xs leading-relaxed">
      <span className="font-medium text-fg-base shrink-0">{fname}</span>
      {added.length > 0 && (
        <span className="text-fg-muted">{t('history.linkAdded')}: {added.join(', ')}</span>
      )}
      {removed.length > 0 && (
        <span className="text-fg-faint">
          {t('history.linkRemoved')}: <span className="line-through">{removed.join(', ')}</span>
        </span>
      )}
    </div>
  );
}

/** Avatar circle: photo if available, coloured initials fallback.
 *  Exported for reuse by CommentsWidget (T36) — same author-resolution UI. */
export function ActorAvatar({ displayName, avatarUrl: servedUrl }) {
  useFileLinks();   // T2615
  const avatarUrl = freshFileUrl(servedUrl);
  const [failedUrl, setFailedUrl] = useState(null);
  const imgError = failedUrl === avatarUrl;
  const ini   = _initials(displayName);
  const color = _hashColor(displayName);

  if (avatarUrl && !imgError) {
    return (
      <img
        src={avatarUrl}
        alt={displayName}
        title={displayName}
        onError={() => setFailedUrl(avatarUrl)}
        style={{
          width: 24, height: 24, borderRadius: '50%',
          objectFit: 'cover', display: 'block', flexShrink: 0,
        }}
      />
    );
  }
  return (
    <span
      title={displayName}
      className="text-2xs"
      style={{
        display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
        width: 24, height: 24, borderRadius: '50%',
        background: color, color: '#fff' /* edablo-lint-allow-literal (white on the action colour) */,
        fontWeight: 700, userSelect: 'none', letterSpacing: '-0.02em',
        flexShrink: 0,
      }}
    >
      {ini}
    </span>
  );
}

function EntryRow({ entry, userMap = {}, fieldTitles = {} }) {
  const { t } = useTranslation('common');   // T1447
  // entry.actor = login key (e.g. "jan"); resolve to display name + avatar via userMap
  const login      = entry.actor || 'system';
  const resolved   = userMap[login] || {};
  const displayName = resolved.name || entry.actor_name || login;   // T2617: actor may be a neutral key; the server sends the name of people not in the map
  const avatarUrl  = resolved.avatarUrl || null;
  const changes    = entry.changes || {};

  let detail = null;
  if (entry.action === 'update') {
    const fields = Object.entries(changes).filter(([k]) => k !== 'row' && k !== PRUNED_KEY && k !== PROVENANCE_KEY && k !== BUTTON_KEY);
    if (fields.length > 0) {
      detail = (
        <div className="mt-1 space-y-0.5">
          {fields.slice(0, 10).map(([fkey, diff]) => (
            <FieldDiff key={fkey} fname={fieldTitles[fkey] || fkey} diff={diff} />
          ))}
          {fields.length > 10 && (
            <div className="text-2xs text-fg-faint">+{fields.length - 10} more fields</div>
          )}
        </div>
      );
    }
  } else if (entry.action === 'create' || entry.action === 'delete') {
    // T1146: retention strips the row snapshot from old create/delete entries.
    // Say so — for a delete this is also the moment the row stopped being
    // restorable from the audit log, and an entry that quietly lost its payload
    // otherwise reads exactly like one that never carried any.
    detail = (
      <div className="mt-0.5 text-2xs text-fg-faint italic">
        {entry.action === 'create' ? t('history.recordCreated') : t('history.recordDeleted')}
        {changes[PRUNED_KEY] === true && (
          <span className="ml-1 not-italic">· {t('history.pruned')}</span>
        )}
      </div>
    );
  }

  return (
    <div className="flex gap-2.5 py-2 border-b border-line last:border-0">
      {/* Avatar */}
      <div className="shrink-0 mt-0.5">
        <ActorAvatar displayName={displayName} avatarUrl={avatarUrl} />
      </div>

      {/* Content */}
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-start gap-1.5">
          <span className="text-2xs font-semibold text-fg-base">{displayName}</span>
          <ActionBadge action={entry.action} />
          {/* T1980: written straight to Baserow (n8n, an assistant, the Baserow
              UI), not through the panel -- say so, and say "automation" when the
              writer is a machine. */}
          {entry.source === 'baserow' && (
            <span className="text-2xs text-fg-faint">
              {entry.automation ? t('history.automation') : t('history.viaBaserow')}
            </span>
          )}
          {/* T2071: written for an AI proposal the actor approved -- name the
              integration so "who did this" has the whole answer. */}
          {changes[PROVENANCE_KEY]?.origin === 'ai' && (
            <span className="text-2xs text-fg-faint">
              {t('history.viaAi', { instance: changes[PROVENANCE_KEY].instance || changes[PROVENANCE_KEY].feature || 'AI' })}
            </span>
          )}
          {typeof changes[BUTTON_KEY] === 'string' && (
            <span className="text-2xs text-fg-faint">{t('history.viaButton', { name: changes[BUTTON_KEY] })}</span>
          )}
          {/* Timestamp: relative + absolute stacked */}
          <div className="ml-auto text-right leading-tight shrink-0">
            <div className="text-2xs text-fg-faint">{_relTime(entry.ts)}</div>
            <div className="text-2xs text-fg-faint opacity-60">{_fullTs(entry.ts)}</div>
          </div>
        </div>
        {detail}
      </div>
    </div>
  );
}

// ── main component ─────────────────────────────────────────────
export default function HistoryWidget({ tableId, rowId, pageId = null, config = {} }) {
  const { t } = useTranslation('common');   // T1447
  const [entries,     setEntries]     = useState([]);
  const [total,       setTotal]       = useState(0);
  const [loading,     setLoading]     = useState(false);
  const [moreLoading, setMoreLoading] = useState(false);
  const [offset,      setOffset]      = useState(0);
  const [error,       setError]       = useState(null);
  // userMap: {login -> {name, avatarUrl}} — resolves audit actor logins to display info
  const [userMap, setUserMap] = useState({});
  // T85-S2: id -> current title map from the audit response; resolves field_<id>
  // change keys (post-T85 write path) to display names. Legacy title keys fall
  // back to themselves; deleted-field ids fall back to the raw key.
  const [fieldTitles, setFieldTitles] = useState({});

  // ── Search/filter (variant C): a toggle filter box. On open we pull the ENTIRE
  //   remaining history for this record so the local filter matches across the
  //   whole log, not just the loaded page. No backend change — the existing
  //   paginated endpoint is just looped to completion.
  const [searchOpen,  setSearchOpen]  = useState(false);
  const [query,       setQuery]       = useState('');
  const [fetchingAll, setFetchingAll] = useState(false);
  const searchInputRef = useRef(null);
  const searchBoxRef   = useRef(null);
  const loadAllRef     = useRef(false);   // re-entry guard for the pull-all loop

  // Load user map once on mount — silent-fail (falls back to raw login + initials)
  useEffect(() => {
    apiGet('/api/auth/users-map')
      .then(d => setUserMap(d.map || {}))
      .catch(() => {});
  }, []);

  // SSE: auto-refresh when this record is updated by anyone
  const { lastEvent } = usePageSSE(pageId, tableId ? [String(tableId)] : []);
  const mountedRef = useRef(false);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback((off, replace) => {
    if (!tableId || !rowId) return;
    if (off === 0) { setLoading(true); setError(null); setEntries([]); }
    else           { setMoreLoading(true); }

    apiGet(`/api/audit/record?table_id=${tableId}&row_id=${rowId}&limit=${PAGE_SIZE}&offset=${off}`)
      .then(d => {
        const got = Array.isArray(d.entries) ? d.entries : [];
        setEntries(prev => replace ? got : [...prev, ...got]);
        setTotal(d.total ?? 0);
        setFieldTitles(d.field_titles || {});   // T85-S2: id -> current title (display)
        setOffset(off + PAGE_SIZE);
        setError(null);
      })
      .catch(() => setError(t('history.loadFailed')))
      .finally(() => { setLoading(false); setMoreLoading(false); });
  }, [tableId, rowId, t]);

  // Initial load
  useEffect(() => { load(0, true); }, [load]);

  // SSE-triggered refresh: fires ~800ms after any update to this record
  const sseTimerRef = useRef(null);
  useEffect(() => {
    if (!lastEvent || !tableId || !rowId) return;
    if (Number(lastEvent.table) !== Number(tableId)) return;
    clearTimeout(sseTimerRef.current);
    sseTimerRef.current = setTimeout(() => {
      if (mountedRef.current) load(0, true);
    }, 800);
  }, [lastEvent]); // eslint-disable-line

  // S0: optional title/description from the record-layout config (CommonFields).
  // Falls back to the built-in "Activity" label; titleMode 'off' hides the label.
  const _title     = (config?.title ?? '').trim() || t('history.title');
  const _titleMode = config?.titleMode ?? 'visible';
  const _desc      = (config?.description ?? '').trim();
  const _descMode  = config?.descriptionMode ?? 'visible';

  // Pull every remaining page so the filter sees the whole history (variant C).
  const fetchRemaining = useCallback(async () => {
    if (!tableId || !rowId || loadAllRef.current) return;
    loadAllRef.current = true;
    setFetchingAll(true);
    try {
      let off = entries.length;
      const acc = [];
      let guard = 0;

      while (true) {
        const d = await apiGet(`/api/audit/record?table_id=${tableId}&row_id=${rowId}&limit=${PAGE_SIZE}&offset=${off}`);
        const got = Array.isArray(d.entries) ? d.entries : [];
        acc.push(...got);
        const tot = d.total ?? 0;
        if (d.field_titles) setFieldTitles(d.field_titles);
        off += PAGE_SIZE;
        if (got.length === 0 || off >= tot) { setTotal(tot); break; }
        if (++guard > 500) break;   // hard safety cap (~15k rows)
      }
      if (acc.length) { setEntries(prev => [...prev, ...acc]); setOffset(off); }
    } catch (_) {
      /* keep what we already have — the filter still works on the loaded subset */
    } finally {
      loadAllRef.current = false;
      setFetchingAll(false);
    }
  }, [tableId, rowId, entries.length]);

  // When the box is open and more rows exist (incl. after an SSE refresh resets
  // the list), pull the rest. The ref guard prevents overlapping loops.
  useEffect(() => {
    if (searchOpen && total > entries.length && !loadAllRef.current) fetchRemaining();
  }, [searchOpen, total, entries.length, fetchRemaining]);

  // Filtered view (case-insensitive) across actor name, action, field names and
  // old/new values. Redacted field values are never matched (only a sentinel is
  // present), but the field NAME — which the user can see — stays searchable.
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return entries;
    const ACT = { create: 'created', update: 'updated', delete: 'deleted' };
    return entries.filter(e => {
      const login = e.actor || 'system';
      if ((userMap[login]?.name || e.actor_name || login).toLowerCase().includes(q)) return true;
      if ((ACT[e.action] || e.action || '').toLowerCase().includes(q)) return true;
      const changes = e.changes || {};
      for (const [fkey, diff] of Object.entries(changes)) {
        if (fkey === 'row' || fkey === PRUNED_KEY || fkey === PROVENANCE_KEY || fkey === BUTTON_KEY) continue;
        if ((fieldTitles[fkey] || fkey).toLowerCase().includes(q)) return true;
        if (diff && typeof diff === 'object' && !diff.redacted) {
          if ((_fmtVal(diff.old) || '').toLowerCase().includes(q)) return true;
          if ((_fmtVal(diff.new) || '').toLowerCase().includes(q)) return true;
        }
      }
      const row = changes.row;
      return !!row && typeof row === 'object' && snapshotMatches(row, fieldTitles, q);
    });
  }, [entries, query, userMap, fieldTitles]);

  const closeSearch = useCallback(() => { setSearchOpen(false); setQuery(''); }, []);
  useEscapeKey(closeSearch, searchOpen);

  // Autofocus the box on open.
  useEffect(() => { if (searchOpen) searchInputRef.current?.focus(); }, [searchOpen]);

  // Click-away closes ONLY when empty, so clicking results never dismisses an
  // active filter; an empty open box just tidies itself away.
  useEffect(() => {
    if (!searchOpen) return;
    const onDown = (ev) => {
      if (query.trim()) return;
      if (searchBoxRef.current && !searchBoxRef.current.contains(ev.target)) closeSearch();
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [searchOpen, query, closeSearch]);

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {/* Toolbar */}
      <div className="flex items-center gap-1.5 px-2 py-1.5 shrink-0 border-b border-line">
        <History size={12} className="text-fg-muted shrink-0" title={_titleMode === 'tooltip' ? _title : undefined} />
        {_titleMode !== 'off' && (
          <span className="text-2xs font-semibold text-fg-base">{_title}</span>
        )}
        {!loading && !query.trim() && (
          <span className="text-2xs text-fg-faint">{total} {total === 1 ? 'entry' : 'entries'}</span>
        )}
        {!loading && query.trim() && (
          <span className="text-2xs text-fg-faint">{filtered.length} found</span>
        )}
        <div className="flex-1" />
        {searchOpen ? (
          <div ref={searchBoxRef} className="flex items-center gap-1 shrink-0">
            <input
              ref={searchInputRef}
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder={t('history.filterPlaceholder')}
              className="w-36 text-2xs px-1.5 py-0.5 border border-line rounded-lg outline-none focus:border-accent bg-surface text-fg-base"
            />
            <button
              type="button"
              onClick={closeSearch}
              title={t('history.closeFilter')}
              className="p-0.5 text-fg-faint hover:text-fg-base"
            >
              <X size={12} />
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            title={t('history.filterTitle')}
            className="p-0.5 text-fg-muted hover:text-fg-base shrink-0"
          >
            <Search size={12} />
          </button>
        )}
      </div>
      {_desc && _descMode !== 'off' && (
        /* T269: markdown in the line, PLAIN text in title= — a native tooltip
           cannot render HTML, so raw `**bold**` would leak into it. */
        <p className="text-2xs text-fg-faint px-2 pt-1 shrink-0 truncate" title={stripInlineMd(_desc)}><InlineMd value={_desc} /></p>
      )}

      {/* Body */}
      <div className="flex-1 overflow-y-auto px-2">
        {loading ? (
          <div className="py-8"><Spinner /></div>
        ) : error ? (
          <p className="text-xs text-red-500 py-4 text-center">{error}</p>
        ) : entries.length === 0 ? (
          <p className="text-xs text-fg-faint text-center py-6">{t('history.empty')}</p>
        ) : (
          <>
            {(query.trim() ? filtered : entries).map(e => (
              <EntryRow key={e.id} entry={e} userMap={userMap} fieldTitles={fieldTitles} />
            ))}

            {query.trim() && filtered.length === 0 && !fetchingAll && (
              <p className="text-xs text-fg-faint text-center py-6">{t('history.noMatch')}</p>
            )}

            {fetchingAll && (
              <div className="flex items-center justify-center gap-1 py-2 text-2xs text-fg-faint">
                <span className="inline-block w-3 h-3 border-2 border-line-2 border-t-accent rounded-full animate-spin" />
                Loading full history…
              </div>
            )}

            {!query.trim() && offset < total && (
              <button
                onClick={() => load(offset, false)}
                disabled={moreLoading}
                className="w-full py-2 mt-1 flex items-center justify-center gap-1 text-2xs text-fg-muted hover:text-fg-base disabled:opacity-50"
              >
                {moreLoading
                  ? <span className="inline-block w-3 h-3 border-2 border-line-2 border-t-accent rounded-full animate-spin" />
                  : <ChevronDown size={12} />}
                {t('history.loadMore')}
              </button>
            )}
          </>
        )}
      </div>
    </div>
  );
}
