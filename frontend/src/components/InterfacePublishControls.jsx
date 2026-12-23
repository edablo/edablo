// SPDX-License-Identifier: AGPL-3.0-or-later
// components/InterfacePublishControls.jsx
// T59-S5: unified interface "Publish & versions" control -- ONE button (MonitorUp)
// opening a modal for the INTERFACE config. Folds together:
//   * publish draft -> live with title + note (S1)
//   * version history, newest-first, current live marked LIVE (S2)
//   * one-click append-only rollback to any past version (S3)
// Replaces the old small Publish popover AND the standalone VersionHistory clock
// button (both retired).
// Self-gated (designer + interface_namespaced); the server enforces too.

import { useState, useEffect, useCallback } from 'react';
import { MonitorUp, X, RotateCcw, Loader2, CircleDot, AlertTriangle } from 'lucide-react';
import { DESIGNER_BLUE, DESIGNER_BLUE_LIGHT } from '../constants';
import { useAuth } from '../context/AuthContext';
import { canDesign } from '../utils/roles';
import { apiGet, apiPost } from '../api/client';
import DeletedTableFiles from './DeletedTableFiles';   // T2550
import ClosedTablesWarning from './ClosedTablesWarning';   // T2561
import useEscapeKey from '../hooks/useEscapeKey';
import { flushPendingPageSave } from '../state/pendingPageSave';
import { showToast } from '../utils/toast';   // T1859: report page deletes
import { refreshHealthIssues } from '../hooks/useFieldIssues';   // T1284: a publish is what resolves a "Publish" row

// T1859 S2: pages queued by a nav delete went with this publish. Report what the
// server says happened -- a skipped page is still there, as an unlinked page.
function reportPageDeletes(pd) {
  if (!pd || !(pd.deleted?.length || pd.skipped?.length)) return;
  const n = pd.deleted.length, k = pd.skipped.length;
  showToast(`Published · ${n} ${n === 1 ? 'page' : 'pages'} deleted` + (k ? `, ${k} skipped (still unlinked)` : ''),
    k ? 'error' : 'success');
}

const LIVE_GREEN = '#16a34a';

function relAgo(ms) {
  const s = Math.round(ms / 1000);
  if (s < 60) return 'just now';
  const m = Math.round(s / 60); if (m < 60) return `${m}m ago`;
  const h = Math.round(m / 60); if (h < 24) return `${h}h ago`;
  const d = Math.round(h / 24); if (d < 30) return `${d}d ago`;
  const mo = Math.round(d / 30); if (mo < 12) return `${mo}mo ago`;
  return `${Math.round(mo / 12)}y ago`;
}
function fmtWhen(entry) {
  const ms = entry?.created_ms || (entry?.timestamp ? Date.parse(entry.timestamp) : NaN);
  if (!ms || Number.isNaN(ms)) return null;
  const d = new Date(ms);
  return {
    abs: d.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }),
    rel: relAgo(Date.now() - ms),
  };
}

// Compact, human "what changed in this publish" segments, derived from the
// server-computed `changes` summary (which pages / sidebar / layouts / forms /
// cards differ from the previous version). Page names come from the sidebar.
// Returns null when there is nothing to show (initial version, or a no-op
// promotion that touched no file).
// T2041: layouts / forms / cards arrive as table ids (their files are keyed by
// table); `tableNames` ({id: name}, from the same endpoint) turns them into the
// table's name. A table the tenant no longer has keeps its id.
function changeSegments(ch, tableNames = {}) {
  if (!ch || ch.initial) return null;
  const list = (arr, one, many) => `${arr.length === 1 ? one : many}: ${arr.join(', ')}`;
  const named = arr => arr.map(id => tableNames[id] || `#${id}`);
  const segs = [];
  if (ch.pages && ch.pages.length)     segs.push(list(ch.pages, 'Page', 'Pages'));
  if (ch.sidebar)                       segs.push('Navigation');
  if (ch.layouts && ch.layouts.length) segs.push(list(named(ch.layouts), 'Record layout', 'Record layouts'));
  if (ch.forms && ch.forms.length)     segs.push(list(named(ch.forms), 'Form', 'Forms'));
  if (ch.cards && ch.cards.length)     segs.push(list(named(ch.cards), 'Card', 'Cards'));
  return segs.length ? segs : null;
}

