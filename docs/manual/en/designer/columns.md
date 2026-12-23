<!-- covers:  -->
<!-- settings: components/widgetConfig/ColumnsSection.jsx, components/widgetConfig/ColumnSettingsPopover.jsx, components/widgetConfig/CodeColumnCfg.jsx, components/widgetConfig/AddLinkedOverrideCfg.jsx, components/widgetConfig/LinkFilterModal.jsx, components/widgetConfig/LinkMiniatureBuilder.jsx -->
# Columns

Each field of a table is a column. On the **Columns** tab of the setup window you choose which columns a widget shows, in which order, and which of them people can edit. The icon with two sliders next to a column opens its own settings.

![List of columns in the setup window of the table Fleet](../../../screenshots/setup-columns.png)

## Choose the columns

| Control | What it does |
|---|---|
| Search columns | Narrows the list. It does not change the widget. |
| **Show all** | Shows every column of the table. |
| **Hide all** | Hides every column. Then switch on the few that you need. |
| Grip | Drag a shown column to another place. You can also drag the header in the table itself. |
| Eye | Shows or hides one column. |
| Pencil | Decides if people can change values here. The hint is **Unlock editing** for a locked column and **Lock editing** for an open one. Fields that are calculated, such as formulas, have no pencil. |
| Crosshair, **Scroll to column** | Moves the table to this column, so that you find it in a wide table. |
| Two sliders, **Column settings** | Opens the settings of the column. See below. |

Shown columns stand at the top. Hidden ones are in their own list below. A hidden column that you switch on returns to its place in the order of the table.

Good to know:

- A new table widget shows no columns. Click **Show all**, or switch on the ones that you need.
- A field that you add to the table later is hidden in this widget until you show it.
- Hiding a column only tidies the screen. People can still find records by its value, and you can filter by it. To keep a value secret, limit the field itself with **Visible to roles**. See [field rules](../database/field-rules.md).
- Even an unlocked column cannot be changed by a person whose role may not edit the field.

### Broken columns

A column with a triangle has a problem. Red means that it points to something that no longer exists, for example a lookup through a deleted link. Yellow means that the panel could not find out. A red button above the list counts the broken columns. Click it to see only them. Click it again, **Show all columns**, to see the full list.

## Column settings

Open them with the icon with two sliders, or with a right-click on a column header in the table. The window has up to three parts.

![Settings of the number column Daily rate, shown as a bar with its value](../../../screenshots/setup-column-settings.png)

### Arrange

These commands work at once and only for you. The browser remembers the sorting and the groups. The filter is gone when you leave the page. The commands are there when the widget allows people to group, filter or sort.

| Command | What it does |
|---|---|
| **Group by this field** | Groups the rows by the values of this column. |
| **Filter by this field** | Opens the filter panel with a condition for this column. |
| **Sort A→Z**, **Sort Z→A** | Sorts by this column, upwards or downwards. |

To set the order for everybody, use [Grouping and sorting](grouping-sorting.md).

### This view

These settings change the column in this view only. Other widgets stay as they are.

| Setting | What it does | Default |
|---|---|---|
| Label (this view) | Another name in the header. Press **Enter** to accept. Leave it empty to use the display label or the name of the field. | Empty |
| Show in this view | The same as the eye in the list. | |
| Allow editing | The same as the pencil in the list. Calculated fields say "Read-only field". | |
| **Freeze up to here** | This column and all columns to its left stay in place when people scroll sideways. It applies to everybody. | None; on a narrow screen the first column |
| **Unfreeze from here** | Ends the freezing at this column. | |

In the database area the freeze is remembered in your browser, and the first column has the note **Primary field — always visible**, because it cannot be hidden there. Freezing has no effect on the PDF.

### Field, everywhere

These commands change the field in the table itself, so every widget changes. People need the right to change the structure of tables. They are described in [Fields](../database/fields.md).

| Command | What it does |
|---|---|
| **Insert field left**, **Insert field right** | Creates a new field and puts it next to this column. |
| **Duplicate field** | Makes a copy of the field, with or without its values. |
| **Show dependencies…** | Lists every place that uses the field. Check it before you delete. |
| **Set as primary field** | Makes this field the name of the record. |
| **Edit field…** | Opens the field editor: name, type, format, rules. |
| **Delete field…** | Deletes the field and its values after a question. |

