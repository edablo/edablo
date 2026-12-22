// SPDX-License-Identifier: AGPL-3.0-or-later
// components/NotificationsPanel.jsx
// T49 S3 — the Topbar bell: unread badge + list + mark-read + deep-link, fed by
// the per-user SSE channel (/api/notifications/stream).
//
// Why its own stream and not the page SSE: /api/sse/{pageId} broadcasts a table
// id to everyone on a page — it can address a PAGE, never a PERSON. The
// notification channel is keyed server-side by (tenant, login) taken from the
// session, so a client cannot subscribe to anyone else's. Frames are only a
// nudge ("something arrived"); the list itself always comes from
// GET /api/notifications, which re-applies the recipient filter. A dropped frame
// can therefore delay the badge, never corrupt or leak anything.
//
// Deep-link: clicking a notification dispatches `edablo:open-record` — the same
// public event GlobalSearch / table rows use — so the record opens as a modal on
// whatever page the user is on (RecordHostStack, URL-authoritative).
//
// Not gated on any role or capability: every user has their own notifications.
//
// T142 — notification preferences live in a Settings footer inside this
// dropdown (gear in the header). One place for the whole mail axis: the
// email_enabled master switch (was a bare Mail icon, T49 S6) plus per-kind
// mute checkboxes (`muted_kinds`, backend-ready since S6 — this is only the
// missing control). The kind catalog is FIXED IN CODE (not DISTINCT over the
// table — the user must see kinds they have not received yet); unknown kinds
// already present in muted_kinds (scan rules may carry custom ones) are merged
// in so nothing becomes un-mutable. Prefs gate ONLY the e-mail copy — the
// in-app list is the source of truth and always shows everything.
import { useEffect, useRef, useState, useCallback } from 'react';
import portal from '../utils/portal';
import useOpenRecord from '../hooks/useOpenRecord';   // T1484: through the hook like every other open. These render in the Topbar,
   // OUTSIDE any record surface, so useRecordModalDepth gives 0 -- the same value
   // the old util hard-coded. Behaviour is identical today, and stays correct if
   // this chrome ever moves inside a record surface.
import { showToast } from '../utils/toast';
import { Bell, Mail, CheckCheck, Settings2 } from 'lucide-react';
import {
  getNotifications, markNotificationRead, markAllNotificationsRead,
  getNotifPrefs, setNotifPrefs,
} from '../api/notifications';
import { relTime } from './automations/AutomationRow';
import useEscapeKey from '../hooks/useEscapeKey';
import { useRecordClickPins } from '../hooks/useRecordLayouts';
import { useTranslation } from 'react-i18next';

const ACCENT = 'var(--accent)';

// T142 — the fixed kind catalog (see the header comment). Ids must match what
// producers stamp: notify_assignee -> 'assigned', notification_scan -> 'due'.
const NOTIF_KINDS = [
  { id: 'assigned', label: 'Assignments' },
  { id: 'due',      label: 'Due-date alerts' },
  // T1149 S3: health_scan_sweep announces newly broken fields to owners. Listed
  // here so the MAIL copy can be muted like any other kind -- the in-app list is
  // the source of truth and still shows everything, which matters more for this
  // kind than for the others: muting the mail on a broken-config alert must not
  // be a way to stop knowing.
  { id: 'health',   label: 'Configuration problems' },
  // T1745: `mention` had a PRODUCER but no catalog entry, so the one kind a
  // person is most likely to want quieter was the one kind they could not
  // mute -- while help/realtime/notifications.md listed Mentions among the
  // kinds. The catalog is fixed in code (see the header), so a producer added
  // without a line here is invisible to the mute list by construction; this is
  // that line. router_comments._notify_mentions stamps exactly 'mention', and
  // notify() runs every kind through notif_email.wants_email(), which tests
  // membership of muted_kinds against no allowlist -- so this entry is the
  // whole fix, front to back.
  { id: 'mention',  label: 'Mentions' },
];

