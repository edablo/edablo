// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/registry.js
// T1112: ONE place where a user-facing explanation is written.
//
// The key names a FUNCTION, not a component, so the same fact rendered in the
// field editor and in a widget config panel is the same string by construction.
// That is the whole point: before this file the tree already carried ~25 strings
// that were copies of ~6 facts, drifting -- the AI search fallback existed in
// three wordings, one of which claimed a latency the other two did not (see
// help/INVENTORY.md).
//
// EN by design -- do NOT wrap these strings in i18n. The registry renders in the
// field editor and in widget config panels, which mount only for designers
// (editMode = canDesign(user) && !previewMode, T63). The maintainer's T34 correction of
// 2026-07-02 keeps designer/owner/operator tooling English forever; the surface
// list and the reasoning are in docs/archive/PROMPT_T34_i18n.md, S2 line. T1122 re-derived
// that decision from scratch before finding it -- hence this note. New decision
// from the maintainer required before revisiting.
//
// Shape:
//   short  one line. For tone 'warn' this is what stays VISIBLE, so it must
//          carry the load-bearing fact on its own -- not a teaser for the
//          tooltip. "Rows created outside the panel don't get it" is a bad
//          short: the part that costs money is WHICH rows (n8n, the API).
//   long   the full explanation shown in the tooltip. Detailed on purpose --
//          a tooltip does not compete for vertical space, so this is where the
//          edge cases, the interaction with other settings and the "what
//          happens if you get it wrong" belong.
//   tone   'warn' = a wrong choice costs silently (data leaks, a column
//          silently empty, a relation destroyed). Rendered with `short` inline
//          plus the trigger. 'info' = mechanics; trigger only, nothing inline.
//
// Either field may be a function of params for entries whose text depends on
// state (see filters.rememberSelection).

import { TOOL_WIDGET_HELP } from './registry.toolWidgets';
import { SECTION_HELP } from './registry.sections';   // T1747: sections, badges, stat tile
import { CALENDAR_HELP } from './registry.calendar';   // T2050: calendar entries
import { OPTION_HELP } from './registry.options';   // T2151: options inside a widget's chapters

