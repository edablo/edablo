<!-- covers:  -->
<!-- settings: components/rawData/RawViewToolbar.jsx, components/rawData/RawSidebarBits.jsx, components/rawData/TrashedFieldsButton.jsx, components/rawData/TrashedRowsButton.jsx, components/FieldDependenciesModal.jsx, components/TableDependenciesModal.jsx, components/table/HeaderRow.jsx, components/table/TableGridModals.jsx, components/RecentOperationsModal.jsx -->
# Tools of the table editor

Tables can have fifty columns or more. This chapter describes the tools around the grid in **Workspace → Databases**: saved views, colours of field types, jumping to a column, dependencies, deleted fields and the list of big changes.

![Saved views and the toolbar above the grid in the table editor](../../../screenshots/db-editor-toolbar.png)

## Saved views

The tabs above the grid are views of this table. A view remembers which columns you see, the filter, the groups, the sorting, the colours and the row height. Owners and designers see the tabs and the toolbar.

- Add a view with the plus at the end of the tabs. One table can have up to 50 views.
- Double-click a tab to rename it. Drag it to change the order.
- The eye on a tab hides the view (**Hidden from users**) or shows it again.
- **View options** on a tab has **Set as default**, **Duplicate** and **Delete view**. The default view has a star and opens first.
- A new field of the table appears in every saved view by itself.
- Every change in the toolbar is saved to the open view by itself. The panel reports it when saving fails.
- These views are for work on the data. They are not the same as the views that users see on pages.

## The toolbar

| Button | What it does | Saved in the view |
|---|---|---|
| **Columns** | Shows, hides and orders columns. Click a name to scroll to the column. The pencil opens the field. The primary field is always first. | Yes |
| **Filter** | Shows only records that meet conditions. See [Filters](../designer/filters.md). | Yes |
| **Grouping** | Puts records with the same value together. See [Grouping and sorting](../designer/grouping-sorting.md). | Yes |
| **Sort** | Orders the records. | Yes |
| **Colours** | Colours rows or cells by a rule. See [Colours](../designer/colors.md). | Yes |
| **Row height** | Sets how many lines a row shows. | Yes |
| **Field type colours** | Colours the columns by their type and lets you jump between them. See below. | No |
| **Search** | Finds text in the records. The cross **Clear search** empties it. | No |
| **Import from file** | Opens the [import](import.md). | No |
| **Recently deleted fields** | Brings back a deleted field. See below. | No |

You can also click a column header to sort by it, or right-click it for sorting, grouping and filtering. In this editor these choices go into the open view, not into a temporary state.

## Field type colours

This tool answers questions such as "where are all the links?" or "which columns are formulas?".

![Columns of the table Bookings coloured by their field type](../../../screenshots/db-field-type-colours.png)

1. Click **Field type colours** in the toolbar. You see a list of the types in this table, with a colour and the number of columns.
2. Choose what to colour:

| Control | What it does |
|---|---|
| **Colour all types** | Colours every column by its type. The word **ON** shows that it is active. Click again to switch it off. |
| Name of a type | Colours only the columns of this type. Click again to switch it off. |
| **Previous column of this type** (arrow) | Scrolls to the column of this type that is before the current one. |
| **Next column of this type** (arrow) | Scrolls to the next column of this type. After the last one it starts again from the first. |

The crosshair between the two arrows is only a sign for "jump to". It is not a button.

The colours are only a help for your eyes. They are not saved, and nobody else sees them.

## Jump to a column

There are three ways to get to a column in a wide table:

- **Columns** in the toolbar: type part of the name and click the result.
- The arrows next to the crosshair under **Field type colours**.
- The button **Scroll to this column in the grid** (a crosshair) in the dependency windows.

## Column headers

