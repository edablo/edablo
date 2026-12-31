// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/registry.sections.js
// T1747: the section / badge / counter-tile half of the help registry, moved out
// of registry.js CHARACTER FOR CHARACTER -- no wording changed, no entry added or
// dropped in the move (stat.type was added in registry.js first, then travelled
// here with the rest of its block).
//
// Why it moved: registry.js crossed its 900-line cap again, and check_file_size
// says "split it". This is the second split, taken the way T1376 took the first
// -- at a seam the file already had. These three blocks are ONE concern wearing
// three names: a section header, the badges on it, and the counter-tile engine
// that computes both (BadgesTab renders StatTileConfig itself). They point at the
// same two KB articles, which is what makes them a block rather than a slice.
//
// Spread back into HELP, so nothing about the lookup changes for callers.
// check_help_registry reads all three registry files -- a gate that stopped
// seeing these entries would report OK on a set it no longer checks.

export const SECTION_HELP = {
  // ---------------------------------------------------------------- stat tile
  'stat.type': {
    kb: 'docs/manual/en/widgets/stat.md',
    tone: 'info',
    short: 'Count rows, summarise one field, or show several numbers.',
    long:
      'Count needs no field — it counts the rows that pass the filters. Summary aggregates ONE field ' +
      '(sum, average, median, min, max, unique). Multi puts several of those in one tile. The Goal, ' +
      'Comparison and Sparkline chapters below all read the date field, so set that before expecting ' +
      'a bar, a delta or a line.',
  },

  // ---------------------------------------------------------------- badges
  'badges.header': {
    kb: 'docs/manual/en/designer/badges.md',
    tone: 'info',
    short: 'Badges stay on the header while the section is collapsed.',
    long:
      'A badge renders on the section header and stays there while the section is collapsed, so a ' +
      'reader can tell which section needs attention before opening it. That is the point of a ' +
      'badge rather than a widget: it has to be readable when everything below it is hidden.',
  },
  'badges.hideWhenMatched': {
    kb: 'docs/manual/en/designer/badges.md',
    tone: 'info',
    short: 'Make a badge disappear instead of changing colour.',
    long:
      'A colour rule normally recolours the badge when it matches. "Hide when matched" removes the ' +
      'badge entirely instead — use it for counters whose interesting state is a non-zero value, ' +
      'so a badge with nothing to report shows nothing at all rather than a quiet zero the eye ' +
      'still has to check.',
  },

  // ---------------------------------------------------------------- sections
  'section.visibleWhen': {
    tone: 'info',
    short: 'The Designer always renders the section so it stays editable.',
    long: ({ isStat } = {}) =>
      (isStat
        ? 'The rule is evaluated against the statistic, and View-As and Live apply it. '
        : 'Conditions read this record\'s own fields — including fields the layout does not show, ' +
          'so a rule can depend on something the reader never sees. View-As applies the rule. ') +
      'The Designer always renders the section regardless: a section that hid itself while you ' +
      'were configuring it could not be edited back into view.',
  },
  // T2001: the same record condition, one level down -- on a BUTTON of a record
  // section header (or a Text / Buttons block). Lives here rather than next to
  // buttons.deleteRecord because registry.js sits on its 900-line cap, and the
  // rule is the section rule above applied to a button.
  'buttons.visibleWhen': {
    tone: 'info',
    kb: 'docs/manual/en/designer/buttons.md',
    short: 'Show this button only for records that match a rule.',
    long:
      'The rule reads the fields of the record the button sits in — including fields the layout ' +
      'does not show — so one layout can offer different buttons for different records. It works ' +
      'together with Roles: Roles decide who may see the button, this decides whether this record ' +
      'calls for it. For Set field values, Create record (form) and Delete record on a record card ' +
      'the server checks the condition again when the button is pressed, and the condition of the ' +
      'section the button stands in. Three things only tidy the screen: a condition based on a ' +
      'number of records, the condition of a section on a page, and any condition of an Open URL ' +
      'or webhook button. The Designer always shows every button so it stays editable; View-As ' +
      'and Live apply the rule.',
  },
  'section.statScope': {
    kb: 'docs/manual/en/designer/badges.md',
    tone: 'info',
    short: 'What the badge counts.',
    long: ({ link } = {}) =>
      link
        ? 'Counts only rows linked to the record on screen. The source table follows the link, so ' +
          'there is nothing to pick below — and the badge changes as the reader moves between ' +
          'records rather than staying fixed.'
        : 'Counts any table, with whatever filters you set — the usual case, and the same number ' +
          'for every reader of the page. Switch to linked when the count should cover just the ' +
          'record on screen.',
  },
  'section.statWhenNotSecurity': {
    tone: 'warn',
    short: 'This hides clutter, it does not keep secrets.',
    long:
      'While the answer is still on its way the section stays VISIBLE, and a lost connection keeps ' +
      'the last answer rather than reverting to hidden. Both are deliberate — a section flickering ' +
      'in and out on every reload is worse than one that lingers. The consequence is that a reader ' +
      'can see a section the rule would have hidden, so never use this to keep data away from ' +
      'someone: that is what role gates on the field and filters on the widget are for.',
  },
};
