// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TimeNav.jsx
// T1472: earlier / today / later, in ONE shape.
//
// Three widgets navigate time and two of them already agreed: Timeline and
// Calendar both draw borderless chevrons at 16px with a bordered "Today" pill.
// The Scheduler was the outlier -- chevrons boxed in 7x7 borders at 14px and a
// Today carrying a CalendarDays icon -- so a page holding a scheduler beside a
// timeline looked like two products. The majority shape wins here; this is not a
// new look, it is the one two thirds of the app already used.
//
// The label is `children` rather than a prop, because Calendar's range label is
// also its date-picker trigger (T749) and Timeline's is plain text. A component
// that insisted on a string would have forced Calendar back out of the shared
// shape, which is how the drift started.
import { ChevronLeft, ChevronRight } from 'lucide-react';

export default function TimeNav({ onPrev, onToday, onNext, prevTitle, nextTitle, todayLabel = 'Today', children }) {
  const icon = 'p-1 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-2';
  return (
    <>
      <button type="button" onClick={onPrev} title={prevTitle} aria-label={prevTitle} className={icon}><ChevronLeft size={16} /></button>
      <button type="button" onClick={onToday} className="px-2 py-1 text-xs font-medium rounded-lg border border-line text-fg-2 hover:border-accent/60">{todayLabel}</button>
      <button type="button" onClick={onNext} title={nextTitle} aria-label={nextTitle} className={icon}><ChevronRight size={16} /></button>
      {children}
    </>
  );
}
