// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordLastChange.jsx -- T1818
// One line in the record header: "<Updated> by <name> · <2h ago>", full timestamp on hover.
//
// Why a line and not the timeline: T1769 (task D29, "who last changed this record")
// found that a role opening a record could not tell who touched it last -- the only
// "history" on screen was the Topbar's Undo history, which is the SESSION's, not the
// record's. The full timeline already exists as HistoryWidget, but only where a
// designer placed it in the layout. The maintainer 2026-09-25: the header line, for every
// role; the field-by-field history stays a layout widget.
//
// Same source as HistoryWidget (/api/audit/record, newest first, limit=1), so the
// server's role redaction and tenant guard apply unchanged -- this reads WHO and
// WHEN only, never a value. Since T1980 that source also carries Baserow's own
// row history, so a write by n8n or an assistant straight into Baserow counts as
// the last change too. A record with no entry in either renders NOTHING rather
// than a guess: an empty line is honest, "never changed" would not be.

import { useEffect, useState, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { apiGet } from '../api/client';
import { usePageSSE } from '../hooks/usePageSSE';
import { relTime } from '../widgets/recordWidgets/HistoryWidget';

// One users-map request per page load, shared by every record opened after it.
let _usersMapP = null;
function usersMap() {
  if (!_usersMapP) {
    _usersMapP = apiGet('/api/auth/users-map')
      .then(d => d.map || {})
      .catch(() => { _usersMapP = null; return {}; });
  }
  return _usersMapP;
}

function fullTs(ts) {
  try {
    return new Date(ts).toLocaleString(undefined, {
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
    });
  } catch { return String(ts); }
}

export default function RecordLastChange({ tableId, rowId, pageId = null, className = '' }) {
  const { t } = useTranslation('common');
  const [last, setLast] = useState(null);     // {ts, actor, action, name}
  const [tick, setTick] = useState(0);        // bumped by SSE -> refetch
  const { lastEvent } = usePageSSE(pageId, tableId ? [String(tableId)] : []);
  const timerRef = useRef(null);

  useEffect(() => {
    if (!lastEvent || Number(lastEvent.table) !== Number(tableId)) return;
    clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setTick(n => n + 1), 800);   // same debounce as HistoryWidget
    return () => clearTimeout(timerRef.current);
  }, [lastEvent, tableId]);

  useEffect(() => {
    if (!tableId || !rowId) { setLast(null); return undefined; }
    let alive = true;
    Promise.all([
      apiGet(`/api/audit/record?table_id=${tableId}&row_id=${rowId}&limit=1&offset=0`),
      usersMap(),
    ]).then(([d, map]) => {
      if (!alive) return;
      const e = Array.isArray(d?.entries) ? d.entries[0] : null;
      if (!e || !e.ts) { setLast(null); return; }
      const login = e.actor || 'system';
      setLast({ ts: e.ts, action: e.action, name: map[login]?.name || e.actor_name || login });
    }).catch(() => { if (alive) setLast(null); });
    return () => { alive = false; };
  }, [tableId, rowId, tick]);

  if (!last) return null;
  const action = t('history.action.' + last.action, {
    defaultValue: String(last.action ?? '').replace(/[._]/g, ' ').replace(/^./, c => c.toUpperCase()),
  });
  return (
    <span data-record-last-change
      className={'text-2xs text-fg-faint truncate min-w-0 select-none ' + className}
      title={fullTs(last.ts)}>
      {t('history.lastChangeBy', { action, name: last.name })} · {relTime(last.ts)}
    </span>
  );
}
