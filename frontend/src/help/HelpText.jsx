// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/HelpText.jsx
// T1112 S2: the one way a registry entry reaches the screen.
//
// Two surfaces, chosen by the entry's tone (the maintainer 2026-08-22, variant B of the
// mockup):
//   info -> <HelpTip>  trigger only. The explanation lives in the tooltip.
//   warn -> <HelpNote> the entry's `short` stays visible, with the trigger next
//           to it for the full text. Text whose absence is discovered through a
//           leak or a silently empty column never hides completely.
//
// The trigger is ALWAYS VISIBLE, never revealed on hover of some parent. A
// hover-revealed hint is found only by someone who already knows it is there,
// which is precisely the user this is for.
//
// Positioning, flipping, nesting and click-away are SmartPortal's job (T888/T995)
// -- this file must not grow its own getBoundingClientRect.
import { useState, useRef, useCallback, useEffect, useId } from 'react';
import { Info, TriangleAlert } from 'lucide-react';
import SmartPortal from '../components/SmartPortal';
import HelpArticleModal from './HelpArticleModal';
import { useHelp } from './helpStore';   // T2647: the texts are not in the first load

const warned = new Set();

function entryOf(HELP, id) {
  if (!HELP) return null;       // on their way
  const e = HELP[id];
  if (!e && !warned.has(id)) {
    warned.add(id);
    // Loud once, never fatal: a missing key must not take a config panel down.
    console.warn(`[help] no registry entry for "${id}" -- add it in help/registry.js`);
  }
  return e || null;
}

function resolve(v, params) {
  return typeof v === 'function' ? v(params || {}) : v;
}

/** The text itself, for the few places that need the string rather than the UI. */
export function HelpLong({ id, params }) {
  const e = entryOf(useHelp(), id);
  return e ? resolve(e.long ?? e.short, params) : '';
}

/**
 * The trigger. Opens on hover and on focus, pins open on click (the only path
 * that works on touch), closes on Escape, on blur and on click-away.
 * The text is also exposed to assistive tech through aria-describedby, so
 * moving a paragraph in here never makes it unreachable.
 */
export function HelpTip({ id, params, tone, className = '' }) {
  const HELP = useHelp();
  const e = entryOf(HELP, id);
  const btnRef = useRef(null);
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [article, setArticle] = useState(null);
  // T1112 S6b: "Read more" lives INSIDE the tooltip, so a plain
  // onMouseLeave -> close unmounts the portal while the pointer is still
  // travelling towards the link and the link can never be reached by hover.
  // A short grace period, cancelled when the pointer lands on the tooltip
  // itself, is what makes the two behave as one hover target.
  const closeTimer = useRef(null);
  const cancelClose = useCallback(() => {
    if (closeTimer.current) { clearTimeout(closeTimer.current); closeTimer.current = null; }
  }, []);
  const closeSoon = useCallback(() => {
    cancelClose();
    closeTimer.current = setTimeout(() => setOpen(false), 160);
  }, [cancelClose]);
  useEffect(() => cancelClose, [cancelClose]);
  const descId = useId();
  const close = useCallback(() => { setOpen(false); setPinned(false); }, []);

  if (!e) return null;
  const body = resolve(e.long ?? e.short, params);
  const isWarn = (tone ?? e.tone) === 'warn';
  const Icon = isWarn ? TriangleAlert : Info;

  return (
    <>
      <button
        ref={btnRef}
        type="button"
        aria-label="More information"
        aria-describedby={descId}
        aria-expanded={open}
        className={
          'inline-flex items-center justify-center align-middle shrink-0 ml-1 rounded-full ' +
          (isWarn
            ? 'text-warn hover:opacity-70 focus-visible:opacity-70 '
            : 'text-fg-faint hover:text-accent focus-visible:text-accent ') +
          'focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent ' + className
        }
        onMouseEnter={() => { cancelClose(); setOpen(true); }}
        onMouseLeave={() => { if (!pinned) closeSoon(); }}
        onFocus={() => setOpen(true)}
        onBlur={() => { if (!pinned) setOpen(false); }}
        onKeyDown={(ev) => { if (ev.key === 'Escape') close(); }}
        onClick={(ev) => {
          // Touch has no hover: the click is the only way in, and the second
          // click is the only way out.
          ev.preventDefault();
          ev.stopPropagation();
          const next = !pinned;
          setPinned(next);
          setOpen(next);
        }}
      >
        <Icon size={12} aria-hidden="true" />
      </button>
      {/* Always in the tree, so a screen reader reaches the text whether or not
          the tooltip is currently rendered. */}
      <span id={descId} className="sr-only">{body}</span>
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={close}>
          <div
            role="tooltip"
            className="bg-popover border border-line rounded-xl shadow-menu px-3 py-2 text-2xs leading-relaxed text-fg-2 w-64 max-w-[var(--sp-max-w,16rem)]"
            onMouseEnter={cancelClose}
            onMouseLeave={() => { if (!pinned) closeSoon(); }}
          >
            {body}
            {/* T1112 S6b: the tooltip answers "what does this do"; the article
                answers "how do I work with it". Only rendered when the entry
                actually carries a kb path -- a Read more that leads nowhere is
                worse than no link. */}
            {e.kb && (
              <button
                type="button"
                className="mt-1.5 text-accent hover:underline"
                onMouseDown={(ev) => { ev.preventDefault(); ev.stopPropagation(); }}
                onClick={(ev) => { ev.preventDefault(); ev.stopPropagation(); close(); setArticle(e.kb); }}
              >
                Read more
              </button>
            )}
          </div>
        </SmartPortal>
      )}
      {article && <HelpArticleModal path={article} onClose={() => setArticle(null)} />}
    </>
  );
}

