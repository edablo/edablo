<!-- covers:  -->
<!-- settings: components/widgetConfig/InteractionsTab.jsx, components/widgetConfig/interactions/index.jsx, components/widgetConfig/CardQuickActionsCfg.jsx, components/widgetConfig/StatJumpTarget.jsx, components/widgetConfig/CardJumpPicker.jsx -->
# Interactions

On the **Interactions** tab you decide what people can do with a widget: search, sort, add and delete records, open the record card, export. Each action is one switch.

![Interactions of the table Bookings, with the role menu of Deleting rows open](../../../screenshots/setup-interactions.png)

## Who may use an action

When a switch is on, a role button appears next to it. Its hint is **Roles that can use this**. Choose which roles get the action. Without a choice everybody has it. The owner always has it.

A few switches have no role button, for example the click on a chart.

How strict it is:

- Import, export, PDF, adding, duplicating, deleting, linking and unlinking are checked by the server too.
- Search, sort, filter, group, row height and similar tools only change the screen of one person. They cannot change data.
- The right to edit a field is separate. See [field rules](../database/field-rules.md).

## Viewer toolbar

These tools are for tables and lists. For a table, the group on the screen is called "User actions". Kanban has **Search**, **Filter** and **Group**, and they are on from the start. A tree has its own search and row height. Other views do not have them.

The table says where a tool is available. In a new table **Search**, **Sort**, **Filter** and **Group** are on and the rest is off. In a new list all of them are off.

