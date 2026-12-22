// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/longPress.js -- T711
// Long-press = the touch equivalent of a right click. iOS Safari never fires
// `contextmenu` and Android's long-press fights text selection, so every
// menu the app opens ONLY from onContextMenu (row menu, column menu, list row
// menu) was unreachable on a phone. Spread `longPressProps(handler)` next to
// the existing onContextMenu; the handler receives the same shape it already
// consumes (clientX/clientY, preventDefault, stopPropagation, currentTarget).
// Touch pointers only -- a mouse keeps its right button, a pen its barrel.
// Movement past 8 px (a scroll) or lift before 500 ms cancels. The click that
// the browser synthesises after the finger lifts is swallowed once, so the
// press does not also select / open the row it just opened a menu for.
// T2223: so are the compat mousedown / mouseup that come with it. The popup a
// press opens sits under the finger, and a backdrop that closes onMouseDown
// (BetaChannelModal) shut itself the moment the finger lifted.
// Exported (T1812): the calendar's hold-to-drag sensor uses the SAME two numbers,
// so a hold that opens a menu and a hold that lifts a chip can never disagree.
export const HOLD_MS = 500;
export const MOVE_PX = 8;
const SWALLOWED = ['mousedown', 'mouseup', 'click'];

export function longPressProps(handler) {
  if (!handler) return {};
  let timer = null, sx = 0, sy = 0;
  const clear = () => { if (timer) { clearTimeout(timer); timer = null; } };
  const swallowNextClick = () => {
    const stop = (e) => { e.stopPropagation(); e.preventDefault(); };
    for (const t of SWALLOWED) document.addEventListener(t, stop, { capture: true, once: true });
    setTimeout(() => SWALLOWED.forEach((t) => document.removeEventListener(t, stop, { capture: true })), 700);
  };
  return {
    onPointerDown: (e) => {
      if (e.pointerType !== 'touch' || !e.isPrimary) return;
      sx = e.clientX; sy = e.clientY;
      const target = e.currentTarget;
      clear();
      timer = setTimeout(() => {
        timer = null;
        swallowNextClick();
        handler({ clientX: sx, clientY: sy, currentTarget: target, target,
                  pointerType: 'touch', preventDefault() {}, stopPropagation() {} });
      }, HOLD_MS);
    },
    onPointerMove: (e) => {
      if (!timer) return;
      if (Math.abs(e.clientX - sx) > MOVE_PX || Math.abs(e.clientY - sy) > MOVE_PX) clear();
    },
    onPointerUp: clear,
    onPointerCancel: clear,
    onPointerLeave: clear,
  };
}
