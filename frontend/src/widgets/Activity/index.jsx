// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Activity/index.jsx — T1537: the page-wide activity stream.
//
// "Who changed what, where, and when" across several tables — the one screen the
// record-level History widget cannot give, because it answers for a single row.
// Data comes from GET /api/audit/tables, which redacts PER TABLE (see
// backend/router_audit.py: one blocked set reused across tables is a leak that
// renders perfectly) and returns only ROW actions, never admin ones.
//
// The row renderers are IMPORTED from HistoryWidget, not copied: both surfaces
// read the same audit payload, so a second copy would be a second place for the
// {redacted:true} sentinel to be handled differently — and that difference would
// be invisible until it showed a value it should not.
//
// config keys: tableIds[], window ('today'|'7d'|'30d'), limit, showRowEvents,
//   actor, plus the CommonFields chrome.

import { useState, useEffect, useMemo, useCallback, useContext } from 'react';
import { RefreshCw } from 'lucide-react';
import { apiGet } from '../../api/client';
import { PageIdContext } from '../../context/PageIdContext';
import WidgetHeader from '../../components/WidgetHeader';
import { HEADING_SIZE } from '../../utils/textSizes';
import { ViewState } from '../../components/WidgetStates';
import { openRecordDetail } from '../../utils/openRecord';
import { useRecordClickPins } from '../../hooks/useRecordLayouts';
import { EMPTY_LIST } from '../../utils/stableEmpty';   // KL-698: a literal [] default is a new reference every render
import { ActionBadge, FieldDiff, ActorAvatar, relTime } from '../recordWidgets/HistoryWidget';
import { describeEntry, summaryFor, sinceFor, WINDOWS } from './activityModel';
import { useTranslation } from 'react-i18next';

