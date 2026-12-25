// SPDX-License-Identifier: AGPL-3.0-or-later
// The keyboard cursor of the cell selection: arrows and Enter (T988, moved here from
// useCellSelection), Tab and Shift+Tab as in a spreadsheet (T2589, the maintainer 2026-12-25).
import { useEffect } from 'react';
import { _ensureVisible } from './cellSelectionGeometry';

/** The cell after / before {ri, ci} in reading order; null past either end of the table. */
export function tabTarget({ ri, ci }, back, { rows, cols }) {
  const at = ri * cols + ci + (back ? -1 : 1);
  if (cols < 1 || at < 0 || at >= rows * cols) return null;
  return { ri: Math.floor(at / cols), ci: at % cols };
}

/**
 * TAB:
 * - A selected cell: Tab selects the next one. At the very ends the key is left to the
 *   browser, so nobody who uses only the keyboard is caught in the table.
 * - An editor open INSIDE the cell (text, number, date...): Tab does what Enter does there,
 *   then selects the next cell. An editor that refuses the value stays open.
 * - A long text, open in a box over the table, where Enter is a new line: Tab presses its Save.
 * - A list, picker or window open over the table keeps the key: its focus is not in the cell.
 */
export default function useCellKeys({ allowFillHandle, isOwner, selAnchorRef, selFocusRef, editingCellRef, gridSizeRef, scrollRef, isEscTop, setSelAnchor, setSelFocus }) {
  // ——— Keyboard cell cursor (T988 S2) ——————————————————————————
  // Arrows walk the 1x1 selection a plain click leaves behind (TableBody's tbody
  // mousedown); shift+arrows hold the anchor and move only the focus, so the
  // rectangle grows exactly like a shift+drag — and paste/fill then act on it.
  // Bounds come through a ref because the listener is registered once: the maps
  // above rebuild on every sort/filter/hide and a captured copy would clamp to a
  // stale row count.
  useEffect(() => {
    if (!allowFillHandle) return;
    const DIRS = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    const onKey = e => {
      if (!isOwner()) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const d = DIRS[e.key];
      const isEnter = e.key === 'Enter' && !e.shiftKey;
      if (!d && !isEnter) return;
      const foc = selFocusRef.current;
      if (!foc || !selAnchorRef.current) return;      // no cursor yet: leave the page alone
      // An open cell editor owns the caret — inside it the arrows are text
      // navigation. Same guard the paste handler uses.
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      // T988 S3, corrected S5: an editor or an overlay stacked above the grid outranks
      // it. editingCellRef covers the inline editors (they never join the escape stack,
      // they cancel from their own onKeyDown). For everything else the question is
      // "is anything open ON TOP of me", and the escape stack already answers it
      // exactly — isEscTop() is false the moment a picker registers above us.
      // The first cut asked `document.querySelector('[data-portal]')` instead, which
      // in a full app screen is essentially always true, so the arrows went dead
      // everywhere: the guard was right, the question was too broad.
      if (editingCellRef && editingCellRef.current) return;
      if (!isEscTop()) return;
      // Focus must be on the page background (where Esc / a click on a read-only cell
      // leaves it) or inside this grid. A record modal, a listbox or any other widget
      // that runs its own arrow navigation keeps its keys — the cursor left behind in
      // the grid underneath must not eat them.
      const host = scrollRef && scrollRef.current;
      const tgt = e.target;
      if (tgt && tgt !== document.body && tgt !== document.documentElement && host && !host.contains(tgt)) return;
      if (isEnter) {
        // Enter opens whatever THIS cell opens by replaying the click the user would
        // have made: editor, select dropdown, linked-record picker, attachment modal,
        // expand-row. One path, so no cell type can drift out of sync with the others
        // and this hook never has to learn what an editor is.
        const td = host && host.querySelector('td[data-ri="' + foc.ri + '"][data-ci="' + foc.ci + '"]');
        if (!td) return;
        e.preventDefault();
        (td.querySelector('[data-cell-open]') ?? td).click();   // T2589: a link cell opens from inside the td, a click on the td itself did nothing
        return;
      }
      const { rows, cols } = gridSizeRef.current;
      if (rows < 1 || cols < 1) return;
      e.preventDefault();                              // do not scroll the page as well
      const ri = Math.min(Math.max(foc.ri + d[0], 0), rows - 1);
      const ci = Math.min(Math.max(foc.ci + d[1], 0), cols - 1);
      setSelFocus(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      if (!e.shiftKey) setSelAnchor(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      // After React commits the move (the target row may still be mounting).
      requestAnimationFrame(() => _ensureVisible(scrollRef && scrollRef.current, ri, ci));
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [allowFillHandle]); // eslint-disable-line

  useEffect(() => {
    if (!allowFillHandle) return;
    const onKey = e => {
      if (e.key !== 'Tab' || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || !isOwner()) return;
      const from = selFocusRef.current;
      const host = scrollRef?.current;
      if (!from || !selAnchorRef.current || !host) return;
      const el = document.activeElement;
      const typing = !!editingCellRef?.current;
      // Long text: the caret is in the box, or nowhere yet (it opens without one).
      const box = typing ? document.querySelector('[data-cell-editor] [data-cell-tab]') : null;
      if (box) {
        const text = el && (el.tagName === 'TEXTAREA' || el.isContentEditable) && box.closest('[data-cell-editor]').contains(el);
        if (el && el !== document.body && !text) return;
      } else if (typing) {
        if (el?.tagName !== 'INPUT' || !host.contains(el) || !el.closest('[data-cell-editor]')) return;
      } else {
        if (el && el !== document.body && !host.contains(el)) return;
        if (el && (/^(INPUT|TEXTAREA)$/.test(el.tagName) || el.isContentEditable)) return;
        if (!isEscTop()) return;
      }
      const to = tabTarget(from, e.shiftKey, gridSizeRef.current);
      if (to) e.preventDefault();
      // The editor's own Enter, so no type of cell can save differently on Tab.
      if (box) box.click();
      else if (typing) el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
      if (!to) return;
      const move = () => {
        if (editingCellRef?.current) return;           // a refused value (a blocked day): stay
        setSelAnchor(to); setSelFocus(to);
        // A wrap goes to the other side, where a column may not be mounted yet.
        if (to.ri !== from.ri) host.scrollLeft = e.shiftKey ? host.scrollWidth : 0;
        requestAnimationFrame(() => _ensureVisible(host, to.ri, to.ci));
      };
      if (typing) requestAnimationFrame(move); else move();
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [allowFillHandle]); // eslint-disable-line
}
