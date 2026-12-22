// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useToolbarPopovers.js
// T1479 action (4): the calendar toolbar's three POPOVERS, out of a 1079-line
// function that sits on its own cap.
//
// One subject: where each popover opens, when it closes, and the drafts the
// scale menu holds while somebody is typing in it. The three were interleaved
// with fetching, drag-and-drop and 350 lines of JSX, and they share mechanics
// nobody could see while they were apart:
//
//  * ANCHORING is the same arithmetic three times -- measure the button, clamp
//    to the viewport, and flip ABOVE the button when the menu would not fit
//    below. The constants differ (208x360, 190x110) and nothing else does.
//  * EVERY ONE CLOSES ON ESCAPE, through the shared escape stack rather than a
//    local key handler, so the topmost surface wins.
//  * THE WEEKEND MENU ALSO CLOSES ON A REPAINT, and that is not an oversight in
//    the other two: a grid repaint moves the BUTTON the menu is anchored to, so
//    an open menu would sit next to nothing. The scale menu survives a repaint
//    because changing the scale is exactly what a person does while it is open;
//    the weekend menu has no such reason.
//
// The drafts are the subtle part. `customDraft` / `customWDraft` hold what the
// user has TYPED but not yet applied, and both are cleared when the menu opens
// -- so a half-typed "1" from last time never applies on the next open. Clearing
// them is also what `applyCustom` does on the way out, which is why the two live
// together rather than beside the scale state they eventually write.

import { useState, useRef, useCallback, useEffect } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';

export default function useToolbarPopovers({ cursor, size, scale, setScale, customDays, customWeeks }) {
const scaleBtnRef = useRef(null);
const [scaleMenu, setScaleMenu] = useState(null);       // { x, y } | null
const [customDraft, setCustomDraft] = useState(null);   // string while the days input is being edited
const [customWDraft, setCustomWDraft] = useState(null); // ditto for the weeks input (T278c)
const openScaleMenu = useCallback(() => {
  const r = scaleBtnRef.current?.getBoundingClientRect();
  if (!r) return;
  const W = 208, H = 360;
  const x = Math.max(8, Math.min(r.right - W, window.innerWidth - W - 8));
  const y = (r.bottom + H > window.innerHeight) ? Math.max(8, r.top - H) : r.bottom + 4;
  setCustomDraft(null);
  setCustomWDraft(null);
  setScaleMenu({ x, y });
}, []);
useEscapeKey(() => setScaleMenu(null), !!scaleMenu);
// T284: the weekend dropdown -- same open/anchor mechanics as the scale menu.
const wkndBtnRef = useRef(null);
const [wkndMenu, setWkndMenu] = useState(null);         // { x, y } | null
const openWkndMenu = useCallback(() => {
  const r = wkndBtnRef.current?.getBoundingClientRect();
  if (!r) return;
  const W = 190, H = 110;
  const x = Math.max(8, Math.min(r.right - W, window.innerWidth - W - 8));
  const y = (r.bottom + H > window.innerHeight) ? Math.max(8, r.top - H) : r.bottom + 4;
  setWkndMenu({ x, y });
}, []);
useEscapeKey(() => setWkndMenu(null), !!wkndMenu);
// T749: jump-to-date. The range label doubles as the trigger for the SHARED
// MiniCalendar (same control as table date cells / record fields), whose header
// carries year-step arrows -- going back three years is three clicks instead of
// 36 on the month arrow. Anchoring/click-away come from SmartPortal inside
// MiniCalendar; only Escape needs wiring here. Hooks live above the early
// returns below, per the house rule.
const dateBtnRef = useRef(null);
const [datePick, setDatePick] = useState(false);
useEscapeKey(() => setDatePick(false), datePick);
// Same anchor-invalidation contract as the day popover above: a grid repaint
// under the open menu moves its button, so close it.
useEffect(() => { setWkndMenu(null); }, [cursor, size, scale, customDays, customWeeks]);
const applyCustom = useCallback((raw, close) => {
  setScale('custom', raw ?? customDays);
  setCustomDraft(null);
  if (close) setScaleMenu(null);
}, [setScale, customDays]);
const applyCustomWeeks = useCallback((raw, close) => {
  setScale('customWeeks', raw ?? customWeeks);
  setCustomWDraft(null);
  if (close) setScaleMenu(null);
}, [setScale, customWeeks]);
  return {
    scaleBtnRef, scaleMenu, setScaleMenu, openScaleMenu,
    customDraft, setCustomDraft, customWDraft, setCustomWDraft,
    applyCustom, applyCustomWeeks,
    wkndBtnRef, wkndMenu, setWkndMenu, openWkndMenu,
    dateBtnRef, datePick, setDatePick,
  };
}
