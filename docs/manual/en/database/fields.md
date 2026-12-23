<!-- covers:  -->
<!-- settings: components/FieldEditorModal.jsx, components/fieldEditor/TypePickerControl.jsx, components/fieldEditor/DangerZone.jsx, components/fieldEditor/SaveImpactWarning.jsx, components/fieldEditor/DependenciesLink.jsx, components/table/DeleteFieldsModal.jsx, components/table/TableOverlays.jsx, components/table/AddColumnPicker.jsx, components/table/HeaderRow.jsx -->
# Fields

A field is one column of a table: a name, a price, a date, a link to a customer. This chapter shows how to add, change, copy, move and delete fields. The owner and people with the Designer right can do it.

## Add a field

![Window for a new field with the list of types](../../../screenshots/field-new.png)

1. Open the table in **Workspace → Databases**. With the design right you see **Workspace** only in **Designer** mode.
2. Click the plus **Add field** at the right end of the column headers.
3. Type the **Field name**.
4. Choose the **Field type**. You can type in **Search types…**.
5. Set the options of the type. See [Field types](field-types.md).
6. Click **Create field**. The new column appears at once.

To put a field in a certain place, right-click a column header and choose to insert a field to the left or to the right.

You can also add a field while you design a page. In the list of hidden columns of a table widget, click **New field** (**Create a new field in this table**). The column pickers in the widget setup and in the record layout have the same button.

### Show a hidden column

On a page in Designer mode, the plus at the end of the headers shows columns that the widget hides.

- Click a name under **Hidden columns** to show it.
- With more than 8 hidden columns there is a search box. The cross **Clear** empties it.
- If everything is visible, the list says "All fields are already shown."

## The edit field window

Open it in one of these ways:

- Right-click a column header and choose to edit the field.
- Click the pencil next to a field in **Columns** or under **Defaults**.
- Click the pencil next to a field in the setup of a widget or in a record layout.

![The edit field window of the text field Maker / Model](../../../screenshots/field-edit-window.png)

You can drag the window by its header and change its size in the bottom right corner. **Esc** or a click outside closes it without saving.