export const HELP = {
  // ---------------------------------------------------------------- field editor
  'field.defaultValue': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'warn',
    short: 'Only rows created in the panel get it — n8n and the Baserow API do not.',
    long:
      'edablo applies the default when a record is created through the panel: a form, ' +
      'a "+New" button, a new row in a grid. A row inserted by an n8n workflow or straight ' +
      'through the Baserow REST API bypasses the panel entirely and leaves this field empty. ' +
      'Sending the field as empty text counts as filling it in, so no default is applied then ' +
      'either. If every row must have a value regardless of where it came from, set the default ' +
      'in Baserow instead — that one applies on every path.',
  },
  'field.defaultValueAllSources': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'info',
    short: 'Applied by Baserow on every path.',
    long:
      'Baserow applies this default wherever the row is created — the panel, the REST API, an n8n ' +
      'workflow or the Baserow UI. Unlike a panel-side default there is no path that bypasses it, ' +
      'which is why field types that support a native default are the safer place to put a value ' +
      'every row must have.',
  },
  'field.required': {
    tone: 'info',
    short: 'An empty value is rejected everywhere.',
    long:
      'Saving an empty value is rejected in any widget, record detail or form. This is a panel-side ' +
      'constraint, so it holds wherever the panel writes the row, but it does not stop an n8n ' +
      'workflow or a direct API call from writing an empty value. Existing rows that are already ' +
      'empty are not touched — the rule applies from the next save onwards.',
  },
  'field.unique': {
    tone: 'info',
    short: 'A value already used by another record is rejected.',
    long:
      'A value already used by another record is rejected. Empty values may repeat, so this is not ' +
      'a substitute for Required — a field can be unique and still be blank on many rows. Existing ' +
      'duplicates are not detected retroactively; the check runs when a row is saved.',
  },
  'field.displayLabel': {
    kb: 'docs/manual/en/database/field-display.md',
    tone: 'info',
    short: 'The label the panel shows instead of the field name.',
    long:
      'Shown instead of the field name in widgets and record details. This only changes the label ' +
      'in the panel — the field keeps its name in Baserow, so formulas, filters, the API and n8n ' +
      'all keep referring to the original name. Use "Rename field" if you want the name itself to ' +
      'change everywhere. Leave empty to fall back to the field name.',
  },
  'field.visibleToRoles': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'warn',
    short: 'Security gate — unchecked roles never see this field anywhere.',
    long:
      'Unchecked roles never see this field\'s data or its name: not in a widget, not in a record ' +
      'detail, not in search results, not in an aggregation. The field is removed from the payload ' +
      'on the server, so it cannot be recovered by inspecting the page. All roles checked = no ' +
      'restriction. This gate is global — a widget can hide the field further, but no widget setting ' +
      'can show it to a role you uncheck here.',
  },
  'field.editableByRoles': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'warn',
    short: 'Write gate — unchecked roles see this field but cannot edit it.',
    long:
      'Unchecked roles keep seeing the field but cannot edit it anywhere: table cells, record ' +
      'details and forms all become read-only for them. Visibility is governed separately by ' +
      '"Visible to roles" above, so a role you remove here still reads the value. A per-widget ' +
      'Editable toggle can only narrow this further, never widen it. All roles checked = no ' +
      'restriction.',
  },
  'field.transitions': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'warn',
    short: 'Listing any move turns this field into a workflow -- everywhere, not just in the Stages widget.',
    long:
      'Each rule says: this role, from this stage, may go to that stage. Leave the list EMPTY and the ' +
      'field has no workflow at all -- any role may set any stage, which is how every field behaves ' +
      'until you add the first rule. Add one and only the listed moves are accepted: a table cell, a ' +
      'record form, a bulk edit, an import and the API all refuse anything else with an explanation, ' +
      'and the Stages widget offers buttons for exactly the same set. ' +
      '"any role" and "any stage" are wildcards, so one line can say "anyone may go to Cancelled". ' +
      'This is narrower than "Editable by roles" above, and they stack: that one decides whether the ' +
      'role may write the field at all, this one which move it may make. A role blocked there cannot ' +
      'be let through here.',
  },
  'field.newOptionRoles': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'warn',
    short: 'Only the checked roles can add new options — and new options are added for everyone.',
    long:
      'Only the checked roles see the "+New" button on this field\'s picker. An option added this ' +
      'way is added to the FIELD, so it appears for every user and every widget, not just for the ' +
      'record it was created from. All roles checked = anyone can add.',
  },
  'field.linkPickerFilter': {
    kb: 'docs/manual/en/database/field-rules.md',
    tone: 'info',
    short: 'Limits which records can be linked, everywhere this field appears.',
    long:
      'Only target records that match can be linked, everywhere this field appears. A widget can ' +
      'add its own filter on top through column settings; the two combine with AND, so the widget ' +
      'can only narrow the list further. Records that are already linked stay visible even if they ' +
      'no longer match — the filter governs what can be picked, not what is kept.',
  },
  'field.typeChange': {
    kb: 'docs/manual/en/database/fields.md',
    tone: 'warn',
    short: 'Changing the type converts the data and can permanently drop values that do not fit.',
    long:
      'Existing data is converted to the new type. Values that cannot be represented are removed ' +
      'and are not recoverable from the panel. Undo (Ctrl+Z) immediately after saving restores the ' +
      'field with its data; once you navigate away, the only route back is Recovery. Converting a ' +
      'link field is the sharpest case: the names survive as text or select options, but the ' +
      'relation itself cannot be rebuilt from them.',
  },
  'field.optionRemoval': {
    kb: 'docs/manual/en/database/field-types.md',
    tone: 'warn',
    short: 'Removing an option clears it from every record that uses it.',
    long:
      'Removing an option permanently clears it from records that use it — those cells become ' +
      'empty, they do not keep the text. Rename the option instead if you only want the label to ' +
      'change; a rename keeps every record pointing at it.',
  },

  // ---------------------------------------------------------------- link pickers
  // Shared by the field editor, the record-form field config, the linked-widget
  // config and the column settings popover. Three of those four wrote their own
  // version of this before T1112.
  'link.pickerSearchAi': {
    kb: 'docs/manual/en/designer/columns.md',
    tone: 'info',
    short: 'What happens when the picker search finds nothing.',
    long:
      'Runs only when a search returns no rows. Parametric matches — prefix, fuzzy, word order — ' +
      'are computed locally and cost nothing. If those also miss, the query goes to the AI model, ' +
      'which carries a small per-query cost and takes roughly a second. Turn it off to keep the ' +
      'picker strictly local.',
  },
  // T2332: the per-placement override of the field's "+ New record from picker".
  'link.addNewOverride': {
    kb: 'docs/manual/en/designer/columns.md',
    tone: 'info',
    short: 'Who can create a new record from this picker, in this place only.',
    long:
      'The field decides the default (Edit field: "Allow +New record from picker" and its roles). ' +
      'Here you can only narrow it: Inherit keeps the field setting, Off hides +New in this place ' +
      'for everyone, Only roles uses the usual role picker (All roles / chosen roles / owner only) on top of the field roles. A place can ' +
      'never give +New to a role the field does not allow, and it cannot switch +New on when the ' +
      'field has it off.',
  },
  'link.pickerRowShape': {
    kb: 'docs/manual/en/record-card/field.md',
    tone: 'info',
    short: 'How rows look in the dialog you pick them from.',
    long:
      'Controls the shape of a row inside the picker dialog only — which fields it shows and how ' +
      'dense it is. How the LINKED rows look once picked is configured separately, on the field ' +
      'itself, so the two can differ: a wide informative picker with compact chips in the record ' +
      'is a normal combination.',
  },

  // ---------------------------------------------------------------- codes & labels
  // T1530. Both entries explain the same fact from two ends: a code is a
  // PRESENTATION of an ordinary value, not a field type -- which is why one lives
  // on a column and the other is a choice made at print time.
  'columns.codeAs': {
    kb: 'docs/manual/en/designer/columns.md',
    tone: 'info',
    short: 'Show this column as a QR code instead of text.',
    long:
      'A display choice on this column in this view, not a new field type -- the value underneath is ' +
      'unchanged and other views still show it as text. Scanning gives back exactly what the cell says, ' +
      'which is what closes the loop with the Scanner widget. Rows sharing a value share one drawing. ' +
      'Greyed out on checkbox, rating, linked-record and Location columns: those draw their own kind of ' +
      'cell and a code cannot take its place.',
  },
  'print.labelSheet': {
    kb: 'docs/manual/en/designer/print-export.md',
    tone: 'info',
    short: 'Print this view as a sheet of QR labels.',
    long:
      'A mode of the PDF button, not a separate instrument: it takes the rows of the view you are ' +
      'looking at, with the same filters, sort and search. Choose the column to encode, then the grid ' +
      'across and the label size; the server clamps any size the paper cannot hold rather than cropping ' +
      'it. This menu appears only where the designer set the print button to "PDF or labels"; the ' +
      'column, symbology and size come prefilled from that setup and can be changed for one print ' +
      'without changing the setup.',
  },

  // ---------------------------------------------------------------- user filters
  'filters.hiddenDropdown': {
    kb: 'docs/manual/en/designer/user-filters.md',
    tone: 'warn',
    short: 'A dropdown a user cannot see does not filter for them at all — they see MORE rows, not fewer.',
    long:
      'Hiding a dropdown, or restricting it to roles, removes the whole control for everyone else ' +
      '— including its default value, which is never applied for them. The result is the opposite ' +
      'of the intuitive one: those users get the UNFILTERED list. If the intent is to keep rows ' +
      'away from a role, use a shared filter on the widget or a role gate on the field; user ' +
      'filters are a convenience, never a boundary.',
  },
  'filters.hiddenTab': {
    kb: 'docs/manual/en/designer/user-filters.md',
    tone: 'warn',
    short: 'Hiding a tab hides the tab, not the rows — those users still reach the records through "All".',
    long:
      'A hidden or role-restricted tab disappears from the bar, but every record it pointed at is ' +
      'still reachable through the "All" tab. Tabs are a shortcut, not an access rule. To keep rows ' +
      'away from a role, filter the widget itself or gate the field.',
  },
  'filters.rememberSelection': {
    kb: 'docs/manual/en/designer/user-filters.md',
    tone: 'info',
    short: 'Whether a user\'s tab, dropdown and search choices survive a reload. On by default.',
    long: ({ on } = {}) =>
      on
        ? 'The tab, the dropdown values and the search text a user picks are restored when they come ' +
          'back to this section or reload the page. The defaults set here apply until they choose ' +
          'something else, and again after they press Reset or pick the default tab. The choice is ' +
          'stored per browser, not per account.'
        : 'Leaving this section or reloading the page always returns to the default tab, the ' +
          'dropdown defaults and an empty search. Nothing a user picks is carried over, so every ' +
          'visit starts from the configuration you set here.',
  },

  // ---------------------------------------------------------------- api / tokens
  // Shared by the gallery Display tab (where the lines are authored) and the
  // gallery Interactions tab (where card clicking is configured) -- the same
  // fact, written twice and differently before T1112.
  'cards.hoverLines': {
    kb: 'docs/manual/en/views/gallery.md',
    tone: 'info',
    short: 'What "On hover" does to a card line.',
    long:
      'The photo and the ordinary lines are always visible. A line set to "On hover" is hidden on ' +
      'the resting card and appears in an expanded card when the pointer is over it — so a card ' +
      'can stay compact in the grid and still carry detail. On touch there is no hover, so those ' +
      'lines show only once the record is opened; keep anything essential off the hover tier.',
  },
  // T1836: the Interactions section that configures card swipe / desktop buttons.
  'cards.quickActions': {
    kb: 'docs/manual/en/views/cards.md',
    tone: 'info',
    short: 'Swipe a card (phone) or press its button to change one field.',
    long:
      'Each direction can set a value (a status, a checkbox, a fixed text or number; today\'s date can go into a date field with it) or postpone a ' +
      'date field to tomorrow, in 3 days, in a week or a picked date. Every action shows an Undo ' +
      'for a few seconds and is one step of Ctrl+Z. It can also open a form (linked to this card) or this ' +
      'record in a chosen layout. A viewer only gets an action when they may edit ' +
      'the field it writes. Kanban offers the buttons only, because a finger already drags its cards.',
  },
  'cards.photoSize': {
    kb: 'docs/manual/en/views/gallery.md',
    tone: 'info',
    short: 'Photo box S 64 / M 128 / L 256 px.',
    long:
      'Sets the photo box: S is 64 px, M 128 px, L 256 px. The number of columns follows from it ' +
      'and the width available to the widget, so a larger card means fewer per row rather than a ' +
      'wider grid. Whether the image is shown whole or fills the box is a separate setting, Picture.',
  },
  'cards.photoFit': {
    kb: 'docs/manual/en/views/gallery.md',
    tone: 'info',
    short: 'Show the whole picture, or fill the photo area and crop the edges.',
    long:
      'Whole picture leaves empty strips around a picture of another shape. Fill the area leaves none, but cuts ' +
      'the edges. Choose Whole picture when they matter: documents, tall products, faces. The file never changes.',
  },
  // T1442: the Image widget had no help at all -- the oldest widget in the picker was the
  // last without it. Both entries say the thing the panel cannot: what the setting does to
  // the PICTURE, and where the two settings interact.
  'image.fit': {
    kb: 'docs/manual/en/widgets/image.md',
    tone: 'info',
    short: 'Contain shows all of it; Cover fills the box and crops.',
    long:
      'Contain fits the WHOLE picture inside the widget, so nothing is cut and empty space is ' +
      'left along one pair of edges when the shapes differ. Cover fills the box completely and ' +
      'crops whatever hangs over. Pick by what must survive: Contain when the whole image ' +
      'carries the meaning (a diagram, a plan, a logo with margins), Cover when the box shape ' +
      'matters more than the edges (a banner, a photo strip).',
  },

  'image.align': {
    kb: 'docs/manual/en/widgets/image.md',
    tone: 'info',
    short: 'Where the picture sits in the leftover space.',
    long:
      'Alignment moves the picture inside the widget when Contain has left empty space beside ' +
      'it. Under COVER it changes nothing visible: the picture already fills the box edge to ' +
      'edge, so there is no leftover space to move it in. If alignment seems to do nothing, ' +
      'check Fit first -- that is the usual reason.',
  },

  'pivot.linkDimFilter': {
    kb: 'docs/manual/en/widgets/pivot.md',
    tone: 'info',
    short: 'Conditions on the linked table\'s fields.',
    long: ({ surface = 'aggregation' } = {}) =>
      'Conditions are evaluated on the LINKED table\'s fields, and a source row whose linked ' +
      'record fails them leaves the aggregation entirely — it does not merely disappear from the ' +
      `${surface}. The ${surface}, its subtotals and the grand totals all move together, so a ` +
      'total will not match a version of the same report built without this filter. Read it as ' +
      '"exclude these records", never as "hide these categories": a designer who reads it the ' +
      'second way misreads every total below it.',
  },
  'list.levels': {
    kb: 'docs/manual/en/views/cards.md',
    tone: 'info',
    short: 'Descend through link fields to build an expandable tree.',
    long:
      'Level 0 is this list\'s own records; each level adds one link step, from a parent to the ' +
      'records its link field points at. A card can then be expanded in place instead of opening ' +
      'a second widget. Grouping is switched off while levels are on — the tree already owns the ' +
      'vertical structure, and the two would fight over the same rows. The order of the levels is ' +
      'the chain of links itself, so levels cannot be dragged into a different order: each one ' +
      'descends through a link field of the level above it. Change a level and the ones below it ' +
      'are cleared, because they descended from the table you just replaced.',
  },
  // T1123: the reasons the Levels section can be present but not editable.
  // 'info' -- nothing is at stake, the section simply belongs to a context this
  // one is not. A greyed header with no reason would be a dead control.
  // T1130 retired `list.levelsMasterDetail` with the section it explained. A
  // master-detail left list now greys the LEVELS CHAPTER in the rail instead,
  // and a greyed rail item is silent by design (ConfigNavRail passes `disabled`
  // to HelpAnchor, which mutes the tooltip -- the item explains itself by
  // lighting up elsewhere). Do not re-add it without a surface to show it on.
  'list.levelsNoTable': {
    tone: 'info',
    short: 'Pick a table for this list first.',
    long:
      'Each level descends through a link field of the level above it, and level 0 is the list\'s ' +
      'own table — so there is nothing to descend from until a table is chosen. Choose one in the ' +
      'Data tab and this section becomes editable.',
  },
  // T1130 S2: the sentence the Grouping tab says for itself while a list runs
  // in Levels mode. `warn` on purpose: HelpNote keeps a warn entry's `short`
  // ON SCREEN, and this is exactly the class of text T1112 says must never hide
  // -- it explains why the control under it is doing nothing.
  'grouping.levelsOn': {
    kb: 'docs/manual/en/views/cards.md',
    tone: 'warn',
    short: 'Not in force — Levels owns the vertical structure of this list.',
    long:
      'Grouping and Levels both decide how records are stacked, so only one of them can run: while ' +
      'Levels is on, this list renders as a tree and the grouping below is ignored. It is kept, not ' +
      'cleared — turn Levels off in the Levels tab and these bands come back exactly as they are. ' +
      'The tab is shown rather than hidden so that flipping that switch does not make a chapter of ' +
      'the setup disappear with no explanation of where it went.',
  },
  'list.hideEmptyBranches': {
    kb: 'docs/manual/en/views/cards.md',
    tone: 'info',
    short: 'Hide a card whose link field has no linked records.',
    long:
      'With this on, a card whose link field points at nothing is hidden instead of rendering an ' +
      'empty chevron that expands into nothing. Cards on the deepest configured level are always ' +
      'shown: they have no level below them, so an empty link there is not a dead end but simply ' +
      'the end of the tree.',
  },
  'list.levelFilter': {
    tone: 'info',
    short: 'Narrows which linked records this level lists.',
    long:
      'Conditions are read against the table this level descends INTO, and are applied when a card ' +
      'is expanded, so a parent keeps its chevron and only its children are narrowed. Unlike the ' +
      'same control on a chart or pivot, nothing is being summed here, so a filtered-out record ' +
      'changes no total — it is simply not listed. One consequence is visible: a level with a ' +
      'filter shows no count badge and is never hidden by "Hide empty branches", because the count ' +
      'is read from the parent\'s own link cell, which knows the linked records but not whether ' +
      'they pass these conditions. A number that ignored the filter would be wrong more often than ' +
      'it was useful.',
  },
  'list.levelLayout': {
    tone: 'info',
    short: 'Which record layout opens a card on this level.',
    long:
      'Cards on this level belong to the table the level descends INTO, not to the list\'s own ' +
      'table — so the layout picked in Interactions, which belongs to the root table, cannot open ' +
      'them. That is why the choice is made here, level by level, next to this level\'s card and ' +
      'filter: all three describe the same linked table. ' +
      'Leave it empty and cards on this level simply do not open — deliberately, and not because ' +
      'anything is missing. The alternative would be to guess: a table has no layout it can be ' +
      'said to prefer, and the layout a row opens with elsewhere answers a different question, ' +
      'asked in a place where no widget was involved. A card that opened into a layout built for ' +
      'another table would be worse than one that does not open at all.',
  },
  'chart.categoryOrder': {
    kb: 'docs/manual/en/widgets/chart.md',
    tone: 'info',
    short: 'Orders the chart\'s categories, not the underlying records.',
    long:
      'Sorts the categories along the axis — the bars, slices or points — not the records behind ' +
      'them. A record-level sort on the widget still governs which rows are read and in what order ' +
      'they aggregate; this only decides how the resulting buckets are laid out. Sorting by value ' +
      'therefore reorders the chart on every data change, while sorting by label keeps it stable.',
  },
  'chart.topN': {
    kb: 'docs/manual/en/widgets/chart.md',
    tone: 'info',
    short: 'Keeps the N categories with the largest value — not the first N, and not N records.',
    long:
      'The aggregate is computed over EVERY record first; only then are the N categories with the ' +
      'largest value kept, and the survivors are laid out in whatever order the Sort tab asks for. ' +
      'With an alphabetical axis and a limit of 5 the reader sees the five largest by value, ' +
      'arranged alphabetically — NOT the first five alphabetically. It caps categories, never ' +
      'records: ten bars of hours per employee still aggregate every time entry those ten people ' +
      'have, which may be hundreds. Clicking the chart background drills the records behind the ' +
      'surviving categories only, so the list matches the picture it opened from. Leave it empty ' +
      'for the full axis.',
  },

  // ---------------------------------------------------------------- master/detail
  // Shared by MasterDetailConfig and LinkedWidgetConfig: both are a record list
  // on the left and a record detail on the right. Before T1112 each wrote its
  // own version and each kept a different half of the fact -- one named the
  // empty-pane behaviour, the other named where layouts are managed.
  'masterDetail.recordLayout': {
    kb: 'docs/manual/en/widgets/master-detail.md',
    tone: 'info',
    short: 'Which record-detail layout renders on the right.',
    long:
      'Picks the layout used for the right-hand pane. With nothing picked the pane stays empty — ' +
      'there is no default fallback, so an unset layout looks like a broken widget rather than a ' +
      'plain record view. Layouts are managed from any table view (the layouts and forms manager) ' +
      'and are shared, so editing one changes every widget pointing at it.',
  },
  'masterDetail.listWidth': {
    kb: 'docs/manual/en/widgets/master-detail.md',
    tone: 'info',
    short: ({ dflt = 300 } = {}) => `Width of the left record list (200–800, default ${dflt}).`,
    long: ({ dflt = 300 } = {}) =>
      `Fixes the left list at this width in pixels (200–800, default ${dflt}); the record detail ` +
      'takes whatever is left. The list does not reflow below its width — on a narrow screen the ' +
      'detail pane shrinks first, so a wide list is what makes a master/detail widget unusable on ' +
      'a phone rather than the detail layout itself.',
  },
  'masterDetail.table': {
    kb: 'docs/manual/en/widgets/master-detail.md',
    tone: 'warn',
    short: 'Changing the table resets the list configuration.',
    long:
      'The left list and the right record detail both bind to this table — they cannot point at ' +
      'two different ones. Changing it resets the list configuration: columns, sort, grouping and ' +
      'the picked record layout all refer to fields that will not exist on the new table, so they ' +
      'are cleared rather than left pointing at nothing.',
  },

  // ---------------------------------------------------------------- kanban
  'kanban.autoHeight': {
    kb: 'docs/manual/en/views/kanban.md',
    tone: 'info',
    short: 'How tall the board is allowed to get.',
    long: ({ auto } = {}) =>
      auto
        ? 'The board grows to its tallest column and the whole board scrolls with the page. ' +
          'Nothing is hidden, but one long column decides the height of the widget, so a single ' +
          'busy status can push everything below it far down the page.'
        : 'The widget keeps the height you drag it to and each column scrolls inside it. The page ' +
          'stays predictable regardless of how many cards land in one status, at the cost of ' +
          'scrolling within a column to reach the rest.',
  },
  'kanban.swimlanes': {
    kb: 'docs/manual/en/views/kanban.md',
    tone: 'info',
    short: 'Splits the board into horizontal swimlanes.',
    long:
      'Adds a second axis: the columns stay as they are and the board is cut into horizontal lanes ' +
      'by this field. A single select keeps its option order and colours, so the lanes read the ' +
      'same way as the columns; any other field type makes one lane per distinct value, in data ' +
      'order. Leave it empty for a classic single-axis board.',
  },
  'kanban.columns': {
    kb: 'docs/manual/en/views/kanban.md',
    tone: 'info',
    short: 'Drag to reorder, eye to hide.',
    long:
      'Reorders and hides the board columns without touching the field: the select options and ' +
      'every record keeping them are unchanged, and a hidden column\'s records simply do not ' +
      'appear on this board. The order set here is the order on the board. Reset returns to the ' +
      'field\'s own option order.',
  },

  // ---------------------------------------------------------------- page views
  'view.visibleWhen': {
    tone: 'info',
    short: 'A tab can hide itself when its table has nothing to report.',
    long:
      'The rule asks a TABLE a question -- "how many rows match" -- and hides the tab when the '
      + 'answer fails it. It cannot ask about a record, because nothing is mounted under a tab to '
      + 'ask about; that arm is greyed rather than hidden so the switch does not look like it only '
      + 'ever had one side. Two things the rule deliberately does NOT do: it never grants a tab to '
      + 'a role that cannot see it (the Visibility chapter decides that, and the server enforces '
      + 'it), and it never hides a tab in the Designer, where you would then have no way back to '
      + 'these settings. If every tab\'s rule says no, the first one is shown anyway -- a page with '
      + 'no tabs is a blank screen with no reason given.',
  },

  // ---------------------------------------------------------------- ai extract
  'aiExtract.model': {
    kb: 'docs/manual/en/designer/ai-extract.md',
    tone: 'info',
    short: 'Haiku cheapest, Sonnet balanced, Opus for hard scans.',
    long:
      'Haiku is the cheapest and is fine for clean, well-structured documents; Sonnet is the ' +
      'balanced default; Opus is worth its cost on hard or low-quality scans — faint print, ' +
      'photographed pages, unusual layouts. Cost is per extraction, so the model choice matters ' +
      'most on fields that run on every uploaded document rather than on demand.',
  },

  // ---------------------------------------------------------------- setup rail
  // T1112 S5: the rail is the FIRST surface a designer sees, and until now it
  // said nothing at all -- every tab's explanation lived inside the tab, which
  // only helps someone who already opened it. Keys mirror navConfig ids (they
  // are load-bearing; see the divergence note there: `display` is "Title &
  // frame", `view_display` is plain "Display").
  'nav.views': {
    kb: 'docs/manual/en/designer/views.md',
    tone: 'info', short: 'Views',
    long: 'Several ways of looking at the same records — a table, a calendar, a kanban — switched from the widget toolbar. Every view shares the data source and its filters; what differs is the shape and the per-view Display settings.',
  },
  'nav.data': {
    kb: 'docs/manual/en/designer/widgets.md',
    tone: 'info', short: 'Data Source',
    long: 'Which table (or, on a record widget, which link) this widget reads. Everything else in the setup names fields from here, so changing it clears the configuration that referred to the old fields.',
  },
  'nav.filters': {
    kb: 'docs/manual/en/designer/filters.md',
    tone: 'info', short: 'Filters',
    long: 'Conditions the designer fixes; a reader cannot see or change them. They apply before anything else, so a record excluded here is absent from the widget, its metrics and its export. For choices the reader makes, use User Filters instead.',
  },
  'nav.user_filters': {
    kb: 'docs/manual/en/designer/user-filters.md',
    tone: 'info', short: 'User Filters',
    long: 'Tabs and dropdowns the READER operates. Unlike Filters these are a convenience, never a boundary: a reader can always widen them back, and a dropdown hidden from a role stops filtering for that role entirely rather than locking it down.',
  },
  'nav.buttons': {
    kb: 'docs/manual/en/designer/buttons.md',
    tone: 'info', short: 'Buttons',
    long: 'Actions on the widget toolbar and on each row — open a form, run a webhook, jump to another page. Each button carries its own role gate, so the same widget can offer different actions to different readers.',
  },
  'nav.columns': {
    kb: 'docs/manual/en/designer/columns.md',
    tone: 'info', short: 'Columns',
    long: 'Which fields appear, in what order, how wide, and how each one renders. Hiding a column here is presentation only — the field is still read, still searchable and still exported unless a role gate on the field says otherwise.',
  },
  'nav.metrics': {
    kb: 'docs/manual/en/widgets/chart.md',
    tone: 'info', short: 'Metrics',
    long: 'Aggregates computed over the rows the widget currently shows — count, sum, average — rendered in the footer. They follow the active filters, so a metric and the rows above it never disagree.',
  },
  'nav.grouping': {
    kb: 'docs/manual/en/designer/grouping-sorting.md',
    tone: 'info', short: 'Grouping',
    long: 'Collapsible bands over the rows, with a subtotal per band. Grouping reorders the display only; it does not drop records, and it is switched off automatically where another structure already owns the vertical axis, such as list levels.',
  },
  // T1130: Levels is a chapter of the rail now, so it needs the rail's own
  // one-liner. The section-level entry (`list.levels`) stays where it is -- it
  // sits on the caption INSIDE the tab and answers a different question ("how
  // does a level work"), which is exactly the split every other pair here has.
  'nav.levels': {
    kb: 'docs/manual/en/views/cards.md',
    tone: 'info', short: 'Levels',
    long: 'Turns a list of cards into an expandable tree: each level descends through a link field of the level above it, so a card opens onto the records it points at instead of onto a second widget. Only a list (Cards) view has one. Grouping is switched off while levels are on — the tree already owns the vertical axis.',
  },
  'nav.sort': {
    kb: 'docs/manual/en/designer/grouping-sorting.md',
    tone: 'info', short: 'Sort',
    long: 'The order records are read in. It is applied server-side before paging, so it decides WHICH records land on the first page, not merely how the visible ones are arranged.',
  },
  'nav.colors': {
    kb: 'docs/manual/en/designer/colors.md',
    tone: 'info', short: 'Colours',
    long: 'Conditional colour for rows, cells or chart series. Rules are evaluated in order and the first match wins, so put the most specific condition first — a catch-all at the top hides everything under it.',
  },
  'nav.display': {
    kb: 'docs/manual/en/designer/widgets.md',
    tone: 'info', short: 'Title & frame',
    long: 'The widget\'s outer shell — title, frame, height mode, export — and the same for every widget type. The per-view settings that depend on the shape (chart axes, row height, event size) live on the Display tab instead.',
  },
  'nav.view_display': {
    kb: 'docs/manual/en/designer/widgets.md',
    tone: 'info', short: 'Display',
    long: 'Settings that only make sense for this view\'s shape: chart axes and stacking, calendar row height and event size, kanban columns and swimlanes, gallery photo size. Each view type keeps its own, so switching views does not overwrite them.',
  },
  'nav.visibility': {
    kb: 'docs/manual/en/designer/visibility.md',
    tone: 'warn', short: 'Access — the role gate, enforced server-side.',
    long: 'Who may see this thing. Unlike hiding a column or a tab, this gate is enforced on the server: an excluded role never receives the data, so it cannot be recovered by inspecting the page. This is the tab to use when the answer must be "no", rather than "not shown". Gates on the page, the section and the widget MULTIPLY, and only ever narrow: a role the section shuts out does not see the widget even when the widget itself lists that role, and ticking a role here never grants it anything its parents withheld. On a widget showing a field, the field\'s own role access sits under all of it — a role excluded there gets an empty slot whatever is ticked here.',
  },
  'nav.visible_when': {
    kb: 'docs/manual/en/designer/visibility.md',
    tone: 'info', short: 'Visible',
    long: 'A condition that decides whether this renders for the record in front of the reader. It is presentation logic, not security — a pending or failed evaluation leaves the thing VISIBLE — so use Access for anything that must be kept from a reader. It multiplies with Access and with the parents the same way: a section whose condition hides it takes its widgets with it, whatever their own conditions answer. The Designer always renders regardless, or a rule that came out false would make its own widget unreachable to edit.',
  },
  'nav.interactions': {
    kb: 'docs/manual/en/designer/interactions.md',
    tone: 'info', short: 'Interactions',
    long: 'What happens when a reader clicks, drags or expands: opening a record, adding a row, drilling into another page. This is also where adding records is configured, rather than on the tab that shows them.',
  },
  'nav.ai_extract': {
    kb: 'docs/manual/en/designer/ai-extract.md',
    tone: 'info', short: 'AI Extract',
    long: 'Reads uploaded documents and fills fields from what it finds. Extraction costs per run and per model, so it is worth deciding whether a field should extract on every upload or only on demand.',
  },
  'nav.badges': {
    tone: 'info', short: 'Badges',
    kb: 'docs/manual/en/designer/badges.md',
    long: 'Small counters and labels on the section header. They stay readable while the section is collapsed, which is the whole reason to use one instead of a widget — a reader can tell which section needs attention before opening it.',
  },
  // ------------------------------------------------------------------ drill list
  // T1128: the config panel a drill list opens through its own gear. The
  // `nav.list_table` entry that used to sit here went with the tab it described
  // -- the drill is configured from inside the drill now, so the two sentences
  // people actually need are about what they CANNOT change there, and why.
  'drill.dataSource': {
    tone: 'info',
    short: 'Fixed to the table behind the number you clicked.',
    long:
      'This list exists to answer "which records made that total", so it reads the same table as ' +
      'the tile or chart segment it opened from. Pointing it somewhere else would leave the list ' +
      'looking perfectly healthy while it quietly stopped explaining the number above it, with no ' +
      'error to show for it. Change the source on the widget itself and the drill follows.',
  },
  'drill.filters': {
    tone: 'info',
    short: 'Conditions added here narrow the inherited set — they never widen it.',
    long:
      'The filters above come from the widget this list opened from and are read-only here. ' +
      'Anything you add below is combined with them using AND, so the list can only get smaller: ' +
      '"which records made this total, but only the overdue ones". There is deliberately no way ' +
      'to bring back rows the tile was not counting, because that is what keeps the list honest ' +
      'about the number it sits under.',
  },

  'field.defaultValueWhatItIs': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-rules.md',
    short: 'Fills a field when a new record is created without one.',
    long:
      'Fills a field when a new record is created and that field was left out. It applies to the ' +
      'WHOLE TABLE, not to the view you set it from, and it never touches records that already ' +
      'exist — setting a default is not a way to backfill. Each field also has a scope, which ' +
      'decides whether inserts from outside the panel get it.',
  },
  'buttons.deleteRecord': {
    tone: 'warn',
    kb: 'docs/manual/en/designer/buttons.md',
    short: 'Deletes the record this button sits in — no confirmation of its own.',
    long:
      'The target is fixed: the record the button renders in, so there is nothing to configure. ' +
      'The row goes to the Baserow trash rather than vanishing, so Ctrl+Z in the same session ' +
      'brings it back and Recovery can reach it later. Give this button a role gate unless every ' +
      'reader of the widget should be able to delete.',
  },
  'sort.defaultOnLoad': {
    tone: 'info',
    kb: 'docs/manual/en/designer/grouping-sorting.md',
    short: 'Default sort applied on load; readers can override it.',
    long:
      'The order the widget opens in. A reader can sort differently and reset back to this, so it ' +
      'is a starting point rather than a constraint. It is applied server-side before paging, ' +
      'which means it decides WHICH records land on the first page — on a large table that makes ' +
      'the default sort a data decision, not a cosmetic one.',
  },
  // T2169: the Progress bar's status field and its roles.
  'chart.progressStatus': {
    kb: 'docs/manual/en/charts/progress.md',
    tone: 'info',
    short: 'The field whose values are the segments, e.g. the order status. Each status counts as Done, In total or Skip.',
    long:
      'A of B: A adds up the statuses marked Done, B adds up Done and In total. A status marked Skip ' +
      '(for example Cancelled) is not drawn, not in the legend and not in B. With "One bar per" empty ' +
      'the widget is ONE bar; with a field there (a project, an operation type) it is one bar per value ' +
      'of that field, each with its own A of B. The bar takes the height of the widget -- make the ' +
      'widget taller on the grid for a thicker bar.',
  },
  'chart.paletteSegments': {
    tone: 'info',
    kb: 'docs/manual/en/widgets/chart.md',
    short: 'Segments follow the categorical palette, one colour per category.',
    long:
      'Pie and donut segments take colours from the categorical palette in order, one per ' +
      'category. Because the assignment follows position rather than value, a category appearing ' +
      'or disappearing shifts the colours of the ones after it — do not rely on "the blue slice" ' +
      'meaning the same thing across two periods.',
  },
  'chart.seriesColors': {
    tone: 'info',
    kb: 'docs/manual/en/widgets/chart.md',
    short: 'Series follow the palette; group by a single select to colour by option.',
    long:
      'Series take palette colours in order. Grouping by a SINGLE SELECT instead makes each ' +
      'segment use that option\'s own colour, so the chart matches the chips readers already know ' +
      'from the table — the usual reason a chart and a grid seem to disagree about what green ' +
      'means.',
  },
  'aiFill.enable': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-rules.md',
    short: 'A Sparkles action on the cell computes this field with AI.',
    long:
      'With this on, a Sparkles action appears on the cell and computes the field\'s value from ' +
      'the source below. It never runs by itself — someone has to ask for it — and a value typed ' +
      'by a person always wins and is never overwritten automatically.',
  },
  'aiFill.attachmentSource': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-rules.md',
    short: 'Reads the first file in the chosen attachment field.',
    long:
      'The AI reads the FIRST file (PDF or image) in the chosen attachment field on that row and ' +
      'extracts this field\'s value from it. Later files in the same cell are ignored, so a row ' +
      'holding a scan plus its correspondence should keep the document that matters first.',
  },

  'field.locationField': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-display.md',
    short: 'Address and optional coordinates in one cell.',
    long:
      'Turns a text field into a location: the cell accepts an OpenStreetMap search result, pasted ' +
      'coordinates, or plain text, and renders with a pin wherever the field appears — grid, ' +
      'record detail, cards, forms. A bare address with no coordinates stays a legal value, so ' +
      'switching an existing address column on needs no data migration and nothing is lost if you ' +
      'switch it back. Raw Data always shows the stored value rather than the pin.',
  },
  'field.checklistField': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-display.md',
    short: 'A list of items to tick off in one cell.',
    long:
      'Turns a long text field into a checklist: people tick, add, rename, delete and reorder items, ' +
      'and the table shows how many are done, for example 3/5. A text that is already in the field ' +
      'stays as it is, and a button in the record turns its lines into items. The items are not ' +
      'records, so filters, sorting and formulas see only the stored text. For tasks with a person ' +
      'or a date, use a linked table.',
  },
  'field.richText': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-display.md',
    short: 'Store formatting (bold, lists, links) alongside the text.',
    long:
      'The cell gains a small editor and keeps its formatting. The value stays TEXT underneath, so ' +
      'filters, sorting and grouping still work on it — but they see the markup as well as the ' +
      'words, which is why an exact-match filter on a formatted cell can miss what looks like a ' +
      'match on screen.',
  },
  'field.renderMode': {
    tone: 'info',
    kb: 'docs/manual/en/database/field-display.md',
    short: 'How stored formatting is interpreted when displayed.',
    long:
      'Decides how the stored text is interpreted when shown. Auto-detect covers the normal case ' +
      'and is the right default; pin it to Markdown or HTML when a field is filled by n8n or an ' +
      'import that always writes one of them, since a fixed choice cannot guess wrong on a value ' +
      'that happens to look like the other.',
  },

  // T1142: renamed from 'filters.sectionFilters' when the section stopped having
  // its own filter kind and started mounting the shared curated layer. The text
  // follows D1: ONE source table per section, not one per dropdown.
  'filters.sectionSource': {
    kb: 'docs/manual/en/designer/sections.md',
    tone: 'info',
    short: 'One table for every filter in this section.',
    long:
      'The tabs and dropdowns configured here are pinned to this one table, and they filter every ' +
      'widget in the section that reads it — widgets on another table are untouched. They combine ' +
      'with a widget\'s own filters rather than replacing them, so a widget already narrowed to one ' +
      'status stays narrowed. Use a section filter when several widgets should follow one choice, ' +
      'and a per-widget user filter when only one should. Changing the table clears what is ' +
      'configured here, because the fields belong to the table you are leaving.',
  },
  // T2168: the one exception to D1 -- a LINK dropdown reaches other tables too.
  'filters.sectionAlsoTables': {
    kb: 'docs/manual/en/designer/sections.md',
    tone: 'info',
    short: 'A link dropdown can filter other tables too.',
    long:
      'A dropdown on a link field also filters widgets of this section that read another table, ' +
      'through that table\'s own link to the same table. One such link is picked for you; with ' +
      'several you choose, and until then that table is not filtered. A table with no link stays ' +
      'unfiltered, and in Live its widgets show a small crossed-filter mark while a value is ' +
      'picked. Tabs and dropdowns on other field types filter the source table only.',
  },
  'filters.linkPickerWidget': {
    kb: 'docs/manual/en/designer/columns.md',
    tone: 'info',
    short: 'Narrows this picker for this widget only.',
    long:
      'Applies to the picker in this widget and nowhere else. It combines with the field\'s global ' +
      'picker filter (set in Edit field) with AND, so it can only narrow the list further, never ' +
      'widen it — if the global filter already excludes a record, nothing here brings it back. ' +
      'Records already linked stay visible even when they no longer match.',
  },
  'api.tokenRotation': {
    kb: 'docs/manual/en/administration/api-access.md',
    tone: 'warn',
    short: 'Rotating breaks every n8n workflow using this token, immediately and irreversibly.',
    long:
      'The current token stops working the moment it is rotated: anything still presenting it — ' +
      'an n8n workflow, a script, another panel — starts getting 401 and stays broken until the new ' +
      'token is pasted in. The old value is not recoverable. Rotate when you believe the token ' +
      'leaked, and have the list of places to update ready first.',
  },
  'timeline.dependsField': {
    kb: 'docs/manual/en/views/timeline.md',
    tone: 'info',
    short: 'A link field on this table that points back at this table: each record lists what it waits on.',
    long:
      'Pick a link field whose target is this same table (for example "Depends on"). Each record ' +
      'then lists its predecessors, and the timeline draws an arrow from the end of each predecessor ' +
      'to the start of the record. The dependency is ordinary data: it shows and edits in the record ' +
      'and in Raw Data like any other link. Only self-links are offered -- a link to another table ' +
      'cannot be a schedule dependency.',
  },
  'timeline.progressField': {
    kb: 'docs/manual/en/views/timeline.md',
    tone: 'info',
    short: 'A 0–100 number that fills the bar from the left.',
    long:
      'Pick a numeric field holding a percentage of completion (0–100). Each bar is shaded from its ' +
      'left edge by that share, on screen and on paper. Values outside 0–100 are clamped; milestones ' +
      'have no fill. The field is not edited from the timeline.',
  },
  'timeline.cascade': {
    kb: 'docs/manual/en/views/timeline.md',
    tone: 'info',
    short: 'Whether dragging a bar also moves every record that depends on it.',
    long:
      'Off: a drag moves one record. "When pushed later": moving a record later carries its whole ' +
      'chain of dependents with it, each by the same number of days, so the gaps between them are ' +
      'kept; moving it earlier leaves them in place. "Always": the chain follows in both directions. ' +
      'The move is one operation and one Undo step; records the role may not edit block it as a whole.',
  },
  // T1859: deleting a nav section/subsection that still has pages.
  'sidebar.deletePagesOnPublish': {
    kb: 'docs/manual/en/designer/pages-and-menu.md',
    tone: 'warn',
    short: 'The pages are deleted when you publish — a backup is kept in history.',
    long:
      'Until you publish, users still see the old menu and its pages, so nothing is removed yet. ' +
      'On Publish the pages are deleted from draft and live, and each file is copied into page ' +
      'history first. Put a page back in the menu before publishing and it is kept. Choose Keep ' +
      'pages to leave them as unlinked pages, which you can delete later from the unlinked pages list.',
  },
  // T1376: the tool-widget entries live in registry.toolWidgets.js (registry.js
  // hit its size ratchet). Same keys, same strings, same lookup.
  ...TOOL_WIDGET_HELP,
  // T1747: the section / badge / stat-tile entries live in registry.sections.js
  // (registry.js crossed its size cap again). Same keys, same strings, same lookup.
  ...SECTION_HELP,
  // T2050: the calendar entries live in registry.calendar.js (third split, same cap).
  ...CALENDAR_HELP,
  ...OPTION_HELP,
};
