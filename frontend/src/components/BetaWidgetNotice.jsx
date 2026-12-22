// SPDX-License-Identifier: AGPL-3.0-or-later
// components/BetaWidgetNotice.jsx
// T1411 (the maintainer, 2026-09-05): what a BETA widget shows when the page it sits on
// is served by a build that does not offer it.
//
// It says so instead of leaving a hole, for the reason T1123 gives one level up
// and T1342 gives for paper: absence carries two meanings at once -- "this
// widget was deleted" and "this widget is not available here" -- and only one
// of them is true. A reader who finds a gap cannot tell which, and neither can
// the designer who put the widget there.
//
// Deliberately NOT the picker's behaviour. Off beta the picker omits these
// widgets entirely, because offering one you cannot obtain is an empty promise;
// here the widget already exists on the page, so the honest answer is a reason.
// T1414: it also PUBLISHES why it is here. Without that the printer sees no state
// for this id and falls back to its own rule -- "Not printed - this view was not
// open" for a view, "the clock was not on screen" for an instrument. Both are true
// sentences pointing at the wrong culprit: they send the reader after a user who
// forgot to open something, when the cause is a widget that is in beta. The signal
// travels as STATE rather than as a Python-side flag on purpose: a beta list in the
// backend would be a second copy of the widget registry.
import usePrintState from '../hooks/usePrintState';
import { useAuth } from '../context/AuthContext';   // T1468: the designer gets one more sentence than the reader
import { canDesign } from '../utils/roles';

export default function BetaWidgetNotice({ label, widgetId = null }) {
  const { user } = useAuth();
  usePrintState(widgetId, () => ({ kind: 'beta', label }));
  return (
    <div className="flex flex-col items-center justify-center gap-1 bg-canvas rounded-xl px-3 text-center h-full">
      <span className="text-2xs" style={{ fontWeight: 700, letterSpacing: '0.04em', color: 'var(--fg-muted)' }}>BETA</span>
      {/* T1468: "channel" is infrastructure -- a cookie name (edablo_channel) that
          a tenant's user has never heard of, in a sentence written for them. The
          reader is told what is true FOR THEM; the designer, who can act on it,
          gets the word that names the mechanism. */}
      <span className="text-2xs text-fg-faint">
        {label} is still being tested and is not available here yet.
        {canDesign(user) ? <span className="block text-fg-faint">(beta — visible on the beta channel)</span> : null}
      </span>
    </div>
  );
}
