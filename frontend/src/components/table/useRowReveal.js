// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useRowReveal.js — T230 S3: row locate / reveal / flash.
// Mirror of useColumnReveal (T202) for ROWS: take a pending reveal payload
// (utils/revealRow) targeted at THIS widget+table, jump the row virtualizer to
// the row's absolute displayItems index (a virtualized row outside the window
// has no <tr> at all — same trap the column reveal hit), then retry-poll the
// freshly mounted tr[data-row-id] for the precise scrollIntoView and return
// the row id to flash. A row that is not in displayItems (filtered out /
// beyond the loaded window) leaves the payload for the TTL to clean.
//
// T700: the jump is RE-ISSUED on every poll tick and the payload is consumed
// only once the <tr> is actually in the DOM. The first attempt lands in the
// worst possible moment on a cross-page jump: the rows arrive (~390 ms) while
// the widget is still sizing its own scroll container (T80 heightCap —
// measured clientHeight 347 -> 469 over the next ~300 ms), so scrollToIndex
// fires into a box that is still moving and does not stick. Consuming there
// destroyed the only retryable copy, and the old poll watched for the <tr>
// without ever re-asking for the jump — so it waited for something it had
// stopped requesting. Verified: the identical payload replayed after the page
// settles reveals the row every time.
import { useState, useEffect, useRef } from 'react';
import { peekReveal, consumeReveal } from '../../utils/revealRow';

const FLASH_MS = 1600;
// 20 x 150 ms = 3 s of re-asking. The measured settle after a cross-page jump
// is ~300 ms past the data landing; the budget is deliberately several times
// that, because it costs nothing when the first tick already wins.
const POLL_MS = 150;
const MAX_TRIES = 20;

export function useRowReveal({ widgetId, tableId, displayItems, rowVirtualizer, scrollRef }) {
  const [revealRowId, setRevealRowId] = useState(null);
  const busyRef = useRef(false);

  useEffect(() => {
    const attempt = () => {
      if (busyRef.current) return;
      const p = peekReveal();
      if (!p || p.rowId == null) return;
      if (widgetId == null || String(p.widgetId) !== String(widgetId)) return;
      if (tableId == null || String(p.tableId) !== String(tableId)) return;
      if (!Array.isArray(displayItems) || !displayItems.length) return;
      const idx = displayItems.findIndex(it =>
        it && it.type === 'row' &&
        String(it.row?.original?.Id ?? it.row?.original?.id ?? it.row?.id) === String(p.rowId));
      if (idx < 0) return; // not loaded / filtered out — payload stays for the TTL
      busyRef.current = true;
      let tries = 0;
      const poll = () => {
        const root = scrollRef?.current || document;
        const el = root.querySelector('tr[data-row-id="' + p.rowId + '"]');
        if (el) {
          consumeReveal();   // one-shot spent only now, on a row that exists
          try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (_e) { /* noop */ }
          setRevealRowId(String(p.rowId));
          setTimeout(() => { setRevealRowId(null); busyRef.current = false; }, FLASH_MS);
          return;
        }
        // Ask again, not just look again: an early jump swallowed by the
        // still-settling scroll box leaves nothing to find.
        try { rowVirtualizer?.scrollToIndex?.(idx, { align: 'center' }); } catch (_e) { /* noop */ }
        if (tries++ < MAX_TRIES) { setTimeout(poll, POLL_MS); return; }
        busyRef.current = false;  // payload survives for the TTL — a later
                                  // attempt (or another widget) may still land
      };
      poll();
    };
    attempt();
    window.addEventListener('edablo:reveal-row', attempt);
    return () => window.removeEventListener('edablo:reveal-row', attempt);
  }, [widgetId, tableId, displayItems, rowVirtualizer, scrollRef]);

  return revealRowId;
}