// T2165: WHAT changed inside each item -- the server-described list (widgets,
// sections, navigation entries; for a per-table item also the pages showing that
// table, since those are the changes that reach beyond one page). The file-level
// segments above stay as the fallback when the list is unavailable.
const KIND_LABEL = { page: 'Page', layout: 'Record layout', form: 'Form', card: 'Card', nav: 'Navigation' };
const STATUS_LABEL = { added: 'new', removed: 'removed' };
const AFFECTS_MAX = 6;

function ChangeDetails({ items, tableNames = {} }) {
  if (!Array.isArray(items) || !items.length) return null;
  return (
    <ul className="flex flex-col gap-2">
      {items.map(it => {
        const perTable = it.kind === 'layout' || it.kind === 'form' || it.kind === 'card';
        const name = it.kind === 'page' ? it.label : perTable ? (tableNames[it.id] || `#${it.id}`) : null;
        const used = Array.isArray(it.used_on) ? it.used_on : [];
        const more = used.length - AFFECTS_MAX;
        return (
          <li key={`${it.kind}:${it.id}`} className="text-2xs leading-snug break-words">
            <div className="text-fg font-medium">
              {KIND_LABEL[it.kind] || it.kind}{name ? `: ${name}` : ''}
              {STATUS_LABEL[it.status] && <span className="font-normal text-fg-muted"> ({STATUS_LABEL[it.status]})</span>}
            </div>
            {perTable && used.length > 0 && (
              <div className="text-fg-muted">
                Affects pages: {used.slice(0, AFFECTS_MAX).join(', ')}{more > 0 ? ` +${more} more` : ''}
              </div>
            )}
            {(it.lines || []).map((ln, i) => (
              <div key={i} className="text-fg-muted pl-2">{'· '}{ln}</div>
            ))}
          </li>
        );
      })}
    </ul>
  );
}

// The "Changed: ..." line of one version row plus its Details. What a version
// changed against the one before it is fetched when the row is opened and belongs
// to that row alone, so the list lives and dies with it (the rows unmount with the
// dialog, which is what keeps a later open from showing a stale answer).
function VersionChanges({ versionId, segs, tableNames, onTableNames }) {
  const [shown, setShown] = useState(false);
  const [data, setData] = useState(null);   // null | {loading} | {items} | {err}

  const toggle = () => {
    setShown(s => !s);
    if (data && !data.err) return;
    setData({ loading: true });
    apiGet(`/api/interface/versions/${encodeURIComponent(versionId)}/changes`)
      .then(r => {
        setData({ items: Array.isArray(r?.details) ? r.details : [] });
        if (r?.table_names) onTableNames(r.table_names);
      })
      .catch(e => setData({ err: e?.message || 'Could not load the details' }));
  };

  return (
    <>
      <div className="text-2xs text-fg-muted opacity-80 mt-1 leading-snug break-words">
        <span className="opacity-60">Changed: </span>{segs.join(' · ')}{' '}
        <button type="button" onClick={toggle} className="underline hover:text-fg">
          {shown ? 'Hide details' : 'Details'}
        </button>
      </div>
      {shown && (!data || data.loading) && <div className="text-2xs text-fg-muted mt-1.5">Loading…</div>}
      {shown && data?.err && <div className="text-2xs text-fg-muted mt-1.5">{data.err}</div>}
      {shown && data?.items && (data.items.length
        ? <div className="mt-1.5 pl-2 border-l border-line"><ChangeDetails items={data.items} tableNames={tableNames} /></div>
        : <div className="text-2xs text-fg-muted mt-1.5">No details for this version.</div>)}
    </>
  );
}

