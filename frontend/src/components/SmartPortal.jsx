// SPDX-License-Identifier: AGPL-3.0-or-later
// SmartPortal.jsx — universal anchor-aware portal using @floating-ui/dom
// Replaces all manual getBoundingClientRect + hardcoded height flip logic.
// Usage: <SmartPortal anchor={btnRef|element} placement="bottom-end" onClose={fn} zIndex={9999}>
import { useState, useRef, useEffect, useLayoutEffect } from 'react';
import { createPortal } from 'react-dom';
import { computePosition, flip, shift, offset, size, autoUpdate } from '@floating-ui/dom';
import useEscapeKey from '../hooks/useEscapeKey';
import { Z } from '../constants';   // T1488: the layer scale

// T888: resolve whatever was passed as `anchor` to a REAL DOM node. SmartPortal
// also accepts a floating-ui VIRTUAL anchor -- a plain { getBoundingClientRect }
// sitting at the cursor, which is what every context menu in the app passes.
// That object is not a node; it may carry `contextElement` pointing at the real
// one (floating-ui's own convention, e.g. SectionedCanvas). `nodeType === 1`
// rather than `instanceof Element` so a node from another document still counts.
function asElement(x) { return (x && x.nodeType === 1) ? x : null; }
function anchorNodeOf(anchor) { return asElement(anchor) || asElement(anchor?.contextElement); }

// T872: the [data-portal] marker now comes from utils/portal.js, whose wrapper is
// deliberately style-free (no stacking context, so wrapped modals keep their own
// fixed layout). That means the nearest [data-portal] ancestor usually reports
// z-index: auto -- reading only that element would leave a nested dropdown BEHIND
// the modal that opened it. Walk the ancestor chain instead and stack above the
// highest z-index actually in effect. Math.max never lowers the default, so an
// anchor under some z-indexed layout wrapper cannot push the popover down.
// T888: the walk takes the RESOLVED node, never the raw anchor. getComputedStyle
// rejects a non-Element and throws DURING RENDER, so a cursor-anchored menu took
// the whole app down to the root error boundary in main.jsx. A virtual anchor
// with no contextElement has no computed style to read at all -> the zIndex prop
// stands, exactly as it did before T872.
function effectiveZIndex(anchorNode, baseZ) {
  let eff = baseZ;
  for (let el = anchorNode; el && el !== document.body; el = el.parentElement) {
    const z = parseInt(getComputedStyle(el).zIndex, 10);
    if (Number.isFinite(z)) eff = Math.max(eff, z + 1);
  }
  return eff;
}

