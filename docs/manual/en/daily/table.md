<!-- covers:  -->
<!-- settings: components/table/TableToolbar.jsx, components/table/SearchControl.jsx, components/table/FilterButton.jsx, components/table/GroupPanel.jsx, components/table/SortPanel.jsx, components/table/OperatorButton.jsx, components/table/ExportMenu.jsx, components/table/LabelSheetPopover.jsx, components/table/TableFooter.jsx, components/table/AggregationPicker.jsx, components/table/TableBody.jsx, components/table/TableOverlays.jsx, components/table/SelectionBar.jsx, components/table/SelectionActions.jsx, components/table/BulkEditModal.jsx, components/table/EditableCell.jsx, components/table/HeaderRow.jsx, components/table/tableHelpers.jsx, components/table/useManualOrder.js, components/table/RowContextMenu.jsx, components/table/TableGridModals.jsx -->
# Daily work on a table

This chapter is for everybody who works with records in a table: finding rows, editing cells, changing many rows at once, totals and export.

The designer of the page decides which tools you get, and for which roles. If you miss a button from this chapter, it is switched off for your table or your role. See [Interactions](../designer/interactions.md).

![A table of the latest bookings](../../../screenshots/view-table.png)

## The toolbar

![Toolbar of the table Bookings](../../../screenshots/daily-table-toolbar.png)

| Button | What it does |
|---|---|
| **Group** | Puts rows with the same value together. |
| **Filter** | Shows only the rows that meet your conditions. |
| Sparkle, **Describe what you want to see** | AI makes the filter, the sorting and the groups from your sentence. |
| **Sort** | Orders the rows. |
| **Row height** | Sets how tall the rows are. |
| **Reset column widths to developer defaults** | Returns the widths that the designer set. If you changed nothing, the hint says **Column widths are at developer defaults**. |
| **Search** | Finds text in the table. |
| **Create record** | Opens a form for a new record. |
| **Import from file** | Brings in rows from Excel or CSV. See [Import](../database/import.md). |
| **Export data (CSV, Excel)** | Saves the table as a file. |
| **Export PDF** | Makes a PDF, or a sheet of labels. |

Above the table there can also be tabs and quick filters, made by the designer. The tab **All** shows all records. See [User filters](../designer/user-filters.md).

Your filters, groups and sorting are only for you. They do not change what other people see.

Sorting, groups and row height are remembered in this browser, for each table on each page separately. The search text is remembered too, if the designer left **Remember selection** on. Conditions that you add with **Filter** are gone when you leave the page.

### Search in the table

Click **Search** or press **Ctrl+F**, and type. The table shows only rows that contain the text in one of its columns. With several tables on a page, **Ctrl+F** opens the search of the one you used last. Without the **Search** button on the page it opens the search of the browser. **Clear search** or **Esc** shows all rows again.

To search in all tables at once, see [Search](search.md).

### Filter

Click **Filter**, choose a field, a condition and a value. You can add more conditions. **Reset to default** returns the filter that the designer set. All conditions are explained in [Filters](../designer/filters.md).

### Group

1. Click **Group** and check a field. The panel has a search box for fields.
2. Check a second field to make groups inside groups. Drag the fields to change their order.
3. The arrow next to a field changes the direction. The bin removes it.

In the table:

- Click the header of a group to fold or open it.
- **Expand all** and **Collapse all** work for all groups at once.
- A group header shows the number of rows and, if the designer added them, subtotals.
- **Reset to default** in the panel returns the groups of the designer.

### Sort

Click a column header to sort by it. Click again for the other direction, and a third time to stop. An arrow in the header shows the direction.

With **Sort** you can use more fields at once. The first field in the panel counts first. Drag the fields to change the order. Numbers, dates and durations start with the largest or the newest value. **Reset to default** returns the sorting of the designer.

### Manual order

Some tables let you put rows in your own order, for example the stops of a delivery day.

![Manual order switched on in the sort panel, with the handle of a row](../../../screenshots/daily-table-manual-order.png)

1. Click **Sort** and choose **Manual order**. The other sort fields are switched off.
2. Hover a row. A dotted handle appears at its start (**Drag to reorder**).
3. Drag the row to its new place.

