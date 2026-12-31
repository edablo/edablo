// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/src/help/registry.toolWidgets.js
// T1376: the tool-widget half of the help registry, moved out of registry.js
// CHARACTER FOR CHARACTER -- no wording changed, no entry added or dropped here.
//
// Why it moved: registry.js sat at its size ratchet (932 lines against a cap of
// 934), so the next help entry ANY session wrote was refused by check_file_size,
// whose own message says "split it". This is the split, taken at the seam the
// file already had -- the T1234 series (T1302-T1311) plus the route map and the
// signature widget arrived as one block, and all but one point at the same KB
// article. registry.js keeps the field, table, view and nav entries.
//
// It is spread back into HELP, so nothing about the lookup changes for callers.
// check_help_registry reads BOTH files: a gate that stopped seeing these
// thirteen entries would have reported OK on a set it no longer checks, which
// is worse than the wall it was working around.

export const TOOL_WIDGET_HELP = {
  // ---------------------------------------------------------------- tool widgets (T1349)
  // The T1234 series (T1302-T1311) and the route map shipped with hand-written
  // hint paragraphs in each Config -- the drift T1112 took out of the older
  // panels. The load-bearing fact of each widget lives here now, with the KB
  // article behind "Read more"; the remaining inline hints are one-liners that
  // name a control, not explain a consequence.
  // T1537: the activity stream. Its load-bearing fact is not a control but a
  // boundary -- what the stream will NOT show you -- because that is the part a
  // reader cannot infer from the screen and the part they would otherwise
  // assume was broken.
  'activity.tableIds': {
    kb: 'docs/manual/en/widgets/activity.md',
    tone: 'info',
    short: 'The tables this stream watches — usually the ones on this page, since a project is rarely one table.',
    long:
      'Every row is one event from the panel change journal: who, what they did, which fields, and when. ' +
      'Fields your role may not read appear as "changed" with no value, decided PER TABLE — so a column ' +
      'hidden in one of the watched tables stays hidden even when another table has a similar one that is ' +
      'visible. Administrative events (API tokens, automations, backups and restores) are not record ' +
      'changes and never appear here.',
  },
  'activity.window': {
    kb: 'docs/manual/en/widgets/activity.md',
    tone: 'info',
    short: 'How far back the stream looks: today, the last 7 days, or the last 30.',
    long:
      'Older creations and deletions keep the fact that they happened but not what the record contained — ' +
      'the panel stops storing that after a while. An old event showing no detail is housekeeping, not a fault.',
  },
  'scanner.codeField': {
    kb: 'docs/manual/en/widgets/scanner.md',
    tone: 'info',
    short: 'The column a scanned code is compared with — an exact match, in a text-like or numeric field.',
    long:
      'A hit means the whole cell equals the scanned code; partial matches are not offered. Text, number, ' +
      'e-mail, URL, phone, formula, autonumber and UUID columns qualify. The phone camera reads the code ' +
      'through the browser\'s own detector (a built-in decoder is loaded when the browser has none); a ' +
      'USB scanner types like a keyboard and finishes with Enter, so it needs no camera at all.',
  },
  'scanner.hitFields': {
    kb: 'docs/manual/en/widgets/scanner.md',
    tone: 'info',
    short: 'The fields a found record shows on the card, for example the price and the stock.',
    long:
      'Values look the same as in a table: number format, currency, dates, select colours. Give a field its own ' +
      'label, or leave the label empty to use the field name. When several records carry the code, each one is ' +
      'listed with its own values. A field hidden from the viewer\'s role is not shown.',
  },
  'scanner.appendOnMiss': {
    kb: 'docs/manual/en/widgets/scanner.md',
    tone: 'warn',
    short: 'A miss offers to add a row that carries the code — a mistyped scan can become a record.',
    long:
      'When nothing matches, the viewer is offered an "Add" button; accepting creates a row in this table ' +
      'with the scanned code in the code field and nothing else filled in. The step is undoable with the ' +
      'global Undo, and the new row still obeys the table\'s required fields and role rules. Turn it off on ' +
      'tables where a stray row costs something (stock, invoices) and keep the lookup read-only there.',
  },
  'timer.duration': {
    kb: 'docs/manual/en/widgets/timer.md',
    tone: 'info',
    short: 'Written on Stop: a Duration column gets seconds, a Number column gets minutes or hours.',
    long:
      'The row is created on Start with the start time; Stop writes the end time and/or the duration, ' +
      'whichever fields are mapped -- one of them is enough, both is fine. A Duration column stores seconds ' +
      'and formats itself; a Number column gets the unit chosen below (minutes, or hours with two decimals). ' +
      'The running entry is remembered in this browser until Stop, so a reload does not lose it.',
  },
  'timer.person': {
    kb: 'docs/manual/en/widgets/timer.md',
    tone: 'info',
    short: 'Saves who made the entry, so a role can be limited to its own times.',
    long:
      'When somebody starts the clock or adds an entry by hand, the signed-in person is written into this field. ' +
      'The server does it, so nobody can clock time under another name with this timer. To limit a role to its ' +
      'own entries, add a row rule on this table in Workspace > Roles: this field is the signed-in user. A role ' +
      'with a row rule then cannot put another person into the field either. Entries from before stay as they are.',
  },
  'timer.linkStart': {
    kb: 'docs/manual/en/widgets/timer.md',
    tone: 'info',
    short: 'Moves the record in "Working on" to another status when the clock starts.',
    long:
      'Example: a task that is "To do" becomes "In work". The change happens only when the field holds the value in ' +
      '"From", so time added to a finished task does not open it again. It is an edit of the person who presses Start: ' +
      'without the right to change that field the clock still runs and the record stays as it is.',
  },
  // T1376: NOT pivot.linkDimFilter. That entry warns that a failing linked
  // record drops the source row out of the aggregation and moves every total
  // with it -- here nothing is aggregated and no total exists. The only thing
  // this filter changes is which records are OFFERED in the picker; rows already
  // logged against a record that no longer passes it keep their link and keep
  // showing it.
  'timer.linkFilter': {
    kb: 'docs/manual/en/widgets/timer.md',
    tone: 'info',
    short: 'Narrows what the "Working on" list offers -- it does not touch entries already logged.',
    long:
      'Conditions are evaluated on the LINKED table\'s fields and decide which records the picker offers, ' +
      'so a long project or client list becomes the handful that is actually current -- "only my open ' +
      'projects", "only this year". It is a filter on the CHOICES, not on the entries: rows already logged ' +
      'against a record that stops passing the conditions keep their link, keep showing it in the list under ' +
      'the clock, and are not rewritten. The picker lists every record that passes.',
  },
  'calculator.formulas': {
    kb: 'docs/manual/en/widgets/calculator.md',
    tone: 'info',
    short: "field('Label') reads an input; a result may use an earlier result by its label. Nothing is saved.",
    long:
      'Formulas use the same function set as the panel\'s formula fields and are evaluated on the server ' +
      'each time an input changes. Refer to inputs and to results ABOVE this one by their label, in quotes: ' +
      "field('Price') * field('Qty'). A choice input yields the chosen value (a number or a word). The " +
      'widget never writes to a table -- it is a what-if sheet, not a form.',
  },
  'calculator.syntax': {
    kb: 'docs/manual/en/widgets/calculator.md',
    tone: 'info',
    short: "Example: field('a') * (field('b') + 2). Click a chip to insert an input, a button for a sign or a function.",
    long:
      "An input is read as field('Label') -- the chips under the box insert it for you. Operators: + - * / " +
      'and brackets; comparisons = <> < > <= >= for if(). Numbers use a dot: 2.5. Functions: if(cond, then, else), ' +
      "for example if(field('Days') >= 7, 10, 0); and(a, b, ...), or(a, b, ...), not(a) join conditions; " +
      "round(x, decimals), abs(x), greatest(a, b, ...), least(a, b, ...). Text goes in quotes: 'PLN'. " +
      'The check under the box runs the formula with sample numbers; a division by zero there is not an error.',
  },
  'wizard.form': {
    kb: 'docs/manual/en/widgets/wizard.md',
    tone: 'info',
    short: 'Each SECTION of the form is one step; the section title names the step.',
    long:
      'The widget renders an existing record form as a wizard -- Back / Next between steps, required ' +
      'fields checked per step, submit creates the row. It has no form engine of its own: shape the steps ' +
      'in Settings → Forms by splitting the form into sections. "Default form" uses the table\'s default form.',
  },
  'scheduler.resource': {
    kb: 'docs/manual/en/views/scheduler.md',
    tone: 'info',
    short: 'A single select gives one row per option; a link gives one row per linked record.',
    long:
      'Rows of the board are the values of this field: people, vehicles, rooms, machines. A single select ' +
      'lists its options; a link lists the records of the linked table. Records whose field is empty land ' +
      'in the Unassigned row (when it is shown) and can be dragged onto a resource to assign them.',
  },
  'scheduler.dragEdit': {
    kb: 'docs/manual/en/views/scheduler.md',
    tone: 'warn',
    short: 'A drag writes the record at once: sideways = time, up/down = another resource, right edge = end.',
    long:
      'Each drag is one write and one Undo step. Moves snap to 15 minutes on the day scale, an hour on the ' +
      'week scale and a day on the month scale; a block without an end time is one hour wide and cannot be ' +
      'resized. On a phone or tablet a tap opens the block instead -- dragging is a mouse gesture. Turn this ' +
      'off for a read-only planning board.',
  },
  'tree.parentField': {
    kb: 'docs/manual/en/views/tree.md',
    tone: 'info',
    short: 'A link from this table to itself — each record points at its parent.',
    long:
      'Records with an empty parent are roots. A record whose parent is filtered out by the Filters tab ' +
      'becomes a root of its own, so a filtered tree still shows every matching record; a cycle in the ' +
      'data is never descended. If the table has no link to itself yet, add one in Raw Data (link to the ' +
      'same table).',
  },
  'matrix.dragEdit': {
    kb: 'docs/manual/en/views/matrix.md',
    tone: 'warn',
    short: 'A drop writes BOTH fields of the card at once — the row value and the column value.',
    long:
      'Moving a card into another cell sets the rows field and the columns field in one write and one Undo ' +
      'step. Dropping into a "None" row or column clears that field. Turn this off for a read-only overview.',
  },
  'alertBoard.rules': {
    kb: 'docs/manual/en/widgets/alerts.md',
    tone: 'info',
    short: 'Each rule = a table, a filter, a number and the threshold it must not cross.',
    long:
      'A rule aggregates the rows that pass its "Which rows count" filter (count, or sum / average / min / ' +
      'max of a numeric field) and compares the result with the threshold. Firing rules sit on top in ' +
      'severity order; a click opens the same filtered list a StatTile opens -- the rows behind the number. ' +
      'Rules are re-checked every N seconds and at once when the table changes live.',
  },
  'routeMap.addressField': {
    kb: 'docs/manual/en/views/route-map.md',
    tone: 'info',
    short: 'A Location field maps its rows at once; a text field lists them as not located until looked up.',
    long:
      'Rows with coordinates become pins. Rows that only have an address appear under "Not on the map" ' +
      'with a one-click Locate that looks the address up and writes the coordinates onto the row (undoable) ' +
      '-- a text column can later be converted to a Location field without migration. Three modes: Fast ' +
      'and Short compute the best order by time or by distance and save nothing; Manual drives your own ' +
      'order -- drag stops in the list, or use Optimize list to start from the best order and adjust. With a ' +
      'Manual order field the order is written to the rows (per role); the navigation links follow the mode shown.',
  },
  'signature.mode': {
    kb: 'docs/manual/en/record-card/signature.md',
    tone: 'warn',
    short: '"Replaces" drops the previous signature from the record when a new one is saved. Other files stay.',
    long:
      'Saving stores the drawing as a PNG in the attachment field. With "replaces the previous one" the ' +
      'earlier signature is removed from the record; photos and other files in the field stay; ' +
      'with "is added next to the previous ones" every signature is kept. Saving does not wait for the ' +
      'record\'s Edit mode, but the field\'s Editable-by-roles rule still applies.',
  },
  'stages.transitions': {
    kb: 'docs/manual/en/record-card/stages.md',
    tone: 'warn',
    short: 'Which role may move a record from which stage to which is set on the field, and the server enforces it everywhere.',
    long:
      'The Stages widget draws the whole path from the single-select field\'s options, in option order, ' +
      'and offers a button only for the moves allowed here: which role may go from which stage to which. ' +
      'The rules belong to the field, not to this widget, and the server checks them on every write: ' +
      'a table cell, a form, a bulk edit, an import and the API all refuse a move that is not listed. ' +
      'Because the rules sit on the field, two Stages widgets on one field always agree. You write the rules ' +
      'once, and a widget cannot widen them. ' +
      'With no rules listed the field has no workflow: any role may set any stage. Add one rule and only ' +
      'the listed moves are allowed. ' +
      '"Editable by roles" is the blunter setting next to this one: it decides whether a role may ' +
      'write the field at all, while these rules decide which move it may make. ' +
      'The optional fields for who moved it and when can stay empty; the widget works without them.',
  },
  // T2243: the production tree (a view type; on a page too since T2250).
  'prodtree.operations': {
    kb: 'docs/manual/en/views/production-tree.md',
    tone: 'warn',
    short: 'The order of this list is the order of work — it decides what waits for what.',
    long:
      'Each operation is a field that says it applies to a row (not empty) and a status field that says it ' +
      'is finished. Inside a row the operations follow this order; a part feeds the first operation of its ' +
      'assembly, and a sub-assembly feeds the assembly above it. "Parallel with the operation above" puts ' +
      'two operations on one stage so neither waits for the other. A step is framed as able to start when ' +
      'at least one of its elements has nothing unfinished before it. An operation ticked as an order is ' +
      'never framed: it shows delivered (its own status) and, for the rest, the state of the outgoing order ' +
      '(problem / to check / ordered / not ordered) read through the Order states lists below.',
  },
};