| Switch | What people can do | Table | List |
|---|---|---|---|
| **Search** | Find records by typing. | Yes | Yes |
| **Row height** | Choose how tall the rows are. | Yes | No |
| **Resize columns** | Drag the edge of a column header. | Yes | No |
| **Sort** | Choose the order. | Yes | Yes |
| **Filter** | Add their own conditions with the filter button. | Yes | Yes |
| **Group** | Group the records by fields. | Yes | Yes |
| **Save own filters** | Keep a set of filters under a name in their account. See [User filters](user-filters.md#filters-that-people-save-themselves). | No | Yes |
| **Fill handle (selection mode)** | Select cells and drag the small square to copy a value down, as in a spreadsheet. | Yes | No |
| **Summary footer** | See a row with sums and counts under the table. | Yes | No |

Everything that people choose here is only for them. Your settings stay the start for everybody.

## Import, export and print

| Switch | What people can do | Default |
|---|---|---|
| **Import (CSV / XLSX / XLS)** | Load a file into the table. See [Import](../database/import.md). | Off |
| **Export (CSV / XLSX)** | Download the rows as a file. | Off; on in a pivot and in pages from a template |
| **File name (empty = table name + date)** | The name of the exported file. You can insert the name of the view and of the widget with the plus button. The preview under the box ends in .csv / .xlsx, because the file is a spreadsheet, not a PDF. | Empty |
| **Export PDF** | Print the widget or save it as PDF. Its settings are in [Print and export](print-export.md). | Off |
| **Print / PDF of this list** | Only for the list that opens from a number or a chart. Shows the printer in its header. When it is off, the server refuses the print as well. | On |

An export contains what the person sees: the same columns, filters, sorting and search. A pivot has only **Export (CSV / XLSX)** and **Export PDF**.

## Row operations

| Switch | What people can do | Where |
|---|---|---|
| **Add row** | Add an empty record with one click. It exists at once. | Table, list, calendar, timeline |
| **Create record** | Open a form. The record is made when they save. | Table, list, calendar, timeline |
| **Duplicating rows** | Make a copy of a record. | Table, list, calendar |
| **Deleting rows** | Delete records. | Table, list, calendar |
| **Bulk edit selected rows** | Select several rows and change a field in all of them. | Table |
| **Public form link (row menu)** | Make a link for somebody without an account, who can fill in or correct this record. | Table |

**Add row** and **Create record** are separate. You can switch on one, both or none.

With **Create record** you also choose the **Form**. Without a choice nothing opens. **+ New form** makes a new one, and the icon with two sliders, **Manage forms**, opens the list. See [Forms](forms.md).

With **Public form link (row menu)** you choose a **Preset form**. It is then already chosen when people make a link, and they can still change it. With **Ask on each link** nothing is chosen and people pick the form every time. See [Public links](forms.md#a-link-for-one-record).

## Open a record

Each view has one switch that opens the record card. Only the name is different.

| View | Switch | Default |
|---|---|---|
| Table, a click on the open icon of a row | **Open record details** | Off |
| List, kanban, gallery | **Open record on card click** | On |
| Tree, a click on a row | **Open record on row click** | On |
| Calendar, a click on an event | **Open record on event click** | On |
| Timeline, a click on a bar | **Open record on bar click** | On |
| Matrix | Open record on card click | On |
| Scheduler | Open record on block click | On |
| Route map, the icon on each stop | **Open record from the list (icon on each stop)** | On |
| Scanner | Open record from a hit | On |
| Timer | Open record from an entry | On |

When it is on, two more settings appear:

| Setting | What it does | Default |
|---|---|---|
| **Layout** | Which card opens. The list starts with **— select —** until you pick one. **+ New layout** makes a new one, and the icon with two sliders, **Manage layouts**, opens the list. Without a layout nothing can open. If the chosen layout was deleted, a red message tells you. See [Record layouts](record-layouts.md). | Not set |
| **Opens at** | **Top of the record** shows the start of the card. Or choose a section: the card then scrolls to it and unfolds it. The hint says the same: **Open at section -- the record opens with this section expanded and scrolled to the top**, which helps with long cards. | **Top of the record** |

In a matrix and in a scheduler, a click without movement opens the record, and a drag moves it.

## Actions of single views

| View | Switch | What people can do | Default |
|---|---|---|---|
| Kanban | **Drag cards between stacks** | Change the status by dragging a card. | On |
| Kanban | **Card sorting** | Sort the cards of a column for themselves. | On |
| Kanban | **Collapse stacks** | Fold columns. | On |
| Calendar | **Drag events to another day** | Change the date by dragging. | On |
| Timeline | **Drag bars to reschedule** | Move a bar, or drag its edge to change the start or the end. | On |
| Route map | **Reorder stops (drag, Optimize list)** | Change the order of the stops. It is written into the **Manual order field** that you set on the **Display** tab. Without that field only designers can change the order. | On |
| Tree | **Search the tree** | Find rows by typing. | On |
| Tree | **Row height** | Choose how tall the rows are. The browser remembers it. | Off |
| Chart | **Click bar to see records** | Open the list of records behind a bar, a slice or a point. | On |

Dragging changes data. People also need the right to edit the field.

On a calendar, hover over a day. The plus adds an empty record on that day. The form icon opens the form with the date filled in. **Duplicate** and **Delete** are in the menu of the right mouse button. On a timeline, drag over an empty part of a lane to add a record for these days.

## Clicks on numbers and pictures

| Widget | Setting | What it does | Default |
|---|---|---|---|
| Stat tile | **On click — open filtered list** | A click opens the records behind the number. | Off |
| Stat tile and progress bar | **On click — go to page** | A click leads to another page. See below. | Off |
| Image | **Link (open on click)** | A click opens the address that you type. Empty means that the image cannot be clicked. | Empty |

When a tile has both the list and the page, a click opens the list and a small arrow leads to the page.

### Choose the target page

Inside a record card the first choice is **Another page** or **This card**. **This card** shows the titled sections of the card you are designing (**Section of this card**); a click scrolls that card to the section and opens it if it was folded. If the section is later removed, a note says so.

After you switch on **On click — go to page**, choose as exactly as you need. Each choice opens the next one. Steps with only one possibility are skipped. When you change a step, the steps below are emptied.

| Step | Where the click leads |
|---|---|
| **Page** | The page that opens. |
| **Section (optional)** | Scrolls to this section and unfolds it. |
| **Widget (optional)** | Scrolls to this widget. |
| **Widget view (optional)** | Opens this view of the widget. |
| **Filter tab (optional)** | Opens this filter tab, for example Overdue. |
| **Section in record (optional)** | When the widget shows a record: the section on the card. |
| **Widget in record (optional)** | The widget on that card. |
| **Filter tab in record (optional)** | The filter tab of that widget. |

If a target disappears later, a yellow note tells you which one:

- **Page config could not be loaded — the page may have been removed.** The page is gone or you cannot read it. Choose another one.
- **Saved section no longer exists on this page.** Choose a section again, or leave it empty.
- **Saved widget no longer exists in this section.** The widget was deleted or moved. Pick it again.
- **Saved view no longer exists on this widget.** The view was deleted. Pick another view.
- **Saved tab no longer exists on this view.** The filter tab was deleted. Pick another tab.
- **Saved record section no longer exists in this layout.** The section on the card was deleted. Pick another one.
- **Saved record widget no longer exists in this section.** The widget on the card was deleted or moved. Pick it again.
- **Saved record tab no longer exists on this widget.** The filter tab on the card was deleted. Pick another one.

The click still works while a note is shown. It leads as far as it can.

## Quick actions on cards

Lists, kanban boards, trees and galleries can have up to two quick actions on each card. On a phone, people swipe the card. On a computer, they click small buttons. You can also show the buttons on every card all the time, on a phone too. A kanban board has only the buttons, because a swipe there moves the board.

![Two quick actions on the list of service orders, and their buttons on a card](../../../screenshots/setup-quick-actions.png)

1. Find **Quick actions** at the end of the tab. They need a card view that people may edit.
2. Choose what **Swipe left** and **Swipe right** do. A swipe to the left means that the finger moves to the left.

| Setting | What it does | Default |
|---|---|---|
| Action | **(none)** switches it off. **Set a value** writes a value into a field. **Postpone (date)** moves a date: people choose tomorrow, in 3 days, in a week, or any day. **Open a form** adds a record. **Open this record** shows the record in a layout you choose. | **(none)** |
| **Field** | The field that changes. The list starts with **(choose field)**, and shows only fields that fit the action: select, checkbox, number, rating and text, or dates for postponing. | Not set |
| **Table** and **Form** | For **Open a form**: the table that gets the new record, and its form. If the form has a link to the table of the card, the card is filled in there. | Not set |
| **Record layout** | For **Open this record**: the layout that opens. The list starts with **(choose layout)**. A short layout works best, with only the fields people fill in at that moment. | Not set |
| **Value** | Only for setting a value. For a select pick an option, or **(clear)** to empty it. For a checkbox pick **Checked** or **Unchecked**, which sets or removes the tick. | Not set |
| **Also write today into** | Only for setting a value: a date field that gets today's date in the same step, for example the day of the answer. **Undo** takes both back. People who may not edit that date change only the value. | **(nothing)** |
| Icon and label | What the button shows. **Remove icon** takes the icon away. Without both, the button shows the value. | No icon |
| **Show as buttons** | **On hover (computer)**: small buttons when the mouse is over the card. **Always, on a phone too**: a strip with buttons under every card. **Never**: only the swipe. | **On hover (computer)** |

- After an action a message with **Undo** stays for a few seconds. **Ctrl+Z** works as well.
- Postponing keeps the time of day, when the field has one.
- Only people who may edit the field see the action.

## Manual order

**Manual order** lets people drag the rows of a table and saves the result for everybody. Everybody who may edit rows of the table may put them in order, with the mouse or with **Save as manual order**. **Bulk edit** is not needed for it. To allow fewer people, use the role button.

Under **Order** you choose which order they change:

| Choice | What it means |
|---|---|
| **Global (Baserow row order)** | The normal order of the table. It is the same everywhere. Not offered for linked lists on a record card. |
| An order with a name | An extra order that you made for this table. |
| **— select —** or **none yet** | Nothing is chosen. The second text means that the table has no orders of its own, so make one first. |

The icon with two sliders, **Manage manual orders**, opens the list of orders. See [Grouping and sorting](grouping-sorting.md#arrange-records-by-hand).

## Linked lists on a record card

A linked list has the same switches and two more: **Link** and **Unlink**. They decide if people can connect existing records and take them off again. Both are on from the start, have role buttons, and are checked by the server. See [Record layouts](record-layouts.md#linked-records).

A list that shows a lookup is only for reading. Its switches for changes are missing.

## Good to know

- Some widgets, such as text, have no interactions. The tab says so.
- The switches belong to one view. A widget with a table and a calendar has two sets.
