<!-- covers:  -->
<!-- settings: components/AddDatabaseModal.jsx, components/TableDeleteModal.jsx, components/rawData/RawSidebarBits.jsx, components/rawData/RawTablesSidebar.jsx, components/rawData/TableAccessDialog.jsx, components/rawData/TrashedTablesButton.jsx, components/SchemaDiffModal.jsx, pages/RawDataPage.jsx -->
# Tables

A table is a list of things of one kind, for example **Equipment**. You manage tables in the list on the left of **Workspace → Databases**. If you do not see **Workspace** in the menu, switch to **Designer** in the top bar: people with the design right see it only there.

![List of tables with the menu of the table Equipment](../../../screenshots/db-tables-sidebar.png)

## Find a table

- Type in **Search tables…** above the list.
- Click a table to open it. The address in the browser changes, so you can copy a link to the table or bookmark it.
- A red dot means that a field of the table is broken, for example a formula that points at a deleted field. An amber dot means that a page or a setting points at something that no longer exists. Open [Dependencies](editor-tools.md#dependencies-of-a-table) to repair it.
- A lock means that not all roles may see the table. See [Who can see a table](#who-can-see-a-table).

## Add a table

1. Click **New table** under the list of tables.
2. Type a name that no other table has.
3. Press **Enter** or click outside to create it. **Esc** cancels.

The new table opens at once. It has three starter fields, **Name**, **Notes** and **Active**, and two empty records. Rename or delete the fields that you do not need. Fill the two records or delete them: an empty one appears as "Unnamed row" when you link to this table.

To make a table from a spreadsheet, click **From file** next to **New table** (**New table from a CSV or Excel file**). The table then gets the columns of the file as fields, with proposed types, and its rows as records. See [A new table from a file](import.md#a-new-table-from-a-file).

**A new table is closed.** Only the owner and people with the design right see it, until the owner [opens it for roles](#who-can-see-a-table). This gives you time to set it up. The same holds for a copy of a table and for a table from a file.

If you are the owner, the panel asks right away: **Who can see** the new table? **Only the owner** is chosen. Pick **Only these roles** or **Everyone** and click **Save**, or click **Not now** and decide later. Other people with the design right read a message that only the owner sees the table.

## Menu of a table

Open **Table actions** with the three dots next to the table, or with a right-click. On a phone or tablet, use the three dots.

| Choice | What it does |
|---|---|
| **Rename** | Changes the name. Pages keep working. |
| **Duplicate** | Makes a copy with all fields and all records and opens it. There are no questions. Very big tables can take longer than one minute; then the panel reports an error and you should check the list before you try again. |
| **Who can see this table** | Opens the roles of this table. Owner only. |
| **Delete** | Opens the delete window. |

## Change the order

- Drag a table up or down. Owners and designers can do it, but not while something is typed in the search box.
- **Sort A→Z** puts all tables in alphabetical order once. Later you can drag them again.

The order is the same for everybody.

## Who can see a table

Only the owner sets this. Click the shield **Table access** above the list to see all tables at once, or **Who can see this table** in the menu of one table.

![Window that limits the table Invoices to chosen roles](../../../screenshots/db-table-access.png)

The list **Table access — which roles see which table** shows the current choice of every table. Click a table to change it.

| Setting | What it does |
|---|---|
| **Only the owner** | No other role. Every new table starts like this. |
| **Everyone** | All roles may read the table, as far as their pages and row rules allow. |
| **Only these roles** | Only the checked roles. **Owner** is always checked. If you check no role, only the owner sees the table. |
| **All tables**, **Back** | Return to the list. |

- **Save** works at once, on all pages. It does not wait for publishing.
- People without access see nothing from this table: no records, no search results, no names in link fields. A link field that points at a closed table shows **No access**.
- A widget on a page that shows a closed table says **You have no access to this table**. It does not name the table.
- The panel warns you when a page is open to a role that cannot see its table: in the [setup of the widget](../designer.md#a-table-that-your-team-cannot-see) and before you [publish](../designer/publishing.md#publish).
- To limit records instead of the whole table, use the row rules under [Roles](../administration/roles.md).

## The table screen

When a table is open, the top line shows its name, the number of fields and two numbers, for example "DB 272" and "Table 2615". They are the **DB id** and the **Table id**. Click a number to copy it. You need them only for the [API](../administration/api-access.md).

| Button | What it opens |
|---|---|
| **Records** | The records of the **Table**. |
| **Layouts** | Designs of the [record card](../designer/record-layouts.md). |
| **Forms** | [Forms](../designer/forms.md) that add records. |
| **Defaults** | **Default values for this table's fields**. See [Rules for values](field-rules.md#default-values). |
| **Reminders** | **Due-date reminders from this table's date fields**. See [Due-date reminders](../administration/account.md#due-date-reminders). |
| **Dependencies** | **Where this table and its fields are used**. See [Dependencies](editor-tools.md#dependencies-of-a-table). |

## Delete a table

![Window that asks for the name before a table is deleted](../../../screenshots/db-table-delete.png)

1. Choose **Delete** in the menu of the table.
2. Type the name of the table.
3. Click **Delete table** to remove the table with all its records.

The window wants a [snapshot](../administration/snapshots.md) that is not older than 48 hours. If there is none, you get two choices:

| Button | What it does |
|---|---|
| **Open Snapshots** | Leaves the window and opens the snapshot screen, where you can make one. This is the safe way. |
| **Delete anyway** | Deletes the table without a fresh snapshot. |

Widgets, links, lookups and formulas that used the table stop working. Check [Dependencies](editor-tools.md#dependencies-of-a-table) first.

## Bring back a deleted table

![List of recently deleted tables with the time that is left](../../../screenshots/db-tables-recently-deleted.png)

1. Click **Recently deleted** under the list of tables. The panel **Recently deleted tables** opens.
2. Find the table. You see how many fields it has and how much time is left.
3. Click **Restore**. The table returns with its fields and records. Its record layouts, forms and cards return too, unless somebody [removed them in the Publish window](../designer/publishing.md#publish).

Tables stay there for 30 days, unless the person who runs your server set another time (`BASEROW_TRASH_HOURS`). After that only a snapshot or a backup has the data.

## More than one database

With more than one database, the list of tables is grouped by database. [Search](../daily/search.md) looks in all of them.

Start with one database, and stay with one if you can. Tables in different databases cannot be linked. To keep people out of some tables, use [roles and table access](../administration/permissions.md), not a second database.

Extra databases are useful when you want to keep a separate area, for example **Workshop**, or connect a database that already exists on the same data server. Only the owner sees these controls.

### Add or connect a database

![Window for a new database](../../../screenshots/db-add-database.png)

1. Click **Add database**. The number next to it shows how many you have and how many are allowed.
2. Choose one of the two ways:

| Way | What you enter | Button |
|---|---|---|
| Create new | **Database name** | **Create database** makes an empty database. |
| Connect existing | **Base ID**, the number of the database on the data server, and a name if you want | **Connect database** adds it to the list. Its data is not copied or changed. |

### Menu of a database

Open **Base options** with the three dots next to the name of the database, or with a right-click. The first database of your company has the mark **primary**.

| Choice | What it does |
|---|---|
| **Duplicate base** | Copies the whole database with all records. The copy can be changed freely, so it is a good place to try out a big change. It runs in the background, and a small card in the corner shows the progress. You need a free place for one more database. When the original of a table has access settings for the table, its fields or its rows, only owners and designers see the copy, until you open it. See [Who sees a table](../administration/permissions.md). |
| **Snapshot** | Makes a [snapshot](../administration/snapshots.md) of all databases of your company, not only this one. |
| Export | Not ready yet. It is marked "soon". |
| **Detach base** | Removes the database from the panel. Click twice to confirm. The data stays on the data server and can be connected again. The primary database cannot be detached. |

## What changed since a snapshot

The window **Restore to this point** compares the tables of today with the tables in a snapshot. Open it from the list of [snapshots](../administration/snapshots.md), or while you restore something. Only the owner can use it.

![Comparison of today's fields with a snapshot](../../../screenshots/db-structure-changes.png)

| Mark | Meaning |
|---|---|
| **Comes back** | The field was in the snapshot and is gone now. |
| **Removed** | It did not exist at that time. |
| **Type changes** | The field has another type now. |
| **Renamed** | It has another name now. |
| **Options** | The list of options of a select field is different. |
| **Settings** | Another setting is different, for example the decimals. |
| **Unchanged** | Nothing changed. Hidden until you turn on **Show unchanged**. |

Small notes warn you about special cases: "new id" means that the field would be made again, "lossy" means that some values can be lost, and "blocked" means that this item cannot be restored from here.

### Restore to this point

**Restore to this point** returns the structure to the moment of the snapshot: tables, fields, and the values of fields that were deleted since. It does not rewind rows. To bring back deleted or changed rows see [Other ways back](../administration/snapshots.md#other-ways-back).

1. Click **Restore to this point** and read the summary.
2. Click again to confirm.
3. edablo first makes a new snapshot of today. Then it restores the old state.

- Fields that were added after the snapshot are deleted together with their values.
- The owner can undo the restore: **Workspace → Snapshots**, [Recent restores](../administration/snapshots.md#undo).
- A restore point that holds only part of the data cannot restore the structure. The window says so.
- A table that was deleted comes back from **Recently deleted tables**, not from here.
