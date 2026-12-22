// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useLayoutsManagerOpen.js
// Is the record layouts and forms window open? While it is, the widget setup behind it
// must not close on an outside click (T44 S10b), or a click inside it would close it.
//
// T2507: only one setup window is open in the whole app (SetupWindow, T772), so the
// settings of a field in the form designer push the table's setup out. It was opened
// from there to choose the new form, so it comes back when the window closes: same
// widget, same view, same chapter. `setup` = { widgetId, sectionId, viewId } | null.
import { useEffect, useRef, useState } from 'react';

export default function useLayoutsManagerOpen(setup, reopen) {
  const [isOpen, setIsOpen] = useState(false);
  const now = useRef(null);
  useEffect(() => { now.current = { setup, reopen }; });
  useEffect(() => {
    let kept = null;
    const open = () => {
      setIsOpen(true);
      const s = now.current.setup;
      kept = s && { ...s, chapter: document.querySelector('[data-wcp-chapter]')?.dataset.wcpChapter };
    };
    const close = () => {
      setIsOpen(false);
      const s = kept;
      kept = null;
      if (!s || now.current.setup) return;
      now.current.reopen(s);
      // the panel mounts first, then it can be sent to its chapter
      setTimeout(() => window.dispatchEvent(new CustomEvent('edablo:wcp-nav', { detail: { section: s.chapter } })), 150);
    };
    window.addEventListener('edablo:open-record-layouts', open);
    window.addEventListener('edablo:record-layouts-closed', close);
    return () => {
      window.removeEventListener('edablo:open-record-layouts', open);
      window.removeEventListener('edablo:record-layouts-closed', close);
    };
  }, []);
  return isOpen;
}
