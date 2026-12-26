// SPDX-License-Identifier: AGPL-3.0-or-later
// components/rawData/TrashPopover.jsx
// T2629: the button with a count and the panel under it, shared by "Recently deleted
// fields" (T1045) and "Recently deleted records" in the toolbar of Databases. Taken out
// of TrashedFieldsButton unchanged, so the two lists cannot drift apart.
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import portal from '../../utils/portal';
import useModalResize, { ResizeHandle } from '../../hooks/useModalResize';
import useEscapeKey from '../../hooks/useEscapeKey';
import useNarrowViewport from '../../hooks/useNarrowViewport';

// T1315 (the maintainer: "pokaz wiecej w domyslnym widoku, x2 elementow"). The default cap is
// measured, not written down: the panel opens ~180px down and only ever has
// `innerHeight - top` to live in. So: take the room below the box, ceiling it at twice
// T1314's 420. Measured in a layout effect, before paint, so nothing jumps. A manual
// resize still overrides this: sizeStyle is spread last and carries `maxHeight: none`.
const CAP_CEILING = 840;
const CAP_FLOOR   = 220;   // never collapse to a sliver on a tiny viewport

export default function TrashPopover({
  icon: Icon, title, heading, count, open, setOpen,
  widthClass = 'w-[300px]', resizeTitle = 'Drag to resize the panel', children, footer = null,
}) {
  const wrapRef = useRef(null);
  // T1314: the shared resize hook, never a local copy (T855). `centered: false`: a
  // popover pinned under its trigger grows 1:1 with the pointer. `anchor: 'right'`: it
  // is held by its RIGHT edge and widens LEFTWARD (T1285). min* go below the hook's
  // defaults because the panel is 300px wide.
  const { boxRef, sizeStyle, startResize } = useModalResize({
    minW: 240, minH: 160, centered: false, anchor: 'right',
  });
  const [capH, setCapH] = useState(null);
  // T2629: on a phone the list of tables lies OVER the toolbar and covered the left half of
  // the panel (names and ticks). There the panel leaves the toolbar: into <body>, over the
  // whole width, under the button or higher when too little room is left below it.
  const narrow = useNarrowViewport();
  const [top, setTop] = useState(0);
  useLayoutEffect(() => {
    if (!open) return undefined;
    const measure = () => {
      const el = boxRef.current, wrap = wrapRef.current;
      if (!el || !wrap) return;
      const at = narrow ? Math.max(8, Math.min(wrap.getBoundingClientRect().bottom + 4, window.innerHeight / 2))
                        : el.getBoundingClientRect().top;
      setTop(at);
      const room = window.innerHeight - at - 8;   // 8 = the hook's own edge gap
      setCapH(Math.min(CAP_CEILING, Math.max(CAP_FLOOR, room)));
    };
    measure();
    // T2629: opened while the page is still loading, the toolbar moves down once more (the bar
    // with Live / Designer comes late) and the foot of the panel left the screen. Same value =
    // no render, so a page that stands still pays nothing.
    const again = setInterval(measure, 500);
    window.addEventListener('resize', measure);
    return () => { clearInterval(again); window.removeEventListener('resize', measure); };
  }, [open, boxRef, narrow]);

  // Close on outside click / Escape. mousedown (not click) so the popover is
  // already gone by the time a click lands on whatever is underneath.
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (!wrapRef.current?.contains(e.target) && !boxRef.current?.contains(e.target)) setOpen(false); };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open, setOpen, boxRef]);
  // T1345: Escape on the shared stack (click-away keeps its own containment test).
  useEscapeKey(() => setOpen(false), open);

  // T1314: a CAPPED, SCROLLING column. The heading and the footer stay PUT and
  // only the list scrolls: a heading that scrolls away takes with it the
  // only label saying what you are looking at.
  const box = !open ? null : (
    <div
      ref={boxRef}
      className={`${narrow ? 'fixed inset-x-2 z-50' : `absolute right-0 top-full mt-1 z-30 ${widthClass}`} flex flex-col bg-surface border border-line rounded-xl shadow-menu p-2 pb-3.5`}
      style={{ ...(narrow ? { top } : {}), maxHeight: capH ? `${capH}px` : 'min(60vh, 420px)', ...(sizeStyle ? { ...sizeStyle, left: 'auto' } : {}) }}>
      <div className="shrink-0 text-2xs uppercase tracking-wide text-fg-faint px-1 pb-1.5">
        {heading}
      </div>
      {/* min-h-0 is what actually lets this shrink inside a flex column --
          without it the list keeps its content height and the cap above
          never bites. */}
      <div className="flex-1 min-h-0 overflow-y-auto">
        {children}
      </div>
      {footer}
      <ResizeHandle onPointerDown={startResize} title={resizeTitle} />
    </div>
  );

  return (
    <div className="relative" ref={wrapRef}>
      <button
        title={title}
        aria-expanded={open}
        onClick={() => setOpen(o => !o)}
        className={'relative p-1.5 rounded-lg transition-colors ' +
          (open ? 'bg-accent-bg text-accent'
                : count ? 'text-accent hover:bg-surface-2'
                        : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
        <Icon size={14} />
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
      {narrow && box ? portal(box) : box}
    </div>
  );
}