/**
 * Attaches the tooltip to an element that is ALREADY interactive -- a nav
 * button, a tab, a chip -- where HelpTip cannot go because a <button> inside a
 * <button> is invalid markup and breaks click handling. The child keeps its own
 * behaviour; this only adds hover/focus disclosure and aria-describedby.
 */
export function HelpAnchor({ id, params, children, disabled = false, className = '' }) {
  const HELP = useHelp();
  const e = entryOf(HELP, id);
  const ref = useRef(null);
  const [open, setOpen] = useState(false);
  const descId = useId();
  const close = useCallback(() => setOpen(false), []);

  // While the texts are on their way the wrapper is already there: adding it later would remount the child.
  if ((HELP && !e) || disabled) return children;
  const body = e ? resolve(e.long ?? e.short, params) : '';

  return (
    <span
      ref={ref}
      className={'block relative ' + className}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={close}
      onFocusCapture={() => setOpen(true)}
      onBlurCapture={close}
      onKeyDown={(ev) => { if (ev.key === 'Escape') close(); }}
    >
      {children}
      <span id={descId} className="sr-only">{body}</span>
      {open && body && (
        <SmartPortal anchor={ref} placement="right-start" onClose={close}>
          <div
            role="tooltip"
            className="bg-popover border border-line rounded-xl shadow-menu px-3 py-2 text-2xs leading-relaxed text-fg-2 w-64"
          >
            {body}
          </div>
        </SmartPortal>
      )}
    </span>
  );
}

/**
 * The warn surface: one visible line plus the trigger. `short` must stand on its
 * own -- see the note at the top of registry.js.
 */
export function HelpNote({ id, params, className = '' }) {
  const HELP = useHelp();
  const e = entryOf(HELP, id);
  if (!e) return null;
  const isWarn = e.tone === 'warn';
  // T1112: the warn block is a left rule on a tint, not a full box -- it sits
  // between a label and its control, where a boxed callout would read as an
  // error state on a panel that is working correctly. Colours come from the
  // --warn tokens (index.css), so dark mode is not a component's problem.
  return (
    <p
      className={
        (isWarn
          ? 'text-warn bg-warn-bg border-l-2 border-warn-line rounded-r-lg px-2 py-1.5 mt-1.5 '
          : 'text-fg-faint mt-1 ') +
        'text-2xs leading-snug ' + className
      }
    >
      {resolve(e.short, params)}
      <HelpTip id={id} params={params} />
    </p>
  );
}
