// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TrashedFieldsButton.jsx
// T1045 S3: "Recently deleted fields" — the UI half of the restore-from-trash
// path. Deleting a field through Baserow is a SOFT delete: the row stays as
// database_field.trashed=true and the physical field_XXXX column keeps its
// values until Baserow's cleanup job purges the trash entry. Until this
// existed the panel offered no way to reach that window, so a mis-click read
// as permanent even though the data was sitting right there.
//
// Deliberately session independent: native schema undo (Ctrl+Z) dies with the
// browser tab and with MINUTES_UNTIL_ACTION_CLEANED_UP, while this works for
// as long as the server says the entry is still pending.
//
// The count IS fetched on mount (the maintainer, 2026-08-17: "if something is in there,
// badge it"). An owner who has to open a popover to discover the trash is not
// served by it — the whole point is the day you forgot you deleted something.
// The cost objection stands, so it is paid once per table and never polled:
// the same edablo:schema-changed event that repaints the grid also refreshes the
// count, so a delete or a restore updates the badge immediately.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { ArchiveRestore, RotateCcw } from 'lucide-react';
import { apiGet, apiPost } from '../../api/client';
import useModalResize, { ResizeHandle } from '../../hooks/useModalResize';
import useEscapeKey from '../../hooks/useEscapeKey';
import { useAuth } from '../../context/AuthContext';
import { isSelfHosted } from '../../config/systemSections';