export default function ActivityWidget({ config = {} }) {
  const { t: tc } = useTranslation('common');   // T2295: chrome labels
  const {
    tableIds = EMPTY_LIST,
    window: win = '7d',
    limit = 50,
    showRowEvents = true,
    actor: actorFilter = '',
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;

  const pageId = useContext(PageIdContext);

  const [entries, setEntries] = useState(EMPTY_LIST);
  const [titles, setTitles] = useState(null);
  const [users, setUsers] = useState(null);
  const [state, setState] = useState('idle');   // idle | loading | ready | error
  const [err, setErr] = useState(null);

  const ids = useMemo(
    () => [...new Set((tableIds || []).map(Number).filter(Boolean))],
    [tableIds],
  );

  const load = useCallback(async () => {
    if (!ids.length) { setState('idle'); return; }
    setState('loading'); setErr(null);
    try {
      const qs = `ids=${ids.join(',')}&since=${encodeURIComponent(sinceFor(win))}&limit=${actorFilter ? 200 : limit}${actorFilter ? `&actor=${encodeURIComponent(actorFilter)}` : ''}`;   // T2617: the server filters by person, the browser may not know the login
      const d = await apiGet(`/api/audit/tables?${qs}`);
      setEntries(d?.entries || EMPTY_LIST);
      setTitles(d?.field_titles || {});
      setState('ready');
    } catch (e) {
      // T1537 / DoD 11: a NETWORK failure must not read as "pick a table". The
      // two are different problems for different people -- one is the panel being
      // unreachable, the other is a widget nobody finished setting up.
      setErr(e?.status ? `Could not load the activity (HTTP ${e.status}).`
                       : 'Could not reach the panel. Check the connection and try again.');
      setState('error');
    }
  }, [ids, win, limit, actorFilter]);

  useEffect(() => { load(); }, [load]);

  // Display names: audit_log stores the LOGIN, the same resolution HistoryWidget
  // does. Failure here is cosmetic, so it never blocks the list.
  useEffect(() => {
    let alive = true;
    apiGet('/api/auth/users-map')
      .then(m => { if (alive) setUsers(m?.map || {}); })
      .catch(() => { if (alive) setUsers({}); });
    return () => { alive = false; };
  }, []);

  const rows = useMemo(() => {
    const out = [];
    for (const e of entries) {
      if (!showRowEvents && e.action !== 'update') continue;
      const d = describeEntry(e, (titles || {})[String(e.table_id)]);
      if (d.detail === 'same') continue;
      out.push({ e, d });
      if (out.length >= limit) break;
    }
    return out;
  }, [entries, showRowEvents, titles, limit]);

  // T2385 (the maintainer 2026-12-15): a click opens the record in the layout assigned to ITS table
  // (the row-click pin, the rule Raw Data, search and notifications already follow), not one
  // layout for every table of the stream. No pin on that table = the row does not look clickable.
  // A table missing from the map is UNKNOWN (still loading), not unpinned (T897).
  const pins = useRecordClickPins(rows.map(({ e }) => e.table_id));
  const canOpen = (e) => !!(e.table_id != null && e.row_id != null && pins[String(e.table_id)]);
  const open = (e) => {
    if (!canOpen(e)) return;
    openRecordDetail({ tableId: e.table_id, rowId: e.row_id, pageId });
  };

  // WidgetHeader takes neither `right` nor `headingSize` -- it maps the heading
  // size through titleClassName, the way every other widget does, and has no slot
  // for an action. Passing them anyway is silent: React drops unknown props, so
  // the refresh button simply did not exist and nothing said so. Found by clicking
  // the widget on a real page, which is the only place that failure is visible.
  const header = (
    <WidgetHeader
      title={title} titleMode={titleMode} titleIcon={titleIcon} align={align}
      titleClassName={'font-semibold text-fg leading-tight ' + (HEADING_SIZE[headingSize] ?? 'text-sm')}
      description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon} />
  );

  let body;
  if (!ids.length) {
    body = <ViewState>Activity — open settings and pick the tables to watch</ViewState>;
  } else if (state === 'loading' && !entries.length) {
    body = <ViewState>Loading the activity…</ViewState>;
  } else if (state === 'error') {
    body = <ViewState className="text-danger">{err}</ViewState>;
  } else if (!rows.length) {
    const w = WINDOWS.find(x => x.value === win) || WINDOWS[1];
    body = <ViewState>{`Nothing happened in this window (${w.label.toLowerCase()})`}</ViewState>;
  } else {
    body = (
      <ul className="divide-y divide-line overflow-y-auto h-full">
        {rows.map(({ e, d }) => {
          const who = (users && users[e.actor]) || null;
          const clickable = canOpen(e);
          return (
            <li key={e.id}
                data-tap={clickable ? '' : undefined}
                onClick={clickable ? () => open(e) : undefined}
                className={'flex gap-2 px-3 py-2 ' + (clickable ? 'cursor-pointer hover:bg-surface-2' : '')}>
              <ActorAvatar displayName={who?.name || e.actor_name || e.actor} avatarUrl={who?.avatarUrl} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1.5 flex-wrap">
                  <span className="text-xs font-medium text-fg">{who?.name || e.actor_name || e.actor || 'Someone'}</span>
                  <ActionBadge action={e.action} />
                  <span className="text-2xs text-fg-faint">{relTime(e.ts)}</span>
                </div>
                {d.detail === 'none'
                  ? <div className="text-2xs text-fg-faint italic">{summaryFor(d.kind, 0)}</div>
                  : d.diffs.map(x => <FieldDiff key={x.key} fname={x.name} diff={x.diff} />)}
              </div>
            </li>
          );
        })}
      </ul>
    );
  }

  return (
    <div className="h-full min-h-0 flex flex-col bg-surface rounded-xl">
      {/* data-toolbar is the whole touch contract: one CSS rule in index.css gives
          every button in here a 40px target under @media(pointer:coarse), so the
          widget adds the attribute and nothing else (DOCS_mobile, rule 2). */}
      <div data-toolbar className="shrink-0 flex items-start gap-2 px-1">
        <div className="min-w-0 flex-1">{header}</div>
        <button type="button" onClick={load} title={tc('chrome.refresh')}
                className="shrink-0 p-1.5 rounded-lg text-fg-muted hover:bg-surface-2">
          <RefreshCw size={14} />
        </button>
      </div>
      <div className="min-h-0 flex-1">{body}</div>
    </div>
  );
}
