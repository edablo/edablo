// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DesignerWidgetBadges.jsx -- T1479 slice 5: the three markers the
// Designer canvas draws in the top-right corner of a widget.
//
// They were 45 lines of JSX inside a 100-line render callback inside a
// 1316-line component, and the third one had to count the first two inline --
// twice, in a nested ternary -- to know where to sit. Here they are one list
// laid out by one rule, so adding a fourth marker is adding an entry.
//
// Six props, all plain values: no ref, no setter, no piece of designer state.
// That is the point of the seam. The order below is the reading order and it is
// deliberate: a BROKEN thing reads before a fact about a working one.
import { AlertTriangle, EyeDashed, EyeOff } from 'lucide-react';
import { OWNER_HIDDEN_TITLE } from './OwnerHiddenBadge';   // T697
import { badgeRightClass } from '../utils/designerWidgetModel';

export default function DesignerWidgetBadges({
  dead = false,          // the field this widget points at no longer exists
  brokenVis = false,     // its visibility rule references a field that is gone
  isConditional = false, // it has a live visibility rule
  conditionalOn = [],    // field TITLES that rule depends on
  ownerHidden = false,   // T697: the owner does not see it in Live
  isForm = false,        // wording only: a form says "field", a layout "widget"
  lastKnownTitle = null, // what the dead field was called, when we still know
}) {
  if (!dead && !brokenVis && !isConditional && !ownerHidden) return null;

  const badges = [];

  if (dead) {
    badges.push({
      key: 'dead',
      className: 'flex items-center justify-center w-5 h-5 rounded-full bg-amber-100 border border-amber-300 text-amber-700 shadow-sm cursor-help pointer-events-auto',
      title: 'Configuration needs attention — this field no longer exists'
        + (lastKnownTitle ? ' (was “' + lastKnownTitle + '”)' : '')
        + '. Open the widget settings to re-point it to a live field or delete it.',
      icon: <AlertTriangle size={12} className="shrink-0" />,
    });
  }

  if (brokenVis) {
    badges.push({
      key: 'brokenVis',
      className: 'flex items-center justify-center w-5 h-5 rounded-full bg-red-100 border border-red-300 text-red-700 shadow-sm cursor-help pointer-events-auto',
      title: 'This visibility condition references a field that no longer exists, so it no longer decides anything — the widget simply always shows. Open the widget settings to fix or remove the condition.',
      icon: <AlertTriangle size={12} className="shrink-0" />,
    });
  }

  if (isConditional) {
    // T947 S3 / T1263: an element whose visibility is conditional says so HERE
    // and only here. Preview renders the branch an end user gets (T939), where
    // the rule is meant to be invisible machinery. On a RECORD canvas it earns
    // the most: a widget with a false condition is rendered anyway, or it could
    // not be edited, so the rule is otherwise invisible until somebody opens the
    // Visible chapter. Deliberately NOT a circle (the maintainer, 2026-08-08): circles
    // are ALERTS; this is a fact about the element, the same register as the
    // required asterisk in FieldWidget.
    badges.push({
      key: 'conditional',
      className: 'flex items-center justify-center w-5 h-5 text-accent cursor-help pointer-events-auto',
      title: (isForm ? 'Conditional field' : 'Conditional widget')
        + ' — shown only while its rule matches'
        + (conditionalOn.length ? ' (depends on: ' + conditionalOn.join(', ') + ')' : '')
        + (isForm
            ? '. Editor only — in the form itself the field is simply shown or hidden.'
            : '. The Designer always renders it so it stays editable — in the record it appears only while the rule matches.'),
      icon: <EyeDashed size={14} className="shrink-0" />,
    });
  }

  if (ownerHidden) {
    badges.push({
      key: 'ownerHidden',
      className: 'flex items-center justify-center w-5 h-5 text-fg-muted cursor-help pointer-events-auto',
      title: OWNER_HIDDEN_TITLE,
      icon: <EyeOff size={14} className="shrink-0" />,
    });
  }

  return badges.map((b, i) => (
    <div key={b.key}
      className={'absolute top-1 z-30 ' + badgeRightClass(i) + ' ' + b.className}
      title={b.title}>
      {b.icon}
    </div>
  ));
}