export default function TrashedFieldsButton({ tableId }) {
  const [open,   setOpen]   = useState(false);
  const [list,   setList]   = useState(null);   // null = never loaded
  const [err,    setErr]    = useState(null);
  const [busyId, setBusyId] = useState(null);
  const single = isSelfHosted(useAuth().user);   // T2356: no Recovery there
  const wrapRef = useRef(null);
  const aliveRef = useRef(true);
  useEffect(() => () => { aliveRef.current = false; }, []);

  // T1314: the shared resize hook, never a local copy (T855 merged three of
  // those away). Two arguments are forced by this box's geometry, not taste:
  // `centered: false` because a popover pinned under its trigger grows 1:1 with
  // the pointer rather than 2x, and `anchor: 'right'` because this one is held
  // by its RIGHT edge (`right-0`) and therefore widens LEFTWARD -- measuring
  // room on the other side would refuse the very first pixel of the drag
  // (T1285). min* go below the hook's 380/220 defaults because the panel is
  // 300px wide: leaving them would make the first grab jump it wider.
  const { boxRef, sizeStyle, startResize } = useModalResize({
    minW: 240, minH: 160, centered: false, anchor: 'right',
  });

  // T1315 (the maintainer: "pokaz wiecej w domyslnym widoku, x2 elementow"). The default
  // cap is measured, not written down: a fixed 840px -- an honest doubling of
  // T1314's 420 -- would hang 120px off the bottom of a 900px screen and
  // rebuild the very bug T1314 closed, because this panel opens ~180px down
  // (the Raw Data toolbar) and only ever has `innerHeight - top` to live in.
  // So: take the room actually below the box, ceiling it at twice the old cap.
  // Measured in a layout effect, before paint, so nothing jumps. The screen
  // decides the outcome and that is the point -- a tall tablet gets the full
  // 2x (~18 rows), a 900px laptop gets 1.8x (~15), which is simply all that
  // fits. Manual resize still overrides this: sizeStyle is spread last and
  // carries `maxHeight: none`.
  const CAP_CEILING = 840;   // 2 x T1314's 420
  const CAP_FLOOR   = 220;   // never collapse to a sliver on a tiny viewport
  const [capH, setCapH] = useState(null);
  useLayoutEffect(() => {
    if (!open) return undefined;
    const measure = () => {
      const el = boxRef.current;
      if (!el) return;
      const top = el.getBoundingClientRect().top;
      const room = window.innerHeight - top - 8;   // 8 = the hook's own edge gap
      setCapH(Math.min(CAP_CEILING, Math.max(CAP_FLOOR, room)));
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [open, boxRef]);

  const count = list?.length || 0;

  const load = useCallback(() => {
    if (!tableId) return;
    // noOfflineReport: a background count must never raise the reconnecting
    // overlay — a missing badge is a far smaller problem than a false outage.
    apiGet(`/api/raw/tables/${tableId}/trashed-fields`, { noOfflineReport: true })
      .then(r => { if (aliveRef.current) { setList(Array.isArray(r?.list) ? r.list : []); setErr(null); } })
      .catch(e => { if (aliveRef.current) { setList([]); setErr(e?.message || 'Could not read the trash'); } });
  }, [tableId]);

  useEffect(() => {
    setList(null);
    load();
    const onSchema = (e) => {
      const t = e?.detail?.tableId;
      if (!t || String(t) === String(tableId)) load();
    };
    window.addEventListener('edablo:schema-changed', onSchema);
    return () => window.removeEventListener('edablo:schema-changed', onSchema);
  }, [tableId, load]);

  // Opening re-reads: the window may have closed while the tab sat idle.
  useEffect(() => { if (open) load(); }, [open, load]);

  // Close on outside click / Escape. mousedown (not click) so the popover is
  // already gone by the time a click lands on whatever is underneath.
  useEffect(() => {
    if (!open) return;
    const onDown = (e) => { if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  // T1345: Escape on the shared stack (click-away keeps its own containment test).
  useEscapeKey(() => setOpen(false), open);

  const restore = async (f) => {
    setBusyId(f.id);
    setErr(null);
    try {
      await apiPost(`/api/raw/tables/${tableId}/fields/${f.id}/restore`, {}, { timeoutMs: 60000 });
      setList(l => (l || []).filter(x => x.id !== f.id));
      // Same event the field editor fires — the grid picks the column back up
      // without a manual refresh.
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId } }));
    } catch (e) {
      // A 404 here means the purge won the race; the server's message already
      // says so and points at Recovery, so surface it verbatim.
      setErr(e?.message || 'Restore failed');
    } finally {
      setBusyId(null);
    }
  };

  const left = (h) => (h >= 48 ? `${Math.floor(h / 24)} days left`
                     : h >= 1  ? `${h}h left`
                               : 'less than an hour left');

  return (
    <div className="relative" ref={wrapRef}>
      <button
        title={count ? `Recently deleted fields (${count})` : 'Recently deleted fields'}
        onClick={() => setOpen(o => !o)}
        className={'relative p-1.5 rounded-lg transition-colors ' +
          (open ? 'bg-accent-bg text-accent'
                : count ? 'text-accent hover:bg-surface-2'
                        : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
        <ArchiveRestore size={14} />
        {count > 0 && (
          /* Same shape as the sort/filter counts a few buttons to the left:
             a bare accent numeral, no pill. The maintainer, 2026-08-17. It also sits ON
             the icon rather than beside it, so a delete or a restore never
             shifts the neighbouring buttons. */
          <span className="absolute -top-1 -right-1 text-2xs font-bold text-accent leading-none" style={{ lineHeight: 1 }}>
            {count > 9 ? '9+' : count}
          </span>
        )}
      </button>
      {open && (
        /* T1314: a CAPPED, SCROLLING column. Until now this box carried neither
           max-height nor overflow, so it simply grew: measured on northwind's
           "Rejestr czasu pracy" it wanted to render 63 entries and ran off the
           bottom of the screen, putting most of the trash out of reach with
           nothing on screen saying so (the badge stops counting at "9+").
           The sibling `TrashedTablesButton` has had `max-h-64 overflow-y-auto`
           since it was written -- this was two copies of one idea drifting on
           an axis nobody compared. The header and the error line stay PUT and
           only the list scrolls: a heading that scrolls away takes with it the
           only label saying what you are looking at. The height cap itself is
           measured per open -- see CAP_CEILING above (T1315). */
        <div
          ref={boxRef}
          className="absolute right-0 top-full mt-1 z-30 flex flex-col w-[300px] bg-surface border border-line rounded-lg shadow-menu p-2 pb-3.5"
          style={{ maxHeight: capH ? `${capH}px` : 'min(60vh, 420px)', ...(sizeStyle ?? {}) }}>
          <div className="shrink-0 text-2xs uppercase tracking-wide text-fg-faint px-1 pb-1.5">
            Recently deleted fields
          </div>
          {/* min-h-0 is what actually lets this shrink inside a flex column --
              without it the list keeps its content height and the cap above
              never bites. */}
          <div className="flex-1 min-h-0 overflow-y-auto">
            {list === null && (
              <div className="text-xs text-fg-faint px-1 py-2">Loading…</div>
            )}
            {list !== null && list.length === 0 && !err && (
              <div className="text-xs text-fg-faint px-1 py-2">
                Nothing deleted recently.{single ? '' : ' Older data can still be reached through Recovery.'}
              </div>
            )}
            {list?.map(f => (
              <div key={f.id} className="flex items-center gap-2 px-1 py-1.5 rounded-lg hover:bg-surface-2">
                <div className="flex-1 min-w-0">
                  <div className="text-xs text-fg truncate">{f.name}</div>
                  <div className="text-2xs text-fg-faint" title={f.purge_at || ''}>{left(f.hours_left)}</div>
                </div>
                <button
                  onClick={() => restore(f)}
                  disabled={busyId === f.id}
                  className="shrink-0 flex items-center gap-1 text-2xs px-1.5 py-1 rounded-lg text-accent hover:bg-accent-bg disabled:opacity-50">
                  <RotateCcw size={12} />
                  {busyId === f.id ? 'Restoring…' : 'Restore'}
                </button>
              </div>
            ))}
          </div>
          {err && <div className="shrink-0 text-2xs text-red-500 px-1 pt-1.5">{err}</div>}
          <ResizeHandle onPointerDown={startResize} title="Drag to resize the panel" />
        </div>
      )}
    </div>
  );
}
