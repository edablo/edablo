// SPDX-License-Identifier: AGPL-3.0-or-later
// components/StepBar.jsx -- the numbered step strip, ONE copy (T1531).
//
// It was written for the multi-step record FORM (T711) and lived inside
// RecordFormModal. The stage widget needs the identical strip for a different
// meaning -- a STATUS path rather than a form's pages -- and the audit that asked
// for the widget reported `grep 'approval|stepper'` returning zero, which is true
// about the NAME and false about the mechanism. Writing a second strip because the
// first one is called something else is how this repo ended up with six private
// copies of one number formatter (T1474).
//
// So the element is shared and the MEANING stays with the caller:
//   form   -- `index` is the page you are on; earlier pages are revisitable
//   stages -- `index` is the record's current status; earlier stages are history
// Both need the same three states, which is the whole reason this is one file:
// current emphasised, past dimmed but legible, future faint.
//
// T2479: on a phone the strip WRAPS, so no step is cut at the edge. Wider screens
// keep one line, where the horizontal scroll is load-bearing: without it later
// steps are clipped (T711). Keep `overflow-x-auto` and the hidden scrollbar
// together -- a visible bar inside a 28px strip eats the labels.
//
// T1663: hiding the scrollbar left NOTHING in its place -- no arrows, no edge
// hint -- and, worse, nothing scrolled the strip to the step you are actually on.
// The two halves are not equally bad. "I cannot tell there is more" is a missing
// affordance; "I cannot see where I am" is the strip lying about the state, and at
// eight stages the current one sits off-screen from the moment it becomes current.
// Both are fixed here, and deliberately in ONE place: they share the scroll box, so
// splitting them across two changes would have meant two owners of one ref.
//   * arrows, matching the three sibling strips (SectionNav, UserDropdownBar,
//     UserTabsBar) rather than inventing a fourth idiom -- that is the house
//     answer to "the scrollbar is visually in the way".
//   * the scroll STATE comes from useScrollEdges (T1589), not from a private
//     canLeft/canRight pair. The siblings each grew their own, and each of them
//     misses the case the hook exists for: `steps` growing while nothing scrolled
//     and the box kept its size. Reusing it is why this file has no scroll
//     bookkeeping of its own.
// <ScrollEdges/> (the touch-only gradient) is intentionally NOT added on top: the
// three siblings show arrows and nothing else, and a strip that hints differently
// from its neighbours is a fifth idiom. It is one line to add if the maintainer wants it.
import { memo, useRef, useEffect } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import { useScrollEdges } from '../hooks/useScrollEdges';

// How far one arrow press travels. A fraction of the box, not a fixed pixel count:
// the strip is 140px-capped labels on a phone and full labels on a desktop, so a
// constant would be either a crawl or a jump depending on where you are.
const PAGE = 0.8;

/**
 * @param steps    labels, in order. Empty renders nothing at all.
 * @param index    the step that is CURRENT (0-based). -1 = none is.
 * @param onPick   optional. Called with the index when a step is activated;
 *                 a step is only clickable when `canPick` says so.
 * @param canPick  optional predicate (i) => boolean. Absent = nothing is clickable,
 *                 which is the honest default: a strip that looks pressable and
 *                 does nothing is worse than one that plainly does not.
 */
function StepBar({ steps = [], index = -1, onPick = null, canPick = null, label = null }) {
  const boxRef = useRef(null);
  const { ref, edges, remeasure } = useScrollEdges(boxRef);

  // Bring the CURRENT step into view whenever it changes. Keyed on `index`, not on
  // a click: both callers move the step programmatically as well -- the form jumps
  // to the first page that failed validation, and the stage strip follows the
  // record's status -- so binding this to the pointer would fix the half that was
  // never broken. Guarded on `scrollable` so a strip that fits triggers no scroll
  // at all: scrollIntoView walks every scrollable ancestor, and the one thing this
  // must never do is move the dialog around the step it is pointing at.
  useEffect(() => {
    if (!edges.scrollable || index < 0) return;
    const el = boxRef.current;
    const active = el && el.querySelector('[aria-current="step"]');
    if (active) active.scrollIntoView({ block: 'nearest', inline: 'center' });
  }, [index, edges.scrollable]);

  if (!steps.length) return null;
  const pickable = (i) => Boolean(onPick && canPick && canPick(i));
  const nudge = (dir) => {
    const el = boxRef.current;
    if (!el) return;
    el.scrollBy({ left: dir * el.clientWidth * PAGE, behavior: 'smooth' });
    // scrollBy is animated, so the edge state that decides whether THIS arrow
    // should still exist settles a few frames later. The hook listens to scroll,
    // but a smooth scroll that ends exactly at an edge can land without a final
    // event in some engines; remeasuring costs one comparison and no render when
    // nothing moved.
    setTimeout(remeasure, 300);
  };
  const arrow = 'shrink-0 px-1 text-fg-faint hover:text-fg-muted';

  return (
    <div className="flex items-center min-w-0">
      {edges.scrollable && !edges.atStart && (
        <button type="button" data-tap aria-label="Scroll steps left" onClick={() => nudge(-1)}
                className={arrow} style={{ lineHeight: 0 }}><ChevronLeft size={14} /></button>
      )}
      <ol ref={ref} className="flex items-center gap-1 text-2xs overflow-x-auto max-sm:flex-wrap"
          style={{ scrollbarWidth: 'none', msOverflowStyle: 'none' }}
          aria-label={label || undefined}>
        {steps.map((t, i) => {
          const current = i === index, past = i < index;
          const on = pickable(i);
          return (
            <li key={i} className="flex items-center gap-1 shrink-0">
              <button type="button" onClick={on ? () => onPick(i) : undefined} disabled={!on}
                      aria-current={current ? 'step' : undefined}
                      className={'flex items-center gap-1.5 shrink-0 rounded-lg px-2 h-7 '
                        + (current ? 'bg-accent-tint/20 text-accent font-medium'
                          : past ? 'text-fg-2' : 'text-fg-faint')
                        + (on ? ' hover:bg-surface-2' : ' cursor-default')}>
                <span className={'w-4 h-4 shrink-0 rounded-full flex items-center justify-center text-2xs tabular-nums '
                  + (i <= index ? 'bg-accent text-accent-fg' : 'border border-line')}>{i + 1}</span>
                <span className="truncate max-w-[140px]">{t}</span>
              </button>
              {i < steps.length - 1 && <span className="w-4 h-px bg-line shrink-0 max-sm:hidden" />}
            </li>
          );
        })}
      </ol>
      {edges.scrollable && !edges.atEnd && (
        <button type="button" data-tap aria-label="Scroll steps right" onClick={() => nudge(1)}
                className={arrow} style={{ lineHeight: 0 }}><ChevronRight size={14} /></button>
      )}
    </div>
  );
}

export default memo(StepBar);