export default function SmartPortal({
  anchor,
  onClose,
  placement = 'bottom-end',
  zIndex = Z.popover,   // T1488: same number, now with a name
  // T995: opt-in for popovers the user can RESIZE. Off, the panel is confined to
  // the gap between the anchor and the viewport edge (see the size() note), which
  // on a phone can be a couple of hundred pixels -- the LinkedRecordPicker filled
  // that gap and then a vertical drag did nothing at all, while a horizontal one
  // still had room (the maintainer, 2026-08-11). On, the panel may cover its own anchor and
  // slide to stay in frame, so the cap becomes the SCREEN rather than the gap.
  overlapAnchor = false,
  children,
}) {
  const floatRef = useRef(null);
  const [coords, setCoords] = useState({ top: -9999, left: -9999 });

  // accept both a React ref ({ current: el }) and a plain DOM element.
  // T2202 (GlitchTip EDABLO-FRONTEND-3E): `anchor?.current ?? anchor` handed the
  // REF ITSELF to floating-ui whenever `.current` was still null -- the object is
  // truthy, has no getBoundingClientRect, and computePosition rejected with a
  // TypeError nobody caught. A ref resolves to its `.current`, null or not.
  const anchorEl = (anchor && typeof anchor === 'object' && 'current' in anchor) ? anchor.current : anchor;

  // Position via floating-ui autoUpdate: runs on mount + real geometry changes
  // (scroll / resize / layout-shift), NOT on every React render. Coords are rounded-lg so
  // sub-pixel flip oscillation cannot perpetually re-trigger setCoords (which previously
  // froze the tab when a panel sat near a viewport edge).
  useLayoutEffect(() => {
    const el = anchorEl;
    const fl = floatRef.current;
    // A real node or a virtual anchor ({ getBoundingClientRect }) -- anything else
    // cannot be positioned against, so there is nothing to do yet.
    if (!el || typeof el.getBoundingClientRect !== 'function' || !fl) return;
    const update = () => {
      computePosition(el, fl, {
        strategy: 'fixed',
        placement,
        middleware: [
          offset(4), flip({ padding: 8 }),
          // crossAxis shifting only with overlapAnchor: it lets the panel move
          // ALONG the placement axis, i.e. over the anchor. That is precisely
          // what a resizable panel needs on a short viewport and precisely what
          // a menu must never do, so it stays opt-in.
          shift({ padding: 8, crossAxis: overlapAnchor }),
          // T316: flip/shift place the panel but never SHRINK it. A popover
          // taller than the space on BOTH sides of the anchor (the resizable
          // LinkedRecordPicker persists its height, up to 85vh) still overflowed
          // the viewport after the flip, putting its footer (Done / Clear all)
          // under the taskbar, unreachable. size() publishes the real available
          // box as CSS vars on the wrapper; consumers opt in with
          // maxHeight: 'var(--sp-max-h, ...)'. Floors keep a sliver of an
          // anchor position from crushing the panel into unusability.
          // T995: with overlapAnchor the published box is the VISUAL viewport,
          // not availableWidth/Height -- the gap stops being a limit once the
          // panel is allowed to cover the anchor, and shift() is then what keeps
          // the footer on screen. visualViewport rather than innerHeight because
          // the picker autofocuses its search field: with the keyboard open,
          // innerHeight still reports the space the keyboard is sitting on.
          size({
            padding: 8,
            apply({ availableWidth, availableHeight, elements }) {
              const vv = elements.floating.ownerDocument?.defaultView?.visualViewport || null;
              const roomH = overlapAnchor ? (vv?.height ?? window.innerHeight) - 16 : availableHeight;
              const roomW = overlapAnchor ? (vv?.width ?? window.innerWidth) - 16 : availableWidth;
              elements.floating.style.setProperty('--sp-max-h', `${Math.round(Math.max(200, roomH))}px`);
              elements.floating.style.setProperty('--sp-max-w', `${Math.round(Math.max(220, roomW))}px`);
            },
          }),
        ],
      }).then(({ x, y }) => {
        const nx = Math.round(x), ny = Math.round(y);
        setCoords(prev => (prev.top === ny && prev.left === nx ? prev : { top: ny, left: nx }));
      });
    };
    return autoUpdate(el, fl, update);
  }, [anchorEl, placement, overlapAnchor]);

  useEffect(() => {
    if (!onClose) return;
    const handle = e => {
      const el = anchorEl;
      if (el?.contains?.(e.target)) return;
      if (floatRef.current?.contains(e.target)) return;
      if (e.target.closest?.('[data-dropdown-keep]')) return;
      onClose();
    };
    document.addEventListener('mousedown', handle, true);
    return () => document.removeEventListener('mousedown', handle, true);
  }, [onClose, anchorEl]);

  // T1345: the other half of "every picker/dropdown/popover: Escape AND click-away".
  // Click-away lived here from the start; Escape was left to each caller, and 16 of the
  // ~70 callers never wrote it -- including three where a comment PROMISED it
  // (ColumnSettingsPopover) -- so those popovers could only be dismissed with the mouse.
  // It belongs here for the same reason click-away does: it is a property of being a
  // floating layer, not of any one menu. A caller that already registers its own
  // useEscapeKey is unaffected -- the stack fires only the topmost handler, and both
  // handlers close the same thing anyway.
  useEscapeKey(onClose, !!onClose);

  // If this portal's anchor lives inside another portal we (a) mark ourselves
  // with data-dropdown-keep so the outer SmartPortal's mousedown guard ignores
  // clicks inside us (fixes nested-portal click-away false-positive), AND
  // (b) STACK ABOVE that host portal. Without (b) a nested dropdown keeps the
  // default z (9999) while its host popover may sit higher (e.g.
  // ColumnSettingsPopover = 10100) -> the dropdown opens *underneath* the host
  // and looks dead (linked-card Photo/Row 1/Rows 2-3 pickers were unclickable).
  // T888: both the nesting probe and the z-index walk run on the RESOLVED node,
  // so a virtual anchor that names its contextElement is treated like the real
  // element it stands for, and one that names nothing simply answers "not
  // nested, no ancestor z" instead of throwing.
  const anchorNode = anchorNodeOf(anchorEl);
  const hostPortal = anchorNode?.closest?.('[data-portal]') || null;
  const isNested = !!hostPortal;
  const effZIndex = effectiveZIndex(anchorNode, zIndex);
  return createPortal(
    <div ref={floatRef} data-portal="" {...(isNested ? { 'data-dropdown-keep': '' } : {})} style={{ position: 'fixed', top: coords.top, left: coords.left, zIndex: effZIndex }}>
      {children}
    </div>,
    document.body
  );
}
