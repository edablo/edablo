// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useCalendarScale.js -- the two axes the VIEWER controls
// (T1179 S4, split out of index.jsx at 1682 lines).
//
// Time scale and weekend mode share one shape and one trap, which is why they
// travel together: each persists the viewer's own pick per widget, each has a
// designer DEFAULT that only seeds the fallback, and each can be LOCKED by the
// designer -- and a locked axis has to be derived from config at RENDER time,
// not at state init. Deriving it at init was the bug T284 fixed: flipping the
// lock in the editor did nothing until a remount, a stale stored pick could
// outrank the designer, and unlocking did not fall back to that pick.
//
// The menu anchors and the draft inputs stay in the widget: they are render
// state that dies with the popover, not the axis itself. The clamps stay in
// here too -- setScale already applies them, so exporting them would hand the
// caller a second, skippable way to do the same thing.
import { useCallback, useEffect, useRef, useState } from 'react';

import { readRaw, writeRaw } from '../../utils/storage';
import {
  CUSTOM_MAX, CUSTOM_MIN, CUSTOMW_MAX, CUSTOMW_MIN, SCALE_ORDER, WKND_MODES,
} from './constants';

export function useCalendarScale({
  widgetId, tableId,
  defaultWeekendMode, lockWeekend,
  defaultScale, defaultCustomDays, defaultCustomWeeks, lockScale,
}) {
    // Weekend display mode -- persisted per widget in localStorage. T284: the
    // designer default seeds the fallback (same contract as defaultScale --
    // the viewer's own LS pick still wins unless the axis is locked below).
    const wkndDef = WKND_MODES.includes(defaultWeekendMode) ? defaultWeekendMode : 'show';
    const lsWkndKey = `edablo_cal_wknd_${widgetId || tableId || 'def'}`;
    const [weekendMode, setWeekendMode] = useState(() => {
      return readRaw(lsWkndKey) || wkndDef;
    });
    const setWeekend = useCallback((next) => {
      setWeekendMode(() => { writeRaw(lsWkndKey, next); return next; });
    }, [lsWkndKey]);

    // T278 time scale -- the viewer's own pick persists per widget (same LS
    // pattern as the weekend mode) and wins over the designer default. Stored as
    // 'custom:5' / 'customw:3' so one key carries both the scale and its span.
    // T278c: a stored span from before the split can exceed today's ceilings
    // (Custom used to run to 14 days), so every read clamps -- an old 'custom:14'
    // lands on the 6-day maximum instead of rendering an unreadable strip.
    const lsScaleKey = `edablo_cal_scale_${widgetId || tableId || 'def'}`;
    const clampD = (v, f) => Math.min(CUSTOM_MAX,  Math.max(CUSTOM_MIN,  parseInt(v, 10) || f));
    const clampW = (v, f) => Math.min(CUSTOMW_MAX, Math.max(CUSTOMW_MIN, parseInt(v, 10) || f));
    const [scaleState, setScaleState] = useState(() => {
      const dDef = clampD(defaultCustomDays, 3);
      const wDef = clampW(defaultCustomWeeks, 3);
      const raw = readRaw(lsScaleKey);
      if (raw) {
        const mw = String(raw).match(/^customw:(\d+)$/);
        if (mw) return { scale: 'customWeeks', customDays: dDef, customWeeks: clampW(mw[1], wDef) };
        const md = String(raw).match(/^custom:(\d+)$/);
        if (md) return { scale: 'custom', customDays: clampD(md[1], dDef), customWeeks: wDef };
        if (SCALE_ORDER.includes(raw)) return { scale: raw, customDays: dDef, customWeeks: wDef };
      }
      const def = (defaultScale === 'custom' || defaultScale === 'customWeeks' || SCALE_ORDER.includes(defaultScale)) ? defaultScale : 'month';
      return { scale: def, customDays: dDef, customWeeks: wDef };
    });
    // T284: a locked axis is derived from CONFIG at render time, not from state
    // init -- so flipping the lock in the editor takes effect without a remount,
    // the viewer's stale LS pick cannot override the designer, and unlocking
    // falls straight back to that persisted pick.
    const lockedScale = (defaultScale === 'custom' || defaultScale === 'customWeeks' || SCALE_ORDER.includes(defaultScale)) ? defaultScale : 'month';
    const effScaleState = lockScale
      ? { scale: lockedScale, customDays: clampD(defaultCustomDays, 3), customWeeks: clampW(defaultCustomWeeks, 3) }
      : scaleState;
    const { scale, customDays, customWeeks } = effScaleState;
    const setScale = useCallback((next, span) => {
      setScaleState((prev) => {
        const d = next === 'custom'      && span != null ? clampD(span, prev.customDays)  : prev.customDays;
        const w = next === 'customWeeks' && span != null ? clampW(span, prev.customWeeks) : prev.customWeeks;
        writeRaw(lsScaleKey, next === 'custom' ? `custom:${d}` : next === 'customWeeks' ? `customw:${w}` : next);
        return { scale: next, customDays: d, customWeeks: w };
      });
    }, [lsScaleKey]);
    // T2395: a CHANGE of the designer's default is an act, not a fallback. The two
    // states above read the defaults once, at mount, so a designer who picked
    // Week or Hide in the setup saw the calendar stay exactly as it was (found
    // while filming the Calendar tutorial). When a default changes under a
    // mounted widget, it now becomes the shown value, and the stored pick with
    // it -- the same thing the toolbar does. Mount itself changes nothing: a
    // viewer's own earlier pick still wins over an unchanged default.
    const seen = useRef({ scale: defaultScale, days: defaultCustomDays, weeks: defaultCustomWeeks, wknd: defaultWeekendMode });
    useEffect(() => {
      const was = seen.current;
      seen.current = { scale: defaultScale, days: defaultCustomDays, weeks: defaultCustomWeeks, wknd: defaultWeekendMode };
      if (was.scale !== defaultScale || was.days !== defaultCustomDays || was.weeks !== defaultCustomWeeks) {
        const def = (defaultScale === 'custom' || defaultScale === 'customWeeks' || SCALE_ORDER.includes(defaultScale)) ? defaultScale : 'month';
        setScale(def, def === 'custom' ? defaultCustomDays : def === 'customWeeks' ? defaultCustomWeeks : undefined);
      }
      if (was.wknd !== defaultWeekendMode) setWeekend(wkndDef);
    }, [defaultScale, defaultCustomDays, defaultCustomWeeks, defaultWeekendMode, wkndDef, setScale, setWeekend]);

    const isMonth  = scale === 'month';
    // Monday-aligned 7-column rows -- the only layouts where a weekend mode means
    // anything. Day/3day/custom-days windows are rolling, so their columns ARE the
    // days. Custom weeks joins the aligned family: it IS week/2week with any N.
    const aligned  = isMonth || scale === 'week' || scale === '2week' || scale === 'customWeeks';
    const wkndPick = lockWeekend ? wkndDef : weekendMode;   // T284
    const effWeekendMode = aligned ? wkndPick : 'show';

  return {
    weekendMode, setWeekend, wkndDef, effWeekendMode,
    scale, customDays, customWeeks, setScale,
    isMonth, aligned,
  };
}
