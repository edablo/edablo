// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFindShortcut.js (T2517) -- Ctrl+F / Cmd+F opens the search of a table.
//
// Every SearchControl registers itself while it is mounted, so the shortcut exists
// exactly where the search does; without one on the page the browser's own find runs.
// With several: the one whose widget was used last, else the first one on the screen.
//
// It keeps out of the way of everything lying above the page: a widget covered at its
// visible centre (a dialog, the PDF viewer, an enlarged text) or standing inside such
// a layer is not a candidate. Asking the DOM and not the Escape stack: a selected cell
// sits on that stack too, and would switch the shortcut off.
import { useEffect, useRef } from 'react';

const _controls = new Set();   // { node, open }
let _used = null;              // the widget root touched last

const rootOf = (node) => node.closest('[data-widget-id]') || node.closest('main') || node.parentElement;

function inLayer(el, stop) {
  for (let n = el; n && n !== stop; n = n.parentElement) {
    if (n.getAttribute('role') === 'dialog' || getComputedStyle(n).position === 'fixed') return true;
  }
  return false;
}

/** The visible part of the widget, or null when it is off the screen or covered. */
function visibleBox(root) {
  const r = root.getBoundingClientRect();
  const box = { top: Math.max(r.top, 0), left: Math.max(r.left, 0),
    bottom: Math.min(r.bottom, window.innerHeight), right: Math.min(r.right, window.innerWidth) };
  if (box.bottom <= box.top || box.right <= box.left) return null;
  const hit = document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2);
  return hit && root.contains(hit) && !inLayer(hit, root) ? box : null;
}

/** Pure choice, exported for the test: [{ key, box, used }] -> key | null. */
export function pickControl(list) {
  const seen = list.filter((c) => c.box);
  const used = seen.find((c) => c.used);
  if (used) return used.key;
  return [...seen].sort((a, b) => a.box.top - b.box.top || a.box.left - b.box.left)[0]?.key ?? null;
}

const isField = (el) => !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName || ''));

function onKeyDown(e) {
  if (!(e.ctrlKey || e.metaKey) || e.shiftKey || e.altKey || e.defaultPrevented) return;
  if (String(e.key).toLowerCase() !== 'f') return;
  const own = [..._controls].find((c) => c.node.contains(e.target));
  if (isField(e.target) && !own) return;
  const key = own || pickControl([..._controls].map((c) => {
    const root = rootOf(c.node);
    return { key: c, used: root === _used, box: inLayer(root, null) ? null : visibleBox(root) };
  }));
  if (!key) return;
  e.preventDefault();
  key.open();
}

const onUse = (e) => {
  for (const c of _controls) {
    const root = rootOf(c.node);
    if (root?.contains(e.target)) { _used = root; return; }
  }
};

export default function useFindShortcut(nodeRef, inputRef, open, setOpen) {
  const live = useRef(null);
  live.current = () => {
    if (!open) setOpen(true);
    // After the box is there; also when it is open already, so typing replaces the term.
    setTimeout(() => { inputRef?.current?.focus(); inputRef?.current?.select(); }, 0);
  };
  useEffect(() => {
    const entry = { node: nodeRef.current, open: () => live.current() };
    if (!_controls.size) {
      document.addEventListener('keydown', onKeyDown);
      document.addEventListener('pointerdown', onUse, true);
    }
    _controls.add(entry);
    return () => {
      _controls.delete(entry);
      if (_controls.size) return;
      document.removeEventListener('keydown', onKeyDown);
      document.removeEventListener('pointerdown', onUse, true);
    };
  }, [nodeRef]);
}
