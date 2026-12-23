// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/registry.options.js
// T2151 (audit S-29): help for OPTIONS of a widget, not for the widget. check_help_registry
// requires an entry per TYPE, so these chapters shipped with no "?" and stayed green. The gate
// now names each of them (OPTION_ANCHORS there): add a row there when you add one here.
//
// Spread back into HELP, so nothing about the lookup changes for callers.
// check_help_registry reads every registry file -- add a new one to its list,
// or the gate reports OK on a set it no longer checks.

export const OPTION_HELP = {
  'field.rollupJoin': {
    kb: 'docs/manual/en/database/field-types.md',
    tone: 'info',
    short: 'One text out of all linked values, in the order you choose.',
    long:
      'All linked values as one text, with the separator between them. The order follows the sort ' +
      'fields of the linked table: the first one decides, the next ones settle ties. Records with ' +
      'an empty sort field come last. The order is kept up to date when a sort field changes. ' +
      'Somebody who may not see a sort field does not see this field either, unless you give it ' +
      'its own list of roles.',
  },
  'table.hierarchy': {
    kb: 'docs/manual/en/views/table.md',
    tone: 'info',
    short: 'Nests each row under the row its self-link points at, in the table itself.',
    long:
      'Pick a link field that points back at this same table, such as Parent. Every row stays a full ' +
      'row, with its columns, editing and colours; children open under their parent with the chevron in ' +
      'the lead column. A row whose parent is filtered out shows as a top row, and a search opens every ' +
      'branch. Lead column chooses what that column says: level number, level letter, outline number or ' +
      'nothing. Grouping wins while it is on. The PDF prints what is open on screen, indented; CSV and ' +
      'Excel add a Level column.',
  },
  'table.freeze': {
    kb: 'docs/manual/en/designer/columns.md',
    tone: 'info',
    short: 'Keeps the columns up to this one in place while the rest scroll sideways.',
    long:
      'In a view this is saved with the view, so every reader gets the same frozen columns. In Raw Data ' +
      'it is your own setting in this browser and the primary column always stays frozen. Paper has no ' +
      'sideways scroll, so it does not change a PDF.',
  },
  'table.roleAccess': {
    kb: 'docs/manual/en/administration/permissions.md',
    tone: 'info',
    short: 'Which roles may see this table at all.',
    long:
      'A new table, and a copy of a table, starts with "Only the owner". ' +
      'A table limited to selected roles is out of reach for everyone else (the owner always sees it): ' +
      'pages, record windows, search, charts, exports and the assistant all refuse it, and fields added ' +
      'to it later inherit the limit. A link field pointing at it stays as a column in other tables, ' +
      'and its value reads "No access". It takes effect when saved and is not part of Publish.',
  },
  'table.sightNote': {
    kb: 'docs/manual/en/designer.md',
    tone: 'info',
    short: 'Some roles can open this page but cannot see this table.',
    long:
      'As a designer you see every table, so nothing looks wrong on your screen. For the roles named here ' +
      'the widget is replaced by "You have no access to this table". The owner opens the table under ' +
      '"Who can see this table". If the table is closed on purpose, limit the widget or the page to the ' +
      'same roles and the note goes away.',
  },
  'publish.closedTables': {
    kb: 'docs/manual/en/designer/publishing.md',
    tone: 'info',
    short: 'Tables on the pages of this publish that some roles of those pages cannot see.',
    long:
      'It is a warning: you can publish anyway, and a table may be closed on purpose. The owner can open ' +
      'the table for the roles named here with one click, or choose roles. Table access works at once, ' +
      'it does not wait for Publish.',
  },
  'buttons.barLayout': {
    kb: 'docs/manual/en/designer/buttons.md',
    tone: 'info',
    short: 'Lays out the buttons: on the bar, in a dropdown, under a heading inside a dropdown.',
    long:
      'Drag to set the order left to right. A dropdown is one button on the bar that opens a menu, and ' +
      'a group is a heading inside it. Removing a group keeps its buttons in the dropdown. Each button ' +
      'keeps its own roles and its own Show when.',
  },
  'print.labelPreset': {
    kb: 'docs/manual/en/designer/print-export.md',
    tone: 'info',
    short: 'What the PDF button does: open the preview at once, or offer the table or a sheet of labels.',
    long:
      'With PDF or labels, set up the column to encode, the symbology and the label size here. A click ' +
      'on the button then opens a panel with those values already filled in. The reader may change them ' +
      'for one print; your setup stays.',
  },
  'routeMap.mapShows': {
    kb: 'docs/manual/en/views/route-map.md',
    tone: 'info',
    short: 'Pins and a driving route, or just the pins.',
    long:
      'Pins and a driving route orders the stops and joins them with a line from a start. Pins only ' +
      'shows the pins fitted into view, with no start, no order and no route lookup: use it for where ' +
      'our machines are, not for how to drive them. The PDF follows the same choice.',
  },
  'routeMap.run': {
    kb: 'docs/manual/en/views/route-map.md',
    tone: 'info',
    short: 'Where the run starts and ends, the mode it opens in, and where a manual order is saved.',
    long:
      'Start is usually the depot or the office. End can be the same place, another place, or open. ' +
      'Opens in chooses Fast (driving time) or Short (distance) when there is no manual order field. A ' +
      'Manual order field is a Number column that holds the order, so it shows in the table and an ' +
      'automation can read it; dragging or Optimize list writes it back.',
  },
};