// T834 S2: why a publish was refused, in the designer's own terms. A 409 is the
// backend cross-page clobber guard — a data-level conflict no retry can clear —
// so the wording points at the fix instead of suggesting "try again".
function saveFailureReason(status) {
  if (status === 409) return 'Nothing published: this page config declares a different page ID, so your last edit was never saved. Reload the page, then publish.';
  // T862: the same conflict caught client-side — the last edit belonged to a
  // different page and was discarded, so the draft is missing it either way.
  if (status === 'stale') return 'Nothing published: your last edit belonged to a different page and was discarded. Reload the page, then publish.';
  if (status === 403) return 'Nothing published: your last edit was rejected (you cannot edit this interface).';
  const code = (status && status !== 'unknown' && status !== 'network') ? ` (error ${status})` : '';
  return `Nothing published: your last edit could not be saved${code}. Publishing now would push a draft without it.`;
}

// The restore confirmation of one version row. Its options and its error exist only
// while the row is asking, so they live and die with this box.
function RestoreConfirm({ versionId, onDone, onRestored }) {
  const [resetDraft, setResetDraft] = useState(false);
  const [force, setForce] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);

  const confirm = () => {
    setBusy(true); setErr(null);
    apiPost(`/api/interface/versions/${encodeURIComponent(versionId)}/rollback`, { reset_draft: resetDraft, force })
      .then(() => { onDone(); return onRestored(); })
      .catch(e => setErr(e?.message || 'Restore failed'))
      .finally(() => setBusy(false));
  };

  return (
    <div className="border border-line rounded-xl p-3 mt-2">
      <div className="text-2xs text-fg-muted mb-2 leading-snug">
        Makes this version live for all users and saves it as a new
        version. It never deletes newer versions — you can always roll forward again.
      </div>
      <label className="flex items-center gap-2 text-2xs text-fg-muted mb-1.5 cursor-pointer select-none">
        <input type="checkbox" checked={resetDraft} onChange={e => setResetDraft(e.target.checked)}
               style={{ accentColor: DESIGNER_BLUE, width: 13, height: 13 }} />
        <span>Also reset my draft to this version (reload to see it in the editor).</span>
      </label>
      <div className="text-2xs text-fg-2 mb-2 pl-5 leading-snug" data-restore-draft-note>
        {resetDraft
          ? 'Your draft becomes this version. Changes you have not published are lost.'
          : 'Your draft stays as it is. It still holds the changes you are taking back now, and the next Publish makes them live again.'}
      </div>
      <label className="flex items-center gap-2 text-2xs text-fg-muted mb-2 cursor-pointer select-none">
        <input type="checkbox" checked={force} onChange={e => setForce(e.target.checked)}
               style={{ accentColor: DESIGNER_BLUE, width: 13, height: 13 }} />
        <span>Force refresh — reload users now (behind a blur).</span>
      </label>
      {err && <div className="text-2xs text-red-500 mb-2">{err}</div>}
      <div className="flex justify-end gap-2">
        <button onClick={onDone} disabled={busy}
          className="px-2.5 py-1 text-xs rounded-lg text-fg-muted hover:bg-surface-2 disabled:opacity-60">
          Cancel
        </button>
        <button onClick={confirm} disabled={busy}
          className="px-2.5 py-1 text-xs rounded-lg text-white font-semibold flex items-center gap-1.5 disabled:opacity-60"
          style={{ background: DESIGNER_BLUE }}>
          {busy && <Loader2 size={12} className="animate-spin" />}
          Confirm restore
        </button>
      </div>
    </div>
  );
}

