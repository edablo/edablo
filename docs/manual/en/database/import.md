<!-- covers:  -->
<!-- settings: components/ExcelImportModal.jsx, components/excelImport/ColumnMapper.jsx, components/excelImport/inferTypes.js, components/excelImport/ImportParts.jsx, components/excelImport/DefaultValuesSection.jsx, components/excelImport/ImportPreview.jsx, components/excelImport/MatchSection.jsx, components/excelImport/matchRows.js, components/excelImport/PresetBar.jsx, components/excelImport/RowRangePicker.jsx -->
# Import from Excel and CSV

The import reads an Excel or CSV file and writes its rows into a table. It can add new records, and it can update records that already exist. Nothing is written before you see a preview and confirm it.

Open it with **Import from file** in **Databases**, or in a table on a page where the designer switched the import on. To make a new table straight from a file, use **From file** next to **New table**. See [A new table from a file](#a-new-table-from-a-file).

![Import window with columns joined to fields](../../../screenshots/db-import-mapping.png)

## Limits

| What | Limit |
|---|---|
| Kinds of files | .xlsx, .xls, .csv |
| Size of the file | 15 MB |
| Sheets in one file | 64 |
| Cells in one file | 2,000,000 |
| Rows in the preview | The first 200. All rows are imported. |

## Import a file

1. Choose the file, or drop it into the window. **Choose different file** takes another one.
2. Check how the file is read. See [Reading the file](#reading-the-file).
3. Join the columns of the file to the fields of the table. See [Columns and fields](#columns-and-fields).
4. Click the button that starts with "Review". You see the rows as they will be written.
5. Correct what is wrong. **← Back** returns to the settings.
6. Click **Import** to write the rows into the table.
7. Wait for the summary, then click **Done**.

## Reading the file

| Setting | What it does | Default |
|---|---|---|
| **Sheet** | The sheet of an Excel file. | The first one |
| **Separator** | The sign between the columns of a CSV file: Auto, **Comma ,**, **Semicolon ;**, **Tab** or **Pipe \|**. | Auto |
| **Header row** | The row with the names of the columns. Rows above it are skipped. | 1 |
| **All rows** or **Custom** | Takes the whole sheet, or only the rows from one number to another. | **All rows** |
| **Decimal** | The decimal sign in numbers: **Auto**, point or comma. | **Auto** |
| **Day format** | The order in written dates: **Auto**, D/M/Y, M/D/Y or Y-M-D. | **Auto** |

**Decimal** appears only when a number or rating field is joined to a column. **Day format** appears only with a date field. Both matter only for cells that hold text. Real Excel numbers and dates are read as they are.

| Message | What to do |
|---|---|
| "No data rows found below the header row — check the header row number." | Set **Header row** to the row with the names of the columns. |
| "Duplicate column titles" | Two columns of the file have the same name. You can still join each of them to its own field. |

## Columns and fields

On the left are the columns of the file, on the right the fields. Next to **Map columns to fields** you see how many are joined.

- Columns with the same name as a field are joined by themselves. Capital letters and spaces do not matter.
- Click a field to choose another one. The list has a search box.
- **— skip —** means that the column is not imported.
- One field can take only one column.

### Which fields can be filled

| Can be imported | Cannot be imported |
|---|---|
| Text, long text, URL, email, phone, number, rating, boolean, date, single select, multiple select, link to table | Files, collaborators, duration, and all fields that the panel fills, such as formulas, lookups and autonumber |

The window lists the fields that cannot be targets.

### Create the missing fields

A column that has no field yet can get one. You see this only if you may change the structure of the table: the owner, and people with the Designer right. Everybody else imports as before.

| Control | What it does |
|---|---|
| **Create field** | Next to a column that is skipped. The column becomes a new field with the column's name and a proposed type. |
| **Create all missing fields (** number **)** | Above the list. Does the same for every column that is skipped. |
| **New field name** | The name of the new field. You can change it. A name that the table already has, or that two new fields share, is marked and the import waits until you change it. |
| **New field type** | The proposed type is marked with *. The reason stands below the list. Choose another type if you want. |
| **X** (**Do not create - skip this column**) | Do not create the field. The column is skipped again. |

Nothing is created before you click **Import**. If you close the window before that, the table stays as it was. The preview names the fields that **Import** will create.

How the type is proposed, from the values in the column:

| Values in the column | Proposed type |
|---|---|
| Numbers and amounts, also with spaces, a comma or a currency | **Number**, with as many decimal places as the file uses |
| Dates, with or without a time | **Date**, with the time when the file has one |
| Only yes / no, tak / nie, true / false | **Boolean** |
| A few values that repeat, for example a status | **Single select**, with these values as options |
| E-mail addresses, web addresses, phone numbers | **Email**, **URL**, **Phone number** |
| Text with line breaks, or longer than 255 characters | **Long text** |
| Numbers with zeros at the front (000123), mixed values, anything unclear | **Single line text** |

The proposal looks only at the values. If one cell in a column of numbers says "n/a", the column is proposed as text, so no value is lost. An empty column title becomes "Column" and the number of the column. A name that already exists gets " 2".

## A new table from a file

In **Databases**, click **From file** next to **New table**. The window **New table from file** opens, without a table yet.

1. Choose the file. The name of the table is taken from the file, and from the sheet when the file has several. You can change it in **Table name**.
2. Every column becomes a field. Change names and types as described in [Create the missing fields](#create-the-missing-fields). **X** (**Leave this column out**) leaves a column out, and the row then shows **— skipped · include —**. Click it to take the column back.
3. The star marks the primary field, the one that names each record. It is the first column at the start. Hover it: **Primary field (names each record)**, or **Make this the primary field** on the other columns. A primary field cannot be a boolean or a single select. Such a column becomes text when you star it.
4. Click the button that starts with "Review", check the preview, and click **Import**.

The table is made with exactly these fields and the rows of the file, and the panel opens it. Like every new table, it is [closed](tables.md#add-a-table) until the owner opens it for roles.

### Presets

If you import the same kind of file every month, save the settings.

| Control | What it does |
|---|---|
| List of presets | **Auto-map columns** stands first and joins columns by name. Choose a preset below it to use the saved settings, with the choice for existing records. Columns are found by their name. If the name is missing, the position in the file counts. |
| **Save as preset** | Saves how the columns are joined now (**Save the current mapping as a preset**). Type a name of up to 100 characters and click **Save**, or **Cancel**. |
| Bin next to a preset | Deletes the preset. |

Everybody who can import may use a preset. Only the owner and people with the Designer right can save or delete one. The hint **Map at least one column first** means that nothing is joined yet, so there is nothing to save.

## Values for all rows

Under "Default values" you give a fixed value to a field that has no column in the file. Click "+ Add default…" and choose the field.

| Field | Choices |
|---|---|
| Date | **Fixed date**, **Import date** (the day of the import, the first choice) or **Import time** (day and time) |
| Boolean | **Yes** for checked, **No** for not checked |
| Single select | One option, or **— none —** |
| Others | Type the value |

**Remove default** deletes the line. A field can have a column or a default, not both. The normal [default values](field-rules.md#default-values) of the table work in addition, for fields that the file leaves out.

## Add or update

**Existing records** decides what happens with records that are already in the table.

| Choice | What happens |
|---|---|
| **Add every row as new** | Every row becomes a new record. This is the default. |
| **Update existing, add new** | If a record with the same value exists, it is updated. If not, a new record is added. |
| **Only update existing** | Matching records are updated. Rows without a match are skipped. |
| **Only add new** | Rows without a match are added. Existing records are not changed. |

With every choice except the first, **Match rows on** names the field that identifies a record. It says **Choose a field…** until you pick one, and the import cannot go on without it.

- The match field can be a text, long text, number, email, URL or phone field that is joined to a column. Choose one that is different for every record, for example the article number. Links, select lists and dates cannot be used.
- **Match case** decides about capital letters. Off, which is the default, ABC-1 and abc-1 are the same record. On, they are two different records. An updated record keeps its own spelling of the match value.
- If the file has the same match value twice, nothing is imported. The same happens if the table has it twice and the import would update it. The window shows the double values. Correct them first.
- Only the joined fields are changed. An empty cell in the file does not clear the field. All other fields of the record stay as they are.

## How values are read

| Field | How the import reads it |
|---|---|
| Number | Spaces and currency signs are removed. With **Auto**, the last point or comma is the decimal sign. Choose **Decimal** yourself if 1.250 means one thousand two hundred fifty. |
| Rating | Rounded to a whole number. |
| Boolean | true, 1, yes, y, x, checked and similar words are checked. Everything else is unchecked, and the preview marks it. |
| Date | A date that starts with four digits is read as year, month, day. If one part is bigger than 12, it must be the day. In other cases **Day format** decides, then the date format of the field. A date that could be read in two ways is marked. Years with two digits: 70 to 99 mean 1970 to 1999, 00 to 69 mean 2000 to 2069. |
| Single select | Must be the name of an option. See below. |
| Multiple select, link | Several values stand between commas, semicolons or line breaks. |
| Link to table | Finds the record by its name. If there is none, the cell stays empty and the row is still imported. A link to the same table can also name another row of the file, see below. |
| Text | The value as Excel shows it, for example with the zeros at the front. |

Empty rows are skipped.

### Rows that belong to each other

A file can hold records that link to each other in the same table: a parts list where each part names the assembly it belongs to, or tasks that name the task they wait for. Join the column with the names to the first field of the table, and the column with the link to the link field. The order of the rows does not matter.

The import first adds all rows and then sets these links. If a record with this name is already in the table, the link goes to that record. If two rows of the file have the same name, the cell stays empty and the preview says so. **Undo import** removes the added rows together with their links, and gives records that were already there their old links back. Whoever may import may also set these links; the right to bulk edit is not needed for that.

## The preview

![Preview of the rows before the import](../../../screenshots/db-import-preview.png)

- The table shows up to 200 rows with the values as they will be written.
- If you match rows, the line at the top counts new, updated and skipped rows, and **Action** shows it for each row: **New** adds a record, **Update** changes an existing one, **Skip** leaves the row out.
- Marked cells have a problem. Hover a cell to read it. A cell with a problem stays empty, and the rest of the row is imported.
- If the file has select values that are not options yet, you see the list of them. Check **— create** to add them as new options. If you do not check it, these cells stay empty.

## During and after the import

The rows are written in groups. You can stop with **Abort import**. The button then says **Stopping after current batch…**, because the group that is running is finished first. Rows that are already written stay.

![Summary after the import](../../../screenshots/db-import-summary.png)

The summary shows:

- how many rows were added, updated and skipped,
- rows that failed, with the reason (the first 100),
- rows that the server did not confirm, if the connection broke or the answer took too long,
- cells that were left empty, with the reason (the first 60),
- how many empty rows were skipped,
- the fields or the table that the import created.

If the server does not confirm a group of rows, the import stops and does not send them again. These rows may already be in the table. Check the table first, and then import only the rows that are missing. **Undo import** does not remove unconfirmed rows, because the panel does not know their numbers.

If the import stops after it created fields, for example because a field could not be made or you clicked **Abort import**, the fields stay. The summary names them, and **Undo import** removes them.

| Button | What it does |
|---|---|
| Undo import | Deletes the rows that this import added and puts the old values back into the records it updated. Fields that this import created are deleted too: they go to the trash and can be brought back from [Recently deleted fields](editor-tools.md#recently-deleted-fields) while they are listed there. Ctrl+Z does the same, and Ctrl+Shift+Z brings everything back. The button says **Undoing the import…** while it works. If a rule or a role does not allow it, nothing is undone and you see the reason. |
| Undo import (delete table) | After a [new table from a file](#a-new-table-from-a-file): deletes the whole new table. This is only in the summary, not on Ctrl+Z. |
| **Import another file** | Starts again with the same table. |
| **Done** or **Close** | Closes the window. |

Undo first checks the table on the server. If somebody changed it after the import, for example in another tab, through the API or with a connector, nothing is deleted at once. You see what changed: rows that were added, changed or deleted in the new table, fields that were added to it, or rows whose values in the new fields were edited. **Undo anyway** then deletes it all, with these changes. **Keep** leaves everything as it is. Ctrl+Z does not ask: it shows the same message and changes nothing.

## Good to know

- Test with a few rows first: choose **Custom** and import rows 2 to 5.
- Before you update many records, make a [snapshot](../administration/snapshots.md), because Undo import works only until you close or reload the panel.
- The [rules of the fields](field-rules.md) are checked. Rows that break a rule fail, and the summary names them.
- On a page, the designer decides which roles may import. See [Interactions](../designer/interactions.md).
- To export instead, see [Export and print](../daily/table.md#export-and-print).