| Part, from top to bottom | What it is for | Read more |
|---|---|---|
| **Field name** | The name that everybody sees, unless you set a display label. Two fields of one table cannot have the same name. | |
| **Field type** | The kind of value. | [Field types](field-types.md) |
| Options of the type | Decimals, formats, options of a list, the formula and so on. | [Field types](field-types.md) |
| **Description** | Optional. An explanation that people see when they hover the small **i** in the column header. | |
| Default value | The value of new records. | [Default values](field-rules.md#default-values) |
| Constraints | Required, unique, allowed range. | [Rules for values](field-rules.md#required-unique-and-range) |
| Progress bar, button, link, label | How the value looks. | [How fields are displayed](field-display.md) |
| Linked records, select options, picker filter | What people can choose and add. | [Rules for values](field-rules.md#adding-options-and-records-from-a-picker) |
| Roles | Who sees and who edits the field. | [Roles of a field](field-rules.md#roles-of-a-field) |
| AI fill | Let AI write the value. | [AI fill](field-rules.md#ai-fill) |
| **Show dependencies** | Says how many places use the field and opens the list. | [Dependencies](editor-tools.md#dependencies-of-a-field) |
| **Delete field** | Removes the field. | [Delete a field](#delete-a-field) |

**Save changes** writes everything. **Cancel** throws your changes away. A part that does not fit the type is not shown. The parts about roles and AI fill are visible only to the owner.

## Menu of a column

Right-click a column header, or press it long on a touch screen. In **Databases** you find these actions:

| Action | What it does |
|---|---|
| **Edit field…** | Opens the [edit field window](#the-edit-field-window). |
| **Insert field left**, **Insert field right** | Adds a new field next to this one. |
| **Duplicate field** | See [Duplicate a field](#duplicate-a-field). |
| **Group by this field**, **Filter by this field**, **Sort A→Z**, **Sort Z→A** | Adds it to the open view. |
| **Show dependencies…** | Shows [where the field is used](editor-tools.md#dependencies-of-a-field). |
| **Freeze up to here** | Keeps the columns on the left in place while you scroll sideways. A second choice removes it. |
| **Set as primary field** | Makes this field the [primary field](#primary-field). Only in **Databases**. |

To delete one field, open it with **Edit field…**: see [Delete a field](#delete-a-field).

On pages, this menu has the display settings of the column instead. See [Columns](../designer/columns.md).

## Move and resize

- Drag a header to move the column. If several columns are selected, they move together.
- Drag the right edge of a header to change the width.
- The primary field stays first.

## Primary field

The primary field is the name of a record. It appears in link fields, in search results, as the title of a card and in messages. Choose something short that is different for every record, for example the machine number.

To use another field, right-click its header and set it as primary. The old one becomes a normal field. Link, multiple select and collaborator fields cannot be primary, because they have no single value to show.

- The primary field cannot be deleted.
- The window does not offer **Required (everywhere)** for it.

## Duplicate a field

![Window that copies a field with or without its values](../../../screenshots/field-duplicate.png)

1. Right-click the header and choose to duplicate the field.
2. Change the **New field name** if you want.
3. Under "Copy field values?" choose one:

| Choice | Result |
|---|---|
| **Structure only** (**Cells empty**) | A new field with the same settings and no values. **Enter** does the same. |
| **With data** (**Copy values**) | Also copies the values. |

Values are copied for text, long text, number, rating, duration, boolean, date, URL, email and phone fields. For other types, for example selects, links and files, you get the structure only, even with **With data**. The copy stands right after the original.

## Change the type of a field

You can change the type at any time. edablo converts the values it can convert.

![Notice about what happens to the values when a text becomes a single select](../../../screenshots/field-type-change.png)

1. Open the field and choose another **Field type**.
2. Read the notice under the type. It counts your real values: how many convert and how many would be lost.
3. Set the options of the new type.
4. Click **Save changes**.

### What is kept and what is lost

| From | To | What happens |
|---|---|---|
| Any simple type | Single line text, Long text | Values become their text form. Nothing is lost. |
| Text, number and similar | Single or multiple select | The different values become options. Works with up to 200 different values. With more, the change is refused. |
| Text | Number, date, rating, duration | Values that can be read are kept. The others become empty. The notice says how many and shows up to 5 examples. A rating above the maximum becomes the maximum. |
| Almost any type | Boolean | Values such as "true" become checked, everything else unchecked. |
| Link to table, lookup | Select or text | The names stay. The connection between the records is gone, and it cannot be built again from the names. Several names in one cell are joined with commas in a text field. A single select cannot hold several names: choose **Multiple select** instead. |
| Select, text, number, rating, formula | Link to table | edablo looks for records with exactly the same name in the chosen table. If two records have the same name, the first one is used. Values without a match are lost. No new records are made. If nothing matches, the change is refused. |
| Count, rollup, lookup | Single select, multiple select, text, long text | The results of today are stored as fixed values. They do not change any more. |
| Rollup | Count, and the other way round | The field is computed in the new way. |

For changes that touch links, edablo makes a [snapshot](../administration/snapshots.md) by itself first. Such a change is refused while fields in other tables read the link. The notice names them: delete them or point them at another field first.

Some types cannot be changed at all. The list then offers only what is possible.

### Filters that would break

Filters of widgets and views can depend on the old type. The same is true when you remove or rename an option of a select field, or lower the maximum of a rating. Then a question appears: the change will break a number of saved filter conditions. It lists the places. When records hold a removed option, the question also says how many records lose the value.

| Button | What it does |
|---|---|
| **Keep as is** | Cancels the change of type. |
| **Change anyway** | Changes the type. Repair the filters afterwards. |

### Undo a change of type

Press **Ctrl+Z**, or click **Undo** in the message that appears. The old type and the old values return. This works for about two hours and only in the same browser tab. Later, use a [snapshot](../administration/snapshots.md).

## Delete a field

1. Right-click the column header, choose **Edit field…** and click **Delete field** at the bottom of the window.
2. Read the summary. It says which formulas, pages and automations use the field.
3. Confirm with the second button, or click **Cancel**.

To bring the field back, press **Ctrl+Z** or use [Recently deleted fields](editor-tools.md#recently-deleted-fields). The values return too.

### Delete several fields

![Window that deletes three fields together](../../../screenshots/field-delete-several.png)

1. Hold **Ctrl** and click the headers of the fields. **Shift** selects a range.
2. Right-click one of them and choose to delete them.
3. Check the list in the window and confirm.

If one field cannot be deleted, the others are still deleted, and the window lists the failures. **Close** ends it. Every deleted field is a separate step for **Ctrl+Z**.

## Good to know

- The owner and people with the Designer right can delete fields. The primary field is protected.
- A name may be changed at any time. Formulas are updated with the new name.
- Changes to fields work at once on all pages, also for users in **Live**.
