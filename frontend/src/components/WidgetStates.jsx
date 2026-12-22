// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetStates.jsx -- T1491: the three boxes every widget draws when
// it has nothing to draw.
//
// `h-full flex items-center justify-center text-xs text-fg-faint` stood in 22
// files, character for character. The audit counted TEN; the twelve that joined
// since are the `Lazy*` wrappers added the same week, each pasting the string
// into its own Suspense fallback -- which is what this file is really about. A
// repeated class chain is not ugly, it is a decision (how does an empty widget
// look?) recorded in twenty-two places, so changing it means finding all of them.
//
// The TEXT stays at the call site, always. These take children, never a label of
// their own and never a default string: the widgets are translated (T1447), and
// a default parameter is evaluated where the component is DEFINED, where `t`
// does not exist -- the trap that bit CommentsWidget's `submitLabel = 'Send'`.
//
// What is deliberately NOT here: Timer's inline notice (it sits inside the
// toolbar row, not as a strip across the widget) and the table's own empty
// states (they live in the grid's body and carry its column geometry). Same
// words on screen, different box -- and this file is about the box.

/** The centred, muted box: "Loading…", "No records", "Pick a table first". */
export function ViewState({ className = '', children, ...rest }) {
  return (
    <div className={'h-full flex items-center justify-center text-xs text-fg-faint ' + className} {...rest}>
      {children}
    </div>
  );
}

/** The same box, named for the two cases that read differently at a call site. */
export const ViewEmpty = ViewState;
export const ViewLoading = ViewState;

/**
 * The strip four of the new widgets grew in one week: one line across the top
 * saying either what the DESIGNER still has to choose (setup) or what just
 * FAILED (error). They are two different sentences with one shape, and the
 * distinction is the triangle's colour -- T1431's rule that a network failure
 * must not be reported as a setup mistake.
 */
export function SetupIssueStrip({ issue = null, error = null, icon: Icon = null }) {
  if (!issue && !error) return null;
  return (
    <div className="px-2.5 py-1 text-2xs border-b border-line shrink-0 flex items-center gap-1.5 text-fg-faint">
      {Icon ? <Icon size={12} className={error ? 'text-danger' : ''} /> : null}
      <span className="truncate">{error ?? issue}</span>
    </div>
  );
}
