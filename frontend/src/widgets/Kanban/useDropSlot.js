// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/useDropSlot.js - where the dragged card would land, and the
// cards sliding apart around that place (T2483). The drop itself stays in
// ./useKanbanDrop.js; this hook only tracks the slot it will be handed.
import { useCallback, useLayoutEffect, useRef, useState } from 'react';
import { insertSlot, rid } from './boardModel';

// Cards slide apart when the placeholder moves: FLIP on layout positions.
// offsetTop ignores transforms, so an animation in flight never feeds back into
// the slot arithmetic.
const SLIDE_MS = 150;

function useCardSlide(boardRef, slot, dragging) {
  const tops = useRef(new WeakMap());
  useLayoutEffect(() => {
    const root = boardRef.current;
    if (!root || !dragging) { tops.current = new WeakMap(); return; }
    const calm = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    const moved = [];
    // Read every position first, animate after: one layout for the whole board.
    for (const el of root.querySelectorAll('[data-knb-card], [data-knb-ghost]')) {
      if (!el.offsetParent) continue;
      const top = el.offsetTop;
      const was = tops.current.get(el);
      tops.current.set(el, top);
      if (was == null || was === top || calm) continue;
      const body = el.parentElement;
      // Off-screen cards of a long column are not worth an animation.
      if (body.scrollHeight > body.clientHeight) {
        const y = top - body.offsetTop - body.scrollTop;
        if (y > body.clientHeight || y < -el.offsetHeight * 2) continue;
      }
      moved.push([el, was - top]);
    }
    for (const [el, dy] of moved) {
      el.animate([{ transform: 'translateY(' + dy + 'px)' }, { transform: 'none' }], { duration: SLIDE_MS, easing: 'ease-out' });
    }
  }, [boardRef, slot, dragging]);
}

export function useDropSlot({ boardRef, cells, cellByOck, dropHint, dropHintRef, setHint, activeRow, setActiveRow }) {
  const [ghostH, setGhostH] = useState(0);   // height of the dragged card
  // Where the last slot change happened: at one pointer position a column is
  // taken once, so a re-measure after the layout shifts cannot ping-pong.
  const seenRef = useRef({ pos: '', ocks: new Set() });
  const handleDragStart = useCallback((e) => {
    const data = e.active?.data?.current;
    setActiveRow(data?.row ?? null);
    const node = e.activatorEvent?.target?.closest?.('[data-knb-card]');
    setGhostH(node?.offsetHeight || 0);
    seenRef.current = { pos: '', ocks: new Set() };
    const i = cellByOck.get(data?.fromOck)?.rows.findIndex((r) => 'row:' + rid(r) === e.active.id) ?? -1;
    // AFTER the source card: it gives up its space but keeps its box (KanbanCard),
    // so dnd-kit measures it where it was, whenever it gets round to measuring.
    if (i >= 0) setHint({ ock: data.fromOck, index: i + 1 });
  }, [cellByOck, setHint, setActiveRow]);

  // Track the insertion slot while dragging. The column comes from the dnd-kit
  // target; the slot comes from the DOM: the dragged card's vertical center
  // against the cards as they sit WITHOUT the placeholder (insertSlot), so
  // moving the placeholder never changes the answer. index is in the CURRENTLY
  // rendered list (0..len; k = before card k), which is what planDrop takes.
  const handleDragMove = useCallback((e) => {
    const { active, over } = e;
    if (!over) { setHint(null); return; }
    const overId = String(over.id);
    const cell = overId.startsWith('row:')
      ? cells.find((c) => c.rows.some((r) => 'row:' + rid(r) === overId))
      : cellByOck.get(overId.startsWith('ph:') ? overId.slice(3) : overId);
    if (!cell) { setHint(null); return; }
    const aRect = active?.rect?.current?.translated;
    const pos = aRect ? Math.round(aRect.left) + ':' + Math.round(aRect.top) : '';
    const cur = dropHintRef.current;
    const seen = seenRef.current;
    if (seen.pos !== pos) seenRef.current = { pos, ocks: new Set() };
    else if (cur && cur.ock !== cell.ock && seen.ocks.has(cell.ock)) return;
    seenRef.current.ocks.add(cell.ock);

    const body = boardRef.current?.querySelector('[data-knb-body="' + CSS.escape(cell.ock) + '"]');
    let index = cell.rows.length;
    if (body && aRect) {
      const heights = [];
      let ghost = null;
      for (const n of body.querySelectorAll(':scope > [data-knb-card], :scope > [data-knb-ghost]')) {
        if (n.hasAttribute('data-knb-ghost')) ghost = { at: heights.length, height: n.offsetHeight };
        else if (n.dataset.knbCard !== String(active.id)) heights.push(n.offsetHeight);
      }
      const y = aRect.top + aRect.height / 2 - body.getBoundingClientRect().top + body.scrollTop;
      const k = insertSlot(heights, parseFloat(getComputedStyle(body).rowGap) || 0, y, ghost);
      const from = cell.ock === active.data.current?.fromOck
        ? cell.rows.findIndex((r) => 'row:' + rid(r) === active.id) : -1;
      index = from >= 0 && k >= from ? k + 1 : k;
    }
    setHint({ ock: cell.ock, index });
  }, [cells, cellByOck, setHint, boardRef, dropHintRef]);

  useCardSlide(boardRef, dropHint, !!activeRow);

  return { ghostH, handleDragStart, handleDragMove };
}
