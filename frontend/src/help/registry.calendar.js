// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/registry.calendar.js
// T2050: the calendar block of the help registry, moved out of registry.js
// CHARACTER FOR CHARACTER -- the third split, taken the way T1376 and T1747 took
// theirs. registry.js crossed its 900-line cap when calendar.specialDays was
// added, and the calendar entries were already one block with one header and one
// KB article (views.md), which is what makes them a seam rather than a slice.
// The only entry that did not exist before the move is calendar.specialDays.
//
// Spread back into HELP, so nothing about the lookup changes for callers.
// check_help_registry reads every registry file -- add a new one to its list,
// or the gate reports OK on a set it no longer checks.

export const CALENDAR_HELP = {
  // ---------------------------------------------------------------- calendar
  'calendar.rowHeight': {
    kb: 'docs/manual/en/views/calendar.md',
    tone: 'info',
    short: 'How many events a day cell budgets before "+N more".',
    long:
      'Sets how many events fit in a day cell before the rest collapse into "+N more". Auto grows ' +
      'every row to fit its busiest day: nothing is hidden, but the widget gets taller over busy ' +
      'periods, which matters when it shares a section with something else. A fixed height keeps ' +
      'the widget stable and pushes the overflow behind "+N more".',
  },
  'calendar.endField': {
    kb: 'docs/manual/en/views/calendar.md',
    tone: 'info',
    short: 'Makes events span days instead of sitting on one.',
    long:
      'Points at a second date field, and an event then runs from its date to that one: it is drawn ' +
      'in every day it covers, moves in one piece when dragged, and can be stretched by either end. ' +
      'Leave it empty and every event stays on a single day, which is how a calendar behaves until ' +
      'you set this. A row whose end is empty is still a one-day event, so the two kinds live on the ' +
      'same calendar — and pulling the right-hand grip of a one-day event is how you turn it into a ' +
      'longer one. An end before the start is treated as a single day rather than hidden, so a typo ' +
      'never makes a record disappear from the grid.',
  },
  'calendar.specialDays': {
    kb: 'docs/manual/en/views/calendar.md',
    tone: 'info',
    short: 'Shades days from another table — holidays, closures — on this calendar.',
    long:
      'Pick a table and its date field, and every row of it marks a day here: the day cell gets a ' +
      'tinted background and the row\'s label, never an event chip. Marked days are edited in their ' +
      'own table only; this calendar cannot move, open or delete them. With an end date a row marks ' +
      'every day from its date to that one. "Block drops" refuses an event dropped (or stretched) onto ' +
      'a marked day and hides the day\'s add buttons; for a multi-day event only its first and last ' +
      'day are checked. The refusal happens in this calendar only: a row written by an automation, an ' +
      'import or the API is not checked, so keep a data rule there if the date must never be used. ' +
      'Who may see the marks follows the access rules of the marked table.',
  },
  'calendar.eventSize': {
    kb: 'docs/manual/en/views/calendar.md',
    tone: 'info',
    short: 'How big one event is drawn — thumbnail and label.',
    long:
      'Controls how large a single event is drawn, thumbnail and label together. It is independent ' +
      'of row height, so a few large entries per day and many small ones are both reachable. Taller ' +
      'events do make the rows taller at the same row height setting, so the two interact even ' +
      'though they are set separately.',
  },
  'calendar.defaultScale': {
    kb: 'docs/manual/en/views/calendar.md',
    tone: 'info',
    short: 'The scale this calendar opens with.',
    long: ({ locked } = {}) =>
      locked
        ? 'Locked: every viewer sees this scale and the toolbar switcher is hidden. Use it when the ' +
          'widget is sized for one scale — a month grid squeezed into a widget built for a day ' +
          'column is the usual reason to lock.'
        : 'The scale this calendar opens with. Viewers can switch scales from the toolbar and their ' +
          'choice is remembered per browser, not per account, so the same person on another device ' +
          'starts from this default again.',
  },
  'calendar.weekends': {
    kb: 'docs/manual/en/views/calendar.md',
    tone: 'info',
    short: 'How Saturday and Sunday render.',
    long: ({ locked } = {}) =>
      (locked
        ? 'Locked: weekends always render this way and the toolbar dropdown is hidden. '
        : 'Sets how Saturday and Sunday render by default; viewers can change it from the toolbar. ') +
      'Applies only to week-aligned scales — Week, 2 week, Month and Custom weeks. A day or list ' +
      'scale ignores it, since there is no week row to compress.',
  },
};
