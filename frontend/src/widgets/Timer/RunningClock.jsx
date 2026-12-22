// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timer/RunningClock.jsx -- T1454: the per-second tick, alone in a leaf.
//
// The tick used to be state of the widget ROOT: `now` lived in useTimerEntries
// (T1478 moved it there together with the rest of the running-stretch state),
// so every second React re-rendered TimerWidget, its toolbar, the user-filter
// bar and the whole day list -- up to 200 entries, each one running the colour
// rules through rowPaint -- in order to move one digit. The reader is usually
// working in a DIFFERENT widget on the page while a stretch runs, and on a
// phone that steady 1 Hz render is battery.
//
// The clock is the only thing that wants the tick, so the tick lives where the
// clock is DRAWN and nothing above it re-renders. Three places need it and they
// are the same component with different arithmetic:
//   * the big clock in the toolbar   -- base 0, fmtElapsed
//   * the day total beside "Today"   -- base = the closed stretches, fmtSpan
//   * the running row (or its group) -- base = the group's other stretches
//
// It renders TEXT, not an element: the wrappers that carry data-timer-clock /
// data-timer-total and their classes stay exactly where they were, so the DOM
// the smoke tests and the touch census read is unchanged.
//
// `startedAt` null means nothing is running: no interval is created at all and
// `base` is rendered once (an idle widget must not hold a timer -- that was
// already true of the old effect, and losing it here would have been a quiet
// regression in the opposite direction).
import { useState, useEffect } from 'react';

export default function RunningClock({ startedAt = null, base = 0, fmt }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!startedAt) return undefined;
    // Re-read on mount/restart: `now` seeded at first render would otherwise be
    // stale by however long the widget sat idle before this stretch started.
    setNow(Date.now());
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [startedAt]);
  const live = startedAt ? Math.max(0, Math.round((now - Date.parse(startedAt)) / 1000)) : 0;
  return fmt(base + live);
}