export default function NotificationsPanel() {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const openRec = useOpenRecord();
  const [open, setOpen]     = useState(false);
  const [items, setItems]   = useState([]);
  const [unread, setUnread] = useState(0);
  const [prefs, setPrefs]   = useState(null);      // {email_enabled, muted_kinds}
  const [showSettings, setShowSettings] = useState(false);
  const btnRef  = useRef(null);
  const esRef   = useRef(null);
  const [pos, setPos] = useState({ top: 0, right: 0 });
  useEscapeKey(() => setOpen(false), open);

  const refresh = useCallback(async () => {
    try {
      const r = await getNotifications(false, 30);
      if (!r) return;
      setItems(r.items ?? []);
      setUnread(r.unread ?? 0);
    } catch { /* transient — the next nudge/focus refills */ }
  }, []);

  // Initial load + live channel. The stream is a nudge: every frame just
  // refetches the list (single source of truth, server-filtered).
  useEffect(() => {
    refresh();
    let cancelled = false;
    function connect() {
      if (cancelled) return;
      const es = new EventSource('/api/notifications/stream');
      es.addEventListener('notification', () => refresh());
      es.onerror = () => { es.close(); setTimeout(connect, 5000); };
      esRef.current = es;
    }
    connect();
    const onFocus = () => refresh();
    window.addEventListener('focus', onFocus);
    return () => {
      cancelled = true;
      esRef.current?.close();
      window.removeEventListener('focus', onFocus);
    };
  }, [refresh]);

  const toggle = async () => {
    if (!open) {
      const r = btnRef.current?.getBoundingClientRect();
      if (r) setPos({ top: r.bottom + 6, right: Math.max(8, window.innerWidth - r.right) });
      refresh();
      if (!prefs) { try { setPrefs(await getNotifPrefs()); } catch { /* ignore */ } }
    }
    setOpen(o => !o);
  };

  // T1009 S5: a notification deep-link carries no widget setup, so the target
  // table's row-click pin is the only thing that can open the record. No pin =
  // the row still marks itself read, but it does not advertise an open it cannot
  // perform. A table missing from the map is UNKNOWN, not unpinned (T897).
  const clickPins = useRecordClickPins(items.map(n => n.link_table_id));
  const canOpenRecord = (n) => !!(n.link_table_id && n.link_row_id && clickPins[String(n.link_table_id)]);

  const openItem = async (n) => {
    setOpen(false);
    if (!n.read_at) {
      setItems(list => list.map(x => (x.id === n.id ? { ...x, read_at: Date.now() / 1000 } : x)));
      setUnread(u => Math.max(0, u - 1));
      try { await markNotificationRead(n.id); } catch { refresh(); }
    }
    if (!(n.link_table_id && n.link_row_id)) return;
    const tid = String(n.link_table_id);
    const pin = Object.prototype.hasOwnProperty.call(clickPins, tid) ? clickPins[tid] : undefined;
    // T1344: through utils/openRecord.js (T1305), and a click that opens nothing
    // now SAYS SO. It used to fall off the end of this function: the panel closed,
    // the row went read, and no record appeared. The two silent reasons are not
    // the same answer and must not be reported as one (T897): a table absent from
    // the map is still loading, a table present with null genuinely has no
    // row-click pin -- and only the second is anyone's to fix.
    if (pin) openRec({ tableId: tid, rowId: String(n.link_row_id) });
    else showToast(pin === null
      ? 'This table has no record view for row clicks — pin one in Record layouts.'
      : 'The record view is still loading — try again in a moment.', 'info');
  };

  const readAll = async () => {
    setItems(list => list.map(x => (x.read_at ? x : { ...x, read_at: Date.now() / 1000 })));
    setUnread(0);
    try { await markAllNotificationsRead(); } catch { refresh(); }
  };

  // E-mail copy on/off (S6). Server default (no row) = ON, so this toggle is how
  // a user opts OUT; the in-app list is never affected by it.
  const toggleEmail = async () => {
    const next = !(prefs?.email_enabled ?? true);
    setPrefs(p => ({ ...(p ?? { muted_kinds: [] }), email_enabled: next }));
    try { setPrefs(await setNotifPrefs({ email_enabled: next })); }
    catch { try { setPrefs(await getNotifPrefs()); } catch { /* ignore */ } }
  };

  // T142 — per-kind mail mute. Checkbox CHECKED = this kind still mails, so
  // unchecking ADDS the kind to muted_kinds. Optimistic, server echo wins.
  const toggleKind = async (kindId) => {
    const cur = prefs?.muted_kinds ?? [];
    const next = cur.includes(kindId) ? cur.filter(k => k !== kindId) : [...cur, kindId];
    setPrefs(p => ({ ...(p ?? { email_enabled: true }), muted_kinds: next }));
    try { setPrefs(await setNotifPrefs({ muted_kinds: next })); }
    catch { try { setPrefs(await getNotifPrefs()); } catch { /* ignore */ } }
  };

  const emailOn = prefs?.email_enabled ?? true;
  const muted   = prefs?.muted_kinds ?? [];
  // Fixed catalog first, then any muted kind the catalog does not know about
  // (custom scan-rule kinds) so the user can always un-mute it.
  const kinds = [
    ...NOTIF_KINDS,
    ...muted.filter(id => !NOTIF_KINDS.some(k => k.id === id)).map(id => ({ id, label: id })),
  ];

  return (
    <div className="relative flex items-center">
      <button type="button" ref={btnRef} onClick={toggle}
        title={unread > 0 ? tc('chrome.notificationsUnread', { count: unread }) : tc('chrome.notifications')}
        aria-label={tc('chrome.notifications')}
        className="relative flex-shrink-0 p-1.5 rounded-lg text-fg-muted hover:text-fg hover:bg-surface-2 transition-colors">
        <Bell size={16} />
        {unread > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-[14px] h-[14px] px-[3px] rounded-full text-2xs font-semibold flex items-center justify-center border"
                style={{ background: ACCENT, color: 'var(--surface)', borderColor: 'var(--surface)' }}>
            {unread > 9 ? '9+' : unread}
          </span>
        )}
      </button>

      {open && portal(
        <>
          <div className="fixed inset-0" style={{ zIndex: 199 }} onClick={() => setOpen(false)} />
          <div className="fixed w-80 max-h-[26rem] overflow-auto bg-popover border border-line rounded-xl shadow-menu py-1"
               style={{ top: pos.top, right: pos.right, zIndex: 200 }}>
            <div className="flex items-center gap-2 px-3 py-1">
              <span className="flex-1 text-2xs font-medium text-fg-faint uppercase tracking-wide">{tc('chrome.notifications')}</span>
              {unread > 0 && (
                <button type="button" onClick={readAll} title={tc('chrome.markAllRead')}
                  className="p-1 rounded-lg text-fg-muted hover:text-fg hover:bg-surface-2 transition-colors">
                  <CheckCheck size={14} />
                </button>
              )}
              <button type="button" onClick={() => setShowSettings(s => !s)}
                title={tc('chrome.notificationSettings')}
                className={'p-1 rounded-lg transition-colors ' + (showSettings
                  ? 'text-fg bg-surface-2'
                  : 'text-fg-muted hover:text-fg hover:bg-surface-2')}>
                <Settings2 size={14} />
              </button>
            </div>

            {items.length === 0 && (
              <div className="px-3 py-3 text-sm text-fg-faint">Nothing yet.</div>
            )}

            {items.map(n => (
              <button key={n.id} type="button" onClick={() => openItem(n)}
                title={canOpenRecord(n) ? 'Open the record' : undefined}
                className="w-full flex items-start gap-2 px-3 py-2 text-left hover:bg-surface-2 transition-colors"
                style={{ borderLeft: '3px solid ' + (n.read_at ? 'transparent' : ACCENT) }}>
                <div className="flex-1 min-w-0">
                  <div className={'text-sm truncate ' + (n.read_at ? 'text-fg-muted' : 'text-fg font-medium')}>
                    {n.title}
                  </div>
                  {n.body && <div className="text-2xs text-fg-faint truncate">{n.body}</div>}
                </div>
                {relTime(n.created_at * 1000) && (
                  <span className="text-2xs text-fg-faint flex-shrink-0 mt-0.5">{relTime(n.created_at * 1000)}</span>
                )}
              </button>
            ))}

            {showSettings && (
              <div className="border-t border-line mt-1 px-3 pt-2 pb-2">
                <label className="flex items-center gap-2 text-sm text-fg cursor-pointer select-none">
                  <input type="checkbox" className="accent-accent"
                         checked={emailOn} onChange={toggleEmail} />
                  <Mail size={14} className="text-fg-muted flex-shrink-0" />
                  <span>E-mail copies</span>
                </label>
                <div className="mt-1.5 mb-1 text-2xs text-fg-faint">
                  Kinds that also send an e-mail:
                </div>
                <div className="flex flex-col gap-1">
                  {kinds.map(k => (
                    <label key={k.id}
                      className={'flex items-center gap-2 pl-5 text-sm select-none ' +
                        (emailOn ? 'text-fg cursor-pointer' : 'text-fg-faint cursor-default')}>
                      <input type="checkbox" className="accent-accent"
                             disabled={!emailOn}
                             checked={!muted.includes(k.id)}
                             onChange={() => toggleKind(k.id)} />
                      <span className="truncate">{k.label}</span>
                    </label>
                  ))}
                </div>
                <div className="mt-1.5 text-2xs text-fg-faint">
                  The in-app list always shows everything.
                </div>
              </div>
            )}
          </div>
        </>, document.body
      )}
    </div>
  );
}
