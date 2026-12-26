// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TrashedRowsButton.jsx
// T2629: "Recently deleted records" -- next to "Recently deleted fields", same panel
// (TrashPopover). Until now a deleted record came back only with Ctrl+Z in the tab that
// deleted it; a record deleted by a token or an automation had no way back in the panel.
//
// Who sees which record is decided by the server (backend/deleted_rows.py::rule), and the
// restore asks the same rule. Nothing here filters.
import { useCallback, useEffect, useRef, useState } from 'react';
import { ListRestart, RotateCcw } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { apiGet } from '../../api/client';
import { restoreBrRows } from '../../api/baserow';
import { usePageSSE } from '../../hooks/usePageSSE';
import TrashPopover from './TrashPopover';

const PAGE = 50, MOST = 200;      // MOST = the server's largest page
const SETTLE_MS = 1000;           // an import or a bulk delete sends many events, one read answers them

// Year first, 24 hours: the list sorts by eye.
const stamp = (iso) => {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
};

export default function TrashedRowsButton({ tableId }) {
  const { t } = useTranslation('table');
  const [open,   setOpen]   = useState(false);
  const [data,   setData]   = useState(null);   // null = never loaded
  const [err,    setErr]    = useState(null);
  const [ticked, setTicked] = useState(() => new Set());
  const [busy,   setBusy]   = useState(null);   // null | [ids being restored]
  const [said,   setSaid]   = useState([]);     // the result of the last restore, line by line
  const { lastEvent } = usePageSSE('__raw', tableId ? [tableId] : []);
  const alive = useRef(0);                      // the number of the newest read: an older answer must not paint
  const shown = useRef(PAGE);
  const drop  = useCallback(() => { alive.current++; }, []);   // the answer on its way is not wanted any more

  const load = useCallback((offset = 0) => {
    if (!tableId) return Promise.resolve();
    const mine = ++alive.current;
    const limit = offset ? PAGE : Math.min(MOST, Math.max(PAGE, shown.current));
    // noOfflineReport: a background count must never raise the reconnecting overlay
    return apiGet(`/api/trash/rows?table_id=${tableId}&limit=${limit}&offset=${offset}`, { noOfflineReport: true })
      .then(r => {
        if (mine !== alive.current) return;
        const got = Array.isArray(r?.list) ? r.list : [];
        setData(d => {
          const have = new Set(got.map(x => x.id));
          const list = offset ? [...(d?.list || []).filter(x => !have.has(x.id)), ...got] : got;
          shown.current = list.length;
          return { list, total: Math.max(r?.total ?? 0, list.length), nameHidden: !!r?.name_hidden };
        });
        if (!offset) setTicked(s => new Set(got.filter(x => s.has(x.id)).map(x => x.id)));
        setErr(null);
      })
      .catch(e => {
        if (mine !== alive.current) return;
        setData(d => d || { list: [], total: 0 });
        setErr(e?.message || t('trashRows.readFailed'));
      });
  }, [tableId, t]);

  useEffect(() => {
    shown.current = PAGE;
    setData(null); setTicked(new Set()); setSaid([]); setErr(null);
    load();
    return drop;
  }, [tableId, load, drop]);
  // Opening reads again: the time may have run out while the tab sat idle.
  useEffect(() => { if (open) load(); else setSaid([]); }, [open, load]);
  // A delete or a restore anywhere (a colleague, a token, an automation) reaches the count.
  useEffect(() => {
    if (!lastEvent) return undefined;
    const id = setTimeout(() => load(), SETTLE_MS);
    return () => clearTimeout(id);
  }, [lastEvent, load]);

  const list = data?.list || [], total = data?.total || 0;

  const restore = async (ids) => {
    setBusy(ids); setSaid([]); setErr(null);
    const r = await restoreBrRows(tableId, ids);
    const gone = new Set(ids.filter(i => !r.failed.includes(i)));
    setData(d => d && { ...d, list: d.list.filter(x => !gone.has(x.id)), total: Math.max(0, d.total - gone.size) });
    setTicked(s => new Set([...s].filter(i => !gone.has(i))));
    setSaid([
      ...(gone.size ? [{ text: t('trashRows.restored', { count: gone.size }) }] : []),
      ...(r.failed.length ? [{ bad: true, text: r.error || t('trashRows.failed', { count: r.failed.length }) }] : []),
      ...r.deadLinks.map(l => ({ text: t('trashRows.deadLinks', { count: l.links, field: l.field }) })),
    ]);
    setBusy(null);
    load();
  };

  const left = (h) => (h >= 48 ? t('trashRows.daysLeft', { count: Math.floor(h / 24) })
                     : h >= 1  ? t('trashRows.hoursLeft', { count: h })
                               : t('trashRows.lessThanHour'));
  const who = (by) => t(`trashRows.by.${by?.kind || 'unknown'}`, { name: by?.name || '?', via: by?.via || 'AI' });
  const toggle = (id) => setTicked(s => { const n = new Set(s); if (!n.delete(id)) n.add(id); return n; });
  const all = list.length > 0 && ticked.size === list.length;

  const title = t('trashRows.title');
  return (
    <TrashPopover
      icon={ListRestart} title={total ? `${title} (${total})` : title} heading={title}
      count={total} open={open} setOpen={setOpen}
      widthClass="w-[380px] max-w-[calc(100vw-16px)]" resizeTitle={t('trashRows.resize')}
      footer={(
        <div className="shrink-0 pt-1.5">
          {list.length > 0 && (
            <div className="flex items-center gap-2 px-1 pr-4">
              <label className="flex flex-1 items-center gap-2 text-xs text-fg-2 cursor-pointer" data-tap>
                <input type="checkbox" checked={all} disabled={!!busy}
                  onChange={() => setTicked(all ? new Set() : new Set(list.map(x => x.id)))} />
                {t('trashRows.selectAll')}
              </label>
              <button
                onClick={() => restore([...ticked])} disabled={!ticked.size || !!busy} data-tap
                className="shrink-0 px-2 py-1 text-xs rounded-lg bg-accent text-accent-fg disabled:opacity-50">
                {busy ? t('trashRows.restoring') : <>{t('trashRows.restoreSelected')}{ticked.size > 0 && ` (${ticked.size})`}</>}
              </button>
            </div>
          )}
          {said.map((s, i) => (
            <div key={i} role="status" className={'text-2xs px-1 pt-1.5 ' + (s.bad ? 'text-danger' : 'text-fg-2')}>{s.text}</div>
          ))}
          {err && <div role="alert" className="text-2xs text-danger px-1 pt-1.5">{err}</div>}
        </div>
      )}>
      {data === null && <div className="text-xs text-fg-faint px-1 py-2">{t('controls.loading')}</div>}
      {data !== null && !list.length && !err && (
        <div className="text-xs text-fg-faint px-1 py-2">{t('trashRows.empty')}</div>
      )}
      {list.map(r => {
        const name = r.name || t('trashRows.noName');
        return (
          <div key={r.id} className="flex items-center gap-2 px-1 py-1.5 rounded-lg hover:bg-surface-2">
            <label className="flex flex-1 min-w-0 items-center gap-2 cursor-pointer" data-tap>
              <input type="checkbox" checked={ticked.has(r.id)} disabled={!!busy} onChange={() => toggle(r.id)} />
              <span className="min-w-0 flex-1">
                <span className={'block text-xs truncate ' + (r.name ? 'text-fg' : 'text-fg-faint')} title={name}>{name}</span>
                <span className="block text-2xs text-fg-faint">
                  {`#${r.id} · ${stamp(r.deleted_at)} · `}<span title={stamp(r.purge_at)}>{left(r.hours_left)}</span>
                </span>
                <span className="block text-2xs text-fg-faint truncate" title={who(r.deleted_by)}>{who(r.deleted_by)}</span>
              </span>
            </label>
            <button
              onClick={() => restore([r.id])} disabled={!!busy} data-tap
              className="shrink-0 flex items-center gap-1 text-2xs px-1.5 py-1 rounded-lg text-accent hover:bg-accent-bg disabled:opacity-50">
              <RotateCcw size={12} />
              {busy?.length === 1 && busy[0] === r.id ? t('trashRows.restoring') : t('trashRows.restore')}
            </button>
          </div>
        );
      })}
      {total > list.length && (
        <button onClick={() => load(list.length)} disabled={!!busy} data-tap
          className="w-full text-xs px-1 py-2 rounded-lg text-accent hover:bg-accent-bg disabled:opacity-50">
          {t('trashRows.showMore', { count: total - list.length })}
        </button>
      )}
    </TrashPopover>
  );
}