To order a long list quickly, sort it by a field first. Then click **Sort** > **Save as manual order**. The rows keep the order you see, and you can drag single rows after that. Rows hidden by a filter keep their place. The button is not shown while the table is grouped.

The order is saved for everybody who uses this order. **Reset manual order** clears it. **Ctrl+Z** takes back one move, or the whole **Save as manual order**.

### Row height

Choose **XS**, S, M, L or **XL**. XS shows one line of text, XL shows the most. The panel remembers your choice. **Reset to default** returns the height that the designer set.

### Ask AI for a view

![AI proposes two conditions and a sort](../../../screenshots/daily-table-ask-ai.png)

1. Click the sparkle **Describe what you want to see**.
2. Write it in your words, for example "Equipment that should be back already, newest first". Click Ask or press **Ctrl+Enter**.
3. Check the proposed view: the conditions, the sorting, the groups and the columns. A note lists the parts of your sentence that AI could not use, for example **Sorting is switched off for this table**.
4. Click Show to use it. Nothing is saved.

If the designer allows own filters, you can keep it with "Save as my filter". A designer can also add it for everybody with "Add to page".

## Rows

### Number and checkbox of a row

The first column shows the number of the row. Hover it to see a checkbox and, if the record can be opened, the icon **Open record**.

Right-click the header of this column to choose what the number means: **Display order** (1, 2, 3) or **Row identifier (DB id)**, the permanent number of the record.

### Select rows

| Action | Result |
|---|---|
| Click the checkbox (**Select row**, **Deselect row**) | Adds the row to the selection or removes it. |
| **Shift** + click | Selects all rows from the last one to this one. |
| Checkbox in the header | Selects all rows, or none. |

When rows are selected, a bar appears with the number of rows and the actions:

- the cross clears the selection,
- **Edit cells** changes one field in all of them, see [Change many rows](#change-many-rows),
- buttons of the designer run for all selected rows. The panel asks first. A button without a name of its own is called **Set values**. A button can have a limit, for example "Select at most 50 rows". When some rows cannot be saved, the panel names them and says why. When **Undo** cannot bring some of them back, the message says which. The others are saved, and Undo takes them back.

### Menu of a row

Right-click a row. On a touch screen, press it long. If several rows are selected, duplicate, copy, edit cells and delete work for all of them.

![Menu of a row](../../../screenshots/daily-table-row-menu.png)

| Choice | What it does |
|---|---|
| **Insert row above**, **Insert row below** | Adds an empty row in this place. |
| **Duplicate** | Makes a copy of the row or of the selected rows. A field that must be unique stops it, and the panel names the field. Fields that you may not see or may not edit stay empty in the copy, and their files are not copied. If such a field is required, the panel does not make the copy and tells you why. |
| **Copy to clipboard** | Copies the rows, for example for Excel. |
| **Copy to clipboard with header** | Copies the names of the columns too. |
| **Edit cells** | Changes one field in the selected rows. |
| **Public link** | Makes a link for a person without an account. See [Public links](records.md#public-links). |
| **AI extract**, **AI fill fields** | AI fills fields of this record. See [Let AI fill a record](records.md#let-ai-fill-a-record). |
| **Enlarge row** | Opens the record in a bigger window. |
| **Unlink** | Only in a list of linked records: removes the link. The record itself stays. |
| **Delete**, **Delete row** | Deletes the row or the selected rows, after a question. |

### Add a row

- Click **Add row** under the last row. An empty row appears. Fill its cells.
- Or click **Create record** to fill a form.

If your filter or sorting would hide or move the new row, it stays where you made it for now, with a note such as "Will be filtered" or "Will be sorted". It moves when you leave it.

### Delete rows

1. Select the rows, right-click and choose the delete action.
2. Read the question and click **Delete**. **Cancel** keeps the rows.

You can bring the rows back with the Undo button at the top or with **Ctrl+Z**.

If you delete from a list of linked records, the window warns you that the record disappears everywhere, not only from this list. It shows how many other records use it. If some of the links are in places that your role cannot see, it says so, without a number. You must check "I understand this removes the record everywhere it's linked." To remove only the link, choose **Unlink**.

## Cells

### Edit a cell

1. Click the cell.
2. Type or choose the value.
3. Press **Enter** or click outside to save. **Esc** keeps the old value.

A long text opens in a box, with the cursor at the end of the text. There **Enter** starts a new line, **Save** or **Tab** saves, and **Esc** keeps the old value.

A change is saved at once. If the server refuses it, the cell gets a red frame for about 4 seconds, with the reason, and the old value returns.

How each kind of field works: [Edit every kind of field](records.md#edit-every-kind-of-field).

| Icon in a cell on hover | What it does |
|---|---|
| **Expand** | Shows the whole text in a small window. |
| **Edit**, a small arrow down | Opens the list of a select field. |
| Arrow out of a box | Opens the link in a new tab, starts an email or calls the number. A click on the text itself opens the editor. |

A window with a long text has its own search: press **Ctrl+F** (**Search (Ctrl+F)**) and type.

Cells that you may not change do nothing on a click, or open the record.

### Select cells with the keyboard and the mouse

If the designer switched on the selection of cells, the table works like a spreadsheet. In **Databases** it is always on.

![Selected range of three columns and five rows](../../../screenshots/daily-table-cell-range.png)

| Action | Result |
|---|---|
| Click a cell | Opens its editor. Press **Esc** to leave the editor; the cell stays selected. |
| **Ctrl** + click | Selects the cell and does not open the editor. |
| **Enter** | Opens the editor of the selected cell. |
| Arrow keys | Move to the next cell. |
| **Tab**, **Shift+Tab** | Select the next cell or the one before; at the end of a row, the first cell of the next row. While you type in a cell, **Tab** saves the value first, like **Enter**; in a long text too. |
| **Shift** + arrow keys | Make the range bigger or smaller. |
| **Shift** + drag with the mouse | Selects a range. |
| **Ctrl+C** | Copies the range. |
| **Ctrl+V** | Pastes, starting at the top left cell of the selection. |
| **Delete** | Clears the cells. |
| **Esc** | Ends the selection. |
| **Ctrl+Z**, **Ctrl+Shift+Z** | Undo and redo. |

The selection disappears when the order of the rows changes.

### Copy and paste

- One copied value pasted into a selected range fills the whole range.
- Between tables of the panel, all kinds of fields can be copied, also links, files and people. The fields must be of the same type. Links must point at the same table.
- You can copy to Excel and from Excel. From Excel you cannot paste files, links, people and multiple selects.
- A single select accepts only a name that is already an option. Capital letters do not matter.
- A checkbox accepts true, 1, yes, y, x and checked as "checked".
- Cells that cannot take the value are skipped and flash red. A message says the result: "Pasted 12 cells · 3 skipped (read-only or invalid)."

Paste never adds new rows. If the copied range is longer than the table, the rest is skipped.

### Fill cells with the handle

The small square at the bottom right corner of the selection is the fill handle.

1. Select one or more cells with the values.
2. Drag the handle down, up, left or right. Only one direction works at a time. At the edge the table scrolls by itself.
3. Release the mouse. The values repeat in the new cells.

The handle copies values. It does not continue a series such as 1, 2, 3. To fill sideways, the next column must have the same type.

### Clear cells

Press **Delete**. Required fields, the primary field and read-only fields keep their values, and the message says how many cells were skipped.

## Change many rows

The window **Edit cells** writes one value into all selected rows.

![One change of the daily rate for five rows](../../../screenshots/daily-table-bulk-edit.png)

1. Select the rows and click **Edit cells**.
2. Choose the field on the left.
3. Enter the value on the right.
4. Check the line at the bottom, for example "Will update 5 rows". Click **Apply**. **Cancel** closes the window without a change.

| Field | What you can do |
|---|---|
| Text | Set a text. |
| Number | Set the value, or add an amount. Write a negative number to subtract, for example -5. Empty cells are skipped. |
| Date | Set the date, or add a number of days. Empty cells are skipped. |
| Boolean | **Checked** or **Unchecked** for all rows. |
| Rating, select, people | Choose the value. |
| Link | Choose the records. They replace the links that are there. |
| File | You can only clear it. |

The list shows only the columns that are visible in this table and that you may change. "No editable fields in this view." means there are none.

For a number, choose **Set value** or **Add amount**. For a date, choose **Set date** or **Add days**; a negative number of days moves the date back.

**Clear field** empties the field in all selected rows. One **Ctrl+Z** takes the whole change back. Big changes run in the background. You find them under [Recent operations](../database/editor-tools.md#recent-operations).

Good to know:

- To change all rows of one kind, filter the table first. Then check the box in the header to select every row that is left.
- Rows that already have the value are not written again. The message shows the result, for example "Updated 12 rows (2 skipped — empty)".
- If one row does not accept the value, for example because of a rule of the field, no row is changed. You see "Bulk edit failed — changes rolled back."
- People whom you assign this way get no notification. Assign them in a single record if they should get one.
- You can drag the window by its top bar, and change its size at the bottom right corner.

## Totals

The line under the table shows the number of rows. It can also compute a total for each column.

![Sum under Value and the list of calculations under Days](../../../screenshots/daily-table-totals.png)

1. Move the mouse under a column and click **Summarize**.
2. Choose the calculation. **Change summary** appears later in the same place. The result counts the rows you see: a filter and the search change it.

| Calculation | Result | For |
|---|---|---|
| **None** | No total | All fields |
| **Empty**, **Filled** | How many cells are empty or filled | All fields except booleans |
| **Percent empty**, **Percent filled** | The same in percent | All fields except booleans |
| **Unique** | How many different values | Text, number, duration, date, single select |
| **Distribution** | List of the values with the number of rows. Click it to open. | Text, number, duration, date, single select, checkbox |
| **Sum**, **Average**, **Median** | Total, mean and middle value | Numbers. A duration has only the sum. |
| **Min**, **Max** | Smallest and largest value | Numbers, durations |
| **Standard deviation**, **Variance** | How far the values are from the average | Numbers |
| **Earliest**, **Latest** | First and last date | Dates |
| **Checked**, **Unchecked** | How many boxes are checked or not | Booleans |
| **Percent checked**, **Percent unchecked** | The same in percent | Booleans |
| **Total size** | Size of all files | Files |

Lookups, collaborators and UUID fields have no totals. Links and multiple selects can only be counted as empty or filled.

Your choice of calculations is remembered in this browser.

The total counts all rows that meet your filter, not only the rows on the screen. If it fails, you see "Could not load totals" with **Retry**.

## Columns

- Drag a header to move a column, and its right edge to change the width, if the designer allows it. The widths are saved for you.
- Hover the small **i** in a header to read what the column means.
- A column shows the name of the field, or a shorter title that the designer gave it. A list of offers, for example, can have the columns **Nr**, **Date**, **Machine Type**, **Customer**, **Machine**, **Price**, **Status** and **Modified**.

## Export and print

### CSV and Excel

1. Set the filter, the sorting and the groups as you need them.
2. Click **Export data (CSV, Excel)**.
3. Choose **CSV** for a plain file with commas, or **Excel (XLSX)** for a formatted table.

The file contains the visible columns in your order, with the filter, search, sorting, groups and totals that you see. Fields that your role may not see are never in the file.

### PDF

Click **Export PDF**. A preview opens, where you can print or save it. The PDF shows the same rows and columns as the screen. The designer sets the paper, the title and the colours. See [Print and export](../designer/print-export.md).

### Sheet of labels

If the designer switched labels on, **Export PDF** first asks what you want:

![Settings for a sheet of labels with QR codes](../../../screenshots/daily-table-labels.png)

- **Print table** makes the normal PDF.
- **Or a sheet of labels** makes one label for every row, for example a QR code for each machine.

| Setting | What it does | Default |
|---|---|---|
| **Encode** | **Choose the column whose value the code carries**. The list starts with **Choose a column**. | None |
| **Symbology** | Kind of code: **QR code**, **Code 128** (letters and numbers as bars) or **EAN-13** (product number of 12 or 13 digits). | QR code |
| Across | Labels side by side, 1 to 12. | Set by the designer |
| Width (mm) | 10 to 210 | Set by the designer |
| Height (mm) | 10 to 297 | Set by the designer |
| **Print the value under the code** | Writes the text under the code. | On |

Click **Print labels** to make the sheet. The [scanner](../widgets/scanner.md) can read the codes.

## Good to know

- Other people see your change within moments, without loading the page again.
- A cell that somebody else or an automation changed lights up for a moment, with a small picture of the author. Your own changes do not light up.
- If the connection is slow, the panel shows how many rows are loaded, for example "400 / 2000".
- Press **?** to see the [keyboard shortcuts](search.md#keyboard-shortcuts).