// T2179: widgets that would go live with no data source. A warning, not a
// block (the direction on the ticket): the designer may still publish.
function SourcelessWarning({ pages }) {
  if (!pages || !pages.length) return null;
  const n = pages.reduce((a, p) => a + p.widgets.length, 0);
  return (
    <div className="mb-3 rounded-lg bg-warn-bg px-2.5 py-2 text-2xs text-fg-2 leading-snug">
      <div className="flex items-center gap-1.5 font-semibold text-warn mb-1">
        <AlertTriangle size={12} />
        {`${n} ${n === 1 ? 'widget has' : 'widgets have'} no data source`}
      </div>
      <div className="mb-1">Users will see &ldquo;Select a data source&rdquo; in place of these. You can still publish.</div>
      {pages.map(p => (
        <div key={p.id} className="break-words">
          <span className="font-medium text-fg">{p.label}:</span> {p.widgets.join(', ')}
        </div>
      ))}
    </div>
  );
}

/** What users would meet after this publish: warnings, never a block. */
function DraftWarnings({ notes, onChanged }) {
  return (
    <>
      <SourcelessWarning pages={notes.sourceless ?? []} />
      <ClosedTablesWarning data={notes.closed} onChanged={onChanged} />
    </>
  );
}

export default function InterfacePublishControls() {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);

  // Dirty badge on the button (cheap server-side draft<->live diff).
  const [dirty, setDirty] = useState(false);
  const [draftChanges, setDraftChanges] = useState(null); // {pages,sidebar,layouts,forms,cards}
  const [tableNames, setTableNames] = useState({});       // T2041: {tableId: name} for layouts/forms/cards

  // Publish form.
  const [title, setTitle] = useState('');
  const [comment, setComment] = useState('');
  const [forceRefresh, setForceRefresh] = useState(false);
  const [pubBusy, setPubBusy] = useState(false);
  const [pubErr, setPubErr] = useState(null);

  // Version list.
  const [versions, setVersions] = useState([]);
  const [listLoading, setListLoading] = useState(false);
  const [listErr, setListErr] = useState(null);

  // Rollback confirm (one row at a time).
  const [rbId, setRbId] = useState(null);

  useEscapeKey(() => setOpen(false), open);   // Escape closes; backdrop handles click-outside

  // T2165: the described change list of the draft, asked for only while the dialog is open.
  const [draftDetails, setDraftDetails] = useState(null);
  // T2179: draft widgets with no data source (a warning); T2550: what deleted tables left behind.
  const [notes, setNotes] = useState({});

  const designerOfNamespaced = canDesign(user) && !!user?.interface_namespaced;

  // `withDetails` is the open dialog asking; the badge refresh stays the cheap
  // hash compare and leaves the list it did not ask for untouched.
  const refreshStatus = useCallback((withDetails = false) => {
    return apiGet('/api/interface/status' + (withDetails ? '?details=1' : '')).then(s => {
      setDirty(!!s?.draft_dirty);
      setDraftChanges(s?.changes || null);
      if (withDetails) setDraftDetails(Array.isArray(s?.details) ? s.details : null);
      if (withDetails) setNotes({ sourceless: s?.sourceless, deletedTables: s?.deleted_tables, closed: s?.closed_tables });
      if (s?.table_names) setTableNames(n => ({ ...n, ...s.table_names }));
    }).catch(() => {});
  }, []);

  const refreshVersions = useCallback(() => {
    setListLoading(true); setListErr(null);
    return apiGet('/api/interface/versions')
      .then(r => {
        setVersions(Array.isArray(r?.versions) ? r.versions : []);
        if (r?.table_names) setTableNames(n => ({ ...n, ...r.table_names }));
      })
      .catch(e => setListErr(e?.message || 'Failed to load versions'))
      .finally(() => setListLoading(false));
  }, []);

  // Pull the dirty flag on mount so the button can signal unpublished changes.
  useEffect(() => {
    if (!designerOfNamespaced) return;
    refreshStatus();
  }, [designerOfNamespaced, refreshStatus]);

  // Re-check the dirty flag whenever an interface-config draft mutation lands, so
  // the Publish badge lights up immediately -- not only on mount or when the modal
  // is opened. Sidebar saves/reorders dispatch edablo:menu-changed (SidebarSetupModal);
  // other interface editors (page configs, layouts, forms) can opt in by dispatching
  // the canonical edablo:interface-draft-changed. Both just re-query the cheap status.
  useEffect(() => {
    if (!designerOfNamespaced) return;
    const onChanged = () => { refreshStatus(open); };
    window.addEventListener('edablo:menu-changed', onChanged);
    window.addEventListener('edablo:interface-draft-changed', onChanged);
    return () => {
      window.removeEventListener('edablo:menu-changed', onChanged);
      window.removeEventListener('edablo:interface-draft-changed', onChanged);
    };
  }, [designerOfNamespaced, refreshStatus, open]);

  // Any designer of a namespaced tenant may publish/rollback their own interface.
  if (!designerOfNamespaced) return null;

  const openModal = () => {
    setOpen(true);
    setPubErr(null); setRbId(null);
    refreshStatus(true);
    refreshVersions();
  };

  const canPublish = !pubBusy;   // title is optional — a dirty draft can always be published

  const publish = async () => {
    if (!canPublish) return;
    setPubBusy(true); setPubErr(null);
    try {
      // Flush any debounced page-config save FIRST so publish promotes the latest
      // draft, never one caught mid-debounce (the post-publish blank-columns race).
      // T834 S2: and when that write FAILED, stop here. Publishing would copy a
      // draft missing the edit still visible on the designer's screen and report
      // success — the same silent loss as the blank-columns race, one layer down.
      const flushed = await flushPendingPageSave();
      if (flushed && flushed.ok === false) {
        setPubErr(saveFailureReason(flushed.status));
        return;
      }
      reportPageDeletes((await apiPost('/api/interface/publish', { force: forceRefresh, title: title.trim(), comment: comment.trim() }))?.page_deletes);
      setTitle(''); setComment(''); setForceRefresh(false); setDirty(false);
      // T1284 (the maintainer: "mam publish zrobiony ale dalej tak wyglada warnings").
      // Publishing is the ONE action that resolves a Health row marked "Publish"
      // -- the two copies are identical again -- so it is the worst moment for
      // the list to keep showing the state from before. Deliberately NOT
      // signalInterfaceDirty(): that one means "there are UNPUBLISHED changes"
      // and lights the Publish badge, which is the opposite of what just
      // happened. Ask the scan directly.
      refreshHealthIssues();
      await refreshVersions();
      await refreshStatus();
      setOpen(false);
    } catch (e) {
      setPubErr(e?.message || 'Publish failed');
    } finally {
      setPubBusy(false);
    }
  };

  // When there are unpublished interface changes, make the Publish button a
  // solid blue block (filled bg + white label) so it clearly stands out --
  // not just a blue-outlined icon. Clean state stays a neutral outline.
  const accentStyle = dirty
    ? { background: DESIGNER_BLUE, borderColor: DESIGNER_BLUE, color: '#ffffff' /* edablo-lint-allow-literal (white on designer blue) */ }
    : undefined;

  return (
    <div className="flex items-center flex-shrink-0">{/* T2223: was hidden below sm -- Publish must be reachable on a phone */}
      <button onClick={openModal}
        title={dirty
          ? 'You have unpublished interface changes — open to publish'
          : 'Publish interface & view version history'}
        style={accentStyle}
        className={
          'flex items-center gap-1 px-2.5 py-[3px] rounded-lg text-2xs font-medium transition-all border ' +
          (dirty
            ? 'border-transparent text-white shadow-sm hover:brightness-95'
            : 'border-line text-fg-muted hover:bg-surface-2 hover:text-fg')
        }>
        <MonitorUp size={14} />
        <span>Publish</span>
      </button>

      {open && (
        // T2258: anchored to the top with a fixed height, so the dialog (and the
        // Publish button) does not move when the version history finishes loading.
        <div className="fixed inset-0 z-[100] flex items-start justify-center"
          style={{ background: 'rgba(0,0,0,0.35)', paddingTop: '6vh' }}
          onClick={() => setOpen(false)}>
          <div onClick={e => e.stopPropagation()}
            className="bg-popover border border-line rounded-2xl shadow-modal flex flex-col"
            style={{ width: 'min(680px, var(--overlay-max-w))', height: '88vh' }}>

            {/* Header */}
            <div className="flex items-center justify-between px-5 py-3 border-b border-line flex-shrink-0">
              <span className="text-sm font-semibold text-fg flex items-center gap-2">
                <MonitorUp size={14} /> Publish interface
              </span>
              <button onClick={() => setOpen(false)}
                className="w-7 h-7 flex items-center justify-center rounded-lg text-fg-muted hover:bg-surface-2 transition-colors">
                <X size={16} />
              </button>
            </div>

            <div className="flex-1 min-h-0 overflow-y-auto p-5">
              {/* Publish draft -> live (only when there is something to publish) */}
              {dirty ? (
                <div className="border border-line rounded-xl p-3 mb-5" style={{ background: DESIGNER_BLUE_LIGHT }}>
                  {/* T2261: the Publish button sits in the first row, above anything that
                      loads later (change details), so it never moves once the dialog is open. */}
                  <div className="mb-2 flex items-center justify-between gap-3">
                    <div className="text-xs font-semibold text-fg flex items-center gap-1.5">
                      <span className="inline-block w-1.5 h-1.5 rounded-full" style={{ background: DESIGNER_BLUE }} />
                      You have unpublished changes
                    </div>
                    <button onClick={publish} disabled={pubBusy}
                      className="px-3 py-1.5 text-xs rounded-lg text-white font-semibold flex items-center gap-1.5 flex-shrink-0 disabled:opacity-60 disabled:cursor-not-allowed"
                      style={{ background: DESIGNER_BLUE }}>
                      {pubBusy && <Loader2 size={12} className="animate-spin" />}
                      Publish to all users
                    </button>
                  </div>
                  {pubErr && <div className="text-2xs text-red-500 mb-2">{pubErr}</div>}
                  <DraftWarnings notes={notes} onChanged={refreshStatus} />
                  {(() => {
                    if (draftDetails && draftDetails.length) {
                      return (
                        <div className="mb-3 pb-2.5 border-b border-line">
                          <div className="text-2xs font-semibold text-fg-muted mb-1.5">What this publish changes</div>
                          <div className="overflow-y-auto pr-1" style={{ maxHeight: '36vh' }}>
                            <ChangeDetails items={draftDetails} tableNames={tableNames} />
                          </div>
                        </div>
                      );
                    }
                    const segs = changeSegments(draftChanges, tableNames);
                    return segs ? (
                      <div className="text-2xs text-fg-muted mb-3 pb-2.5 border-b border-line leading-snug break-words">
                        {segs.join(' · ')}
                      </div>
                    ) : null;
                  })()}
                  <label className="block text-2xs font-medium text-fg-muted mb-1">
                    Title <span className="font-normal opacity-70">(optional)</span>
                  </label>
                  <input autoFocus type="text" value={title} maxLength={120}
                    onChange={e => setTitle(e.target.value)}
                    onKeyDown={e => { if (e.key === 'Enter' && canPublish && !pubBusy) publish(); }}
                    placeholder="What changed in this publish?"
                    className="w-full mb-2 px-2 py-1 text-xs rounded-lg bg-transparent text-fg border border-line placeholder:text-fg-muted focus:outline-none focus:border-fg-muted" />
                  <label className="block text-2xs font-medium text-fg-muted mb-1">
                    Description <span className="font-normal opacity-70">(optional)</span>
                  </label>
                  <textarea value={comment} rows={2} maxLength={500}
                    onChange={e => setComment(e.target.value)}
                    placeholder="Add more detail for the version history…"
                    className="w-full mb-3 px-2 py-1 text-xs rounded-lg bg-transparent text-fg border border-line placeholder:text-fg-muted focus:outline-none focus:border-fg-muted resize-none leading-snug" />
                  <label className="flex items-center gap-2 text-2xs text-fg-muted cursor-pointer select-none">
                    <input type="checkbox" checked={forceRefresh} onChange={e => setForceRefresh(e.target.checked)}
                           style={{ accentColor: DESIGNER_BLUE, width: 13, height: 13 }} />
                    <span>Force refresh — reload users now (behind a blur), not on their next navigation.</span>
                  </label>
                </div>
              ) : (
                <div className="text-xs text-fg-muted mb-5 flex items-center gap-2 px-1">
                  <CircleDot size={14} style={{ color: LIVE_GREEN }} />
                  Your draft is live — no unpublished changes.
                </div>
              )}

              <DeletedTableFiles tables={notes.deletedTables} onRemoved={() => refreshStatus(true)} />
              {/* Version history (newest-first; the newest entry == current live) */}
              <div className="text-2xs font-semibold text-fg-muted uppercase tracking-wide mb-2">Version history</div>
              {listLoading && <div className="text-xs text-fg-muted py-4 text-center">Loading…</div>}
              {listErr && <div className="text-xs text-red-500 py-2">{listErr}</div>}
              {!listLoading && !listErr && versions.length === 0 && (
                <div className="text-xs text-fg-muted py-4 text-center leading-snug">
                  No versions yet. Publish your interface to create the first one.
                </div>
              )}
              <div className="flex flex-col">
                {versions.map((v, i) => {
                  const isLive = i === 0;
                  const t = fmtWhen(v);
                  const confirming = rbId === v.version_id;
                  const segs = changeSegments(v.changes, tableNames);
                  const isInitial = !!v.changes?.initial;
                  return (
                    <div key={v.version_id} className={'py-3 ' + (i < versions.length - 1 ? 'border-b border-line' : '')}>
                      <div className="flex items-start gap-3">
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            {isLive && (
                              <span className="text-2xs font-bold flex items-center gap-1" style={{ color: LIVE_GREEN }}>
                                <CircleDot size={12} /> LIVE
                              </span>
                            )}
                            <span className="text-xs font-medium text-fg truncate">{v.title || 'Untitled version'}</span>
                          </div>
                          {v.comment && (
                            <div className="text-2xs text-fg-muted mt-0.5 whitespace-pre-wrap break-words leading-snug">{v.comment}</div>
                          )}
                          {isInitial ? (
                            <div className="text-2xs text-fg-muted opacity-60 mt-1">First published version</div>
                          ) : segs ? (
                            <VersionChanges versionId={v.version_id} segs={segs} tableNames={tableNames}
                              onTableNames={names => setTableNames(n => ({ ...n, ...names }))} />
                          ) : null}
                          <div className="text-2xs text-fg-muted opacity-70 mt-1">
                            {v.author_name || v.author_email || 'unknown'}{t && <> · {t.abs} · <span className="opacity-80">{t.rel}</span></>}
                          </div>
                        </div>
                        {!isLive && !confirming && (
                          <button onClick={() => setRbId(v.version_id)}
                            className="flex-shrink-0 flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors hover:bg-surface-2"
                            style={{ borderColor: DESIGNER_BLUE, color: DESIGNER_BLUE }}>
                            <RotateCcw size={12} /> Restore
                          </button>
                        )}
                      </div>
                      {confirming && (
                        <RestoreConfirm versionId={v.version_id} onDone={() => setRbId(null)}
                          onRestored={() => refreshVersions().then(() => refreshStatus(true))} />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
