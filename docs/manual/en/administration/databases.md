<!-- covers: screen:rawdata -->
# Databases

**Workspace → Databases** shows every table of your company with all its columns, without building a page. You use it to build the data model: tables, fields, links and formulas. You also use it to look at raw records and repair them.

![Databases screen](../../../screenshots/screen-rawdata.png)

## Who can open it

| Person | What they can do here |
|---|---|
| Owner | Everything on this screen. |
| Person with the Designer right | Open the tables, edit records, add, change and delete tables and fields, the view toolbar and the order of tables. Sees all rows and fields. Table access and extra databases are for the owner only. |
| Everybody else | Does not see this screen. They work on pages. |

The owner gives the Designer right under [Users](users.md). This screen works only in **Designer**. If you open it from **Live**, the panel switches for you and says so. An owner without the Designer right is sent to **Users** to switch it on first.

## The parts of the screen

| Part | What it is for | Read more |
|---|---|---|
| List of tables on the left | Find, add, rename, copy, order and delete tables. Decide which roles see a table. | [Tables](../database/tables.md) |
| **Records** | All records of the table in a grid that you can edit. | [Daily work on a table](../daily/table.md) |
| Toolbar above the grid | Saved views, filters, sorting, colours, search, import, deleted fields and records. | [Tools of the table editor](../database/editor-tools.md) |
| Column headers | Add, change, copy, move and delete fields. | [Fields](../database/fields.md) |
| **Layouts** | Designs of the record card for this table. | [Record layouts](../designer/record-layouts.md) |
| **Forms** | Designs of forms that add records to this table. | [Forms](../designer/forms.md) |
| **Defaults** | Starting values of new records. | [Rules for values](../database/field-rules.md#default-values) |
| **Reminders** | Messages sent before or after a date in a record. | [Due-date reminders](account.md#due-date-reminders) |
| **Dependencies** | Where this table and its fields are used. | [Dependencies](../database/editor-tools.md#dependencies-of-a-table) |

New to databases? Start with [How the database works](../database/overview.md).

## Good to know

- A change to a record is saved at once. There is no **Save** button for cells.
- A change to a table or a field works on all pages at once. It does not wait for publishing.
- A new table is visible only to the owner. The panel asks the owner who else may see it: see [Who can see a table](../database/tables.md#who-can-see-a-table).
- Most changes can be undone with **Ctrl+Z**. Deleted tables, fields and records stay under **Recently deleted** for a limited time.