You can select several column headers with **Ctrl** and a click. The window then shows the number of columns and the command **Delete** with the number of **fields** that it removes.

## Numbers: format and progress bar

The format of a number (decimals, thousands separator, currency sign) belongs to the field. Set it once under **Edit field…**. It is then the same everywhere. See [field display](../database/field-display.md).

A number can also be drawn as a bar, per view:

| Setting | What it does | Default |
|---|---|---|
| **Show as** | **Value** writes the number. **Bar** draws only a progress bar. **Bar + value** draws the bar and the number. | What the field says, normally **Value** |
| **Reset** | Removes the setting of this view, so the one of the field applies again. | |

The colours of the bar and the number at which it is full belong to the field. Set them under **Edit field…**. Without them the bar goes from red to green and is full at 100. Only on cards can one place have its own colour and maximum, for example for a [field on a record card](../record-card/field.md).

## Codes: QR and barcodes

**Draw the value as** turns the text of a cell into a code that a phone or a scanner can read.

| Choice | Use it for |
|---|---|
| **Plain value** | Normal text. This is the default. |
| **QR code** | Any text: serial numbers, web addresses. |
| **Code 128** | Letters and digits in one line, for example "EXC-0042". |
| **EAN-13** | Product numbers with 12 or 13 digits. The panel calculates the 13th digit, or checks it. |

- When a value does not fit, the cell says why, for example when an EAN has letters.
- Checkbox, rating, linked records and locations draw their own cell, so the choice is grey there. Hover it to read the reason.
- The code gets bigger with the row height.
- To print a whole sheet of codes, see [labels](print-export.md#a-sheet-of-labels).

## Files

**Mode** decides how files look in the cell. **Thumbnails** shows small pictures and is the default. List shows the file names.

## Linked records

For a link field the column settings decide how people pick records.

| Setting | What it does | Default |
|---|---|---|
| **Picker** | The look of the search window. **List** shows one line for each record. **Cards** shows a small card with a photo and several fields. | **List** |
| **AI suggest** | When the search finds nothing, AI looks for records that mean the same, for example "small digger" for "Mini excavator". It first compares names for free. A question to the AI takes about a second and costs a little. Owners and designers see this switch. | Off |
| **Filter** | Click **Set filter** to limit which records can be picked. The hint says **Narrow which records can be picked in THIS widget (ANDed with the field's global filter)**: both filters must match. | All records |
| **+ New** | Who may create a new record from the search window. See below. | As set in the field |

### The filter of the picker

The window **Picker filter (this widget)** holds the conditions. They work like every other [filter](filters.md), and can take a value from the record that is being edited. Example: in Bookings, offer only equipment with the State Available.

- Records that are already linked stay visible, also when they do not match any more.
- The window can be made bigger at its bottom right corner. It remembers the size.
- There is no save button. Press **Esc** or click outside to close it.

### Design the card

When **Picker** is **Cards**, you can arrange the card: a photo, one big line, and rows of fields. The box **Preview** shows the first record of the linked table, so you see the result while you work. The settings are the same as for [cards](../views/cards.md).

### Who may add a record

The field says who may use **+ New** in the search window. Each place can only make it stricter:

| Choice | What it does |
|---|---|
| Inherit from field | The setting of the field applies. This is the default. The text in brackets shows what it is. |
| **Off in this place** | Nobody sees **+ New** here. |
| **Only roles…** | Only the chosen roles see it. Pick them under **Roles allowed to add**. At first, all roles that the field allows are chosen. |

When **+ New** is off in the field itself, the list is grey. Switch it on under **Edit field…** first.

## Column width

In Designer, drag the edge of a column header. The width is saved for everybody. In **Live**, people can change widths only when **Resize columns** is on under [Interactions](interactions.md), and the change is only for them.

## Good to know

- Settings in "This view" are part of the page. They reach people after you [publish](publishing.md).
- Commands in "Field, everywhere" change the table at once, for everybody, without publishing.
- A cards list has no columns. Its fields are chosen on the **Display** tab. See [Cards](../views/cards.md).