| Action | What happens |
|---|---|
| Right-click (long press on a touch screen) | Opens the [menu of the column](fields.md#menu-of-a-column). |
| Click | Sorts by this column. A second click reverses the order, a third removes it. |
| Drag the header | Moves the column. |
| Drag the right edge of the header | Changes the width. |
| **Ctrl** + click | Selects one more column. |
| **Shift** + click | Selects all columns from the last one to this one. **Esc** clears the selection. |
| Hover the small **i** | Shows the description of the field. |
| Click the orange or red triangle | The field is broken. Opens the dependencies of the table. |
| Plus at the right end, **Add field** | Adds a [field](fields.md#add-a-field) at the end of the table. |

When several columns are selected, you can drag them together or delete them together. See [Delete several fields](fields.md#delete-several-fields).

On a page, the plus is called **Show a hidden column**. It opens the list of columns that the widget hides.

## Row numbers

Right-click the header of the first, narrow column (long press on a touch screen). Under **Row numbers** choose what the numbers mean:

| Choice | What you see |
|---|---|
| **Display order** | 1, 2, 3 and so on, in the order on the screen. This is the default. |
| **Row identifier (DB id)** | The permanent number of the record. It never changes and is not used again. Useful for the API and for support. |

## Dependencies of a field

Before you change or delete a field, look where it is used. Right-click the column header and choose the dependencies of the field, or click **Show dependencies** in the [field window](fields.md#the-edit-field-window).

![Places where the field Days is used](../../../screenshots/db-field-dependencies.png)

| Section | What it lists |
|---|---|
| **Used by** | Formulas, lookups, rollups and counts that read this field. A switch shows or hides link fields. |
| **Computed from** | The fields that this formula, lookup or rollup reads. |
| **Link target** | The table that a link field points at. |
| **Cross-table dependants** | Fields in other tables that read this field through a link. |
| **Used in the panel** | Pages and designs that show or use it. |
| **Used by automations** | Rules that read or write it. A mark says if the rule is live or a draft. |

Each line has its type and place:

- Field types appear with their names: **Single line text**, **Long text**, **URL**, **Email**, **Phone number**, **Number**, **Rating**, **Duration**, **Autonumber**, **Boolean**, **Date**, **Single select**, **Multiple select**, **File**, **Link to table**, **Formula**, **Lookup**, **Rollup**, **Count**, **UUID**, **Created on**, **Last modified**, **Created by**, **Last modified by**, **Collaborators**, **Password** and **Button** (the [button field of Baserow](field-display.md#button-field-of-baserow)).
- Places in the panel are **Page**, **Record layout**, **Record form**, **Miniature** (a small preview card of a record), **Raw view** (a saved view in this editor) and **Table setting** (for example a picker filter).
- Places in automations are **Trigger**, **Condition**, **Action** and **Webhook**.

Click a field in the list to see its own dependencies. The arrow at the top goes back. **Scroll to this column in the grid** closes the window and shows the column. A line marked **broken reference** points at something that was deleted.

A field of the type **Password** can appear only in a database that was connected from outside. You cannot create this type in edablo.

## Dependencies of a table

Click **Dependencies** at the top of an open table.

![Places where the table Customers is used](../../../screenshots/db-table-dependencies.png)

| Section | What it lists |
|---|---|
| **Broken fields** | Formulas, lookups and rollups that show an error, because something they read is gone. Open the field and repair it. |
| **Broken config references** | Settings of pages and layouts that point at a field which no longer exists. **Clean up** removes these leftovers from the settings. It does not change records. |
| **Fields** | All fields with the number of places that use them. Click one to see the details. |
| **Incoming links** | Link fields in other tables that point at this table. |
| **Used in the panel** | Pages, layouts and forms that use the table. |
| **Used by automations** | Rules and webhooks that use the table. |

**broken reference** marks a single broken line. **Scroll to this column in the grid** works here as well.

## Recently deleted fields

![List of deleted fields that can be restored](../../../screenshots/db-fields-recently-deleted.png)

1. Click **Recently deleted fields** in the toolbar.
2. Find the field and click **Restore**. It returns with its values.

Fields stay there for 30 days, unless the person who runs your server set another time (`BASEROW_TRASH_HOURS`). The panel shows the time that is left. Drag the corner **Drag to resize the panel** to make the list bigger.

Right after a delete, **Ctrl+Z** does the same.

## Recently deleted records

![List of deleted records that can be restored](../../../screenshots/db-records-recently-deleted.png)

1. Open the table in **Databases** and click **Recently deleted records** in the toolbar. The number on the icon says how many there are.
2. Find the record. You see its name and number, when it was deleted, by whom, and how much time is left.
3. Click **Restore**. For several records, tick them, or tick **Select all shown**, and click **Restore selected**. The number on the button says how many are ticked.

The record returns with its old number, its values and its links. If a link leads to a record that is deleted too, the panel names the field. The link shows again when you restore that other record.

| Deleted by | What it means |
|---|---|
| **Deleted by** a name | This person deleted it in the panel. |
| **Deleted with an API token of** a name | A program did it, for example n8n. The name is the owner of the token. |
| **approved by** a name | An AI assistant proposed it and this person agreed. |
| **Deleted by the automation**, or **not in the panel** | It was deleted directly in the database, past the panel. |

- The owner and designers see all deleted records of the table. If the field that names the records is hidden from you, the list shows **No name**.
- Everybody else brings back only what they deleted themselves, with **Ctrl+Z**, within 24 hours.
- Records stay as long as [deleted fields](#recently-deleted-fields). After that only a snapshot or a backup has them.
- A deleted table takes its records with it: [bring the table back](tables.md#bring-back-a-deleted-table) first.

## Recent operations

Big changes run in the background: deleting hundreds of rows, adding rows, filling cells. To check if such a change finished, click your name at the bottom of the menu and choose **Recent operations**. Every user has this list. It shows only your own work. Single edits are not listed.

![List of big changes of the last 7 days](../../../screenshots/db-recent-operations.png)

| Line | Meaning |
|---|---|
| **Deleted rows** | A delete of many records. |
| **Added rows** | New records that were added together. |
| **Edited cells** | Cells changed by paste, fill, bulk edit or a button. |
| **Duplicated rows** | Copies of records. |

You see the time, the table, the state and the result: how many rows worked and how many failed. The list keeps up to 50 changes of the last 7 days. **Refresh** reads it again.
