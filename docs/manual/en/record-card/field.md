<!-- covers: record:field -->
<!-- settings: components/widgetConfig/FieldWidgetDisplayCfg.jsx, widgets/recordWidgets/FieldWidget.jsx -->
# Field

The Field widget shows one field of the record, with its name and value. People can also edit the value on the card if you allow it.

![A single field showing a record number](../../../screenshots/record-field.png)

## When to use it

- You want to show any column of the table on the card.
- People should be able to correct or fill in a value without leaving the card.
- You build a form: the same widget is used there. See [forms](../designer/forms.md).

## Add it

1. In the record layout designer, press **+** in a section.
2. Pick the field under **Columns**. Use the search box to find it.
3. If the column does not exist yet, choose **Create field**.

Click the widget to open its setup.

## Data Source

![The Data Source tab of a field on a card](../../../screenshots/card-field-data.png)

| Setting | What it does |
|---|---|
| **Table** | The table of the card. It is fixed. |
| **Field** | The field to show. If it was deleted from the table, the setup says **This field no longer exists.** Pick another one. |
| **Target table** | For link fields: the table the link leads to. It is fixed. |

### On a form

A form has more settings here, in the group **Form field**.

![The settings of a date field on a form, filled with the date of today](../../../screenshots/card-field-form.png)

| Setting | What it does | Default |
|---|---|---|
| **Required** | The form cannot be sent while the field is empty. The name has a red star. | off |
| **Editable** | Off shows the field but does not let people type. Such a field needs a default value. | on |
| Default > **Static** | The field starts with the **Default value** you type. For a checkbox choose **Checked** or **Unchecked**. With no value, the panel may fill the field from the record the form was opened from, or from the filters of the view. | chosen |
| Default > **Auto** | The panel fills the field. **Auto value** shows with what. It depends on the type of the field, and some types do not have it. | |
| Default > **None** | The field always starts empty. | |

| Auto value | What is filled in |
|---|---|
| **Today's date** | The date when the form is opened. For date fields. |
| **Tomorrow's date** | The day after today. For date fields. Example: a change that is valid from tomorrow. |
| **Current date & time** | The date and the time. For date fields with time. |
| **Current user** | The person who fills in the form. |
| **Parent record** | The record from which the form was opened. For link fields. Example: a new invoice is linked to the booking whose button opened the form. |
| **Field of the parent record** | A value copied from the record from which the form was opened. For text, number, date, single select, e-mail and phone fields. Example: the usual order quantity of an article. See [Forms](../designer/forms.md). |
| **Signed-in person** | The person who fills in the form, in a link field to the People table. The owner sets that table in **Workspace → Roles**. The server finds the person by the e-mail they sign in with. An account without a person picks one by hand. |

For e-mail, **URL** and phone fields, the setup warns you if the default value does not look right.

## Visible

**Always** shows the widget on every record. **Conditional** shows it only for records that match a filter, for example a return date only when the status is "returned". See [visibility](../designer/visibility.md).

## Display

Only settings that fit the type of the field are shown.

![The Display tab of a number field](../../../screenshots/card-field-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Value size** | The size of the **Value**: **XS**, **S**, **M**, **L** or **XL**. For attachments it is the size of the pictures: 40, 64, 128, 256 or 320 px. | **S** |
| **Value align** | Left, centre or right. Not for single select fields. | left |
| **Height** | **Auto** grows with the content. **Fixed** keeps the size of the widget. Then a long text ends with "…" and has an **Expand** button. | **Auto** |
| **Bottom gap (px)** | Lifts the lower edge, so that it lines up with the fields next to it. For long texts, and for attachments with **Fixed** height. | 0 |
| **Number format** | For numbers: **Show as** **Value**, **Bar** or **Bar + value**, with **Bar colour** and **Bar max**, the value that fills the whole bar. | **Value** |

### Choice fields

![Display settings of a multiple select field](../../../screenshots/card-field-choice.png)

| Setting | What it does | Default |
|---|---|---|
| **Chip style** | For single select fields: **Chip** colours only the value. **Filled** colours the whole box. | **Chip** |
| **Display** > **Dropdown** | Shows the chosen value. A click opens the list. | chosen |
| **Display** > **List** | Shows all options under each other, with the chosen ones marked. | |
| **Display** > **Chips** | Shows all options next to each other. For multiple select fields. | |
| **Values** | For several values: **Side by side** or **Stacked** under each other. | **Side by side** |

### Link fields

![Display settings of the link field Equipment](../../../screenshots/card-field-link.png)

| Setting | What it does | Default |
|---|---|---|
| **Link** and **Unlink** | Who may add links and who may remove them, by role. They appear when **Editable** is on. Switching both off makes the field read-only. | on |
| **Link picker** | How records look in the window where people pick one: **List** or **Cards**. | **List** |
| **Linked records** | How the linked records look on the card: **Chips** or **Cards**. | **Chips** |
| Card content | For cards: a picture and the fields to show. A preview is next to it. It works as in [cards](../views/cards.md#what-a-card-shows). | primary field |
| **Picker filter** | Press **Set filter**. The hint says: **Narrow which records can be picked HERE (ANDed with the field's global picker filter)**. So both filters apply: this one and the one set in the field itself. | none |
| **+ New record** | A button that creates a record in the other table and links it. **Inherit from field** follows the field, **Off in this place** hides the button, and **Only roles…** limits it. If it is switched off in **Edit field…**, you cannot turn it on here. | **Inherit from field** |
| **AI suggest** | Helps the search in the picker: when a search finds nothing, AI looks for records that fit. Each such search has a small cost. Owners and designers see this setting. See [AI](../administration/ai.md). | off |

To show linked records as a table, a calendar or a chart, use [Linked records](linked.md).

### Attachment fields

![Display settings of an attachment field](../../../screenshots/card-field-attachments.png)

**Attachments** has these settings:

| Setting | What it does | Default |
|---|---|---|
| **Display** | **Thumbnails** shows small pictures. **List** shows the file names. | **Thumbnails** |
| User can switch view | Adds a button that reads **Switch to list** or **Switch to thumbnails**. | off |
| Show file name | Writes the name under each picture. | off |
| Allow expand | Adds **Expand**, which shows all files in a larger window. | on |

A click on a file opens it: see [file previews](file-previews.md).

## Editing

**Editing** > **Editable** lets people change the value on the card. It is off at first. You can limit it to certain roles.

The roles set on the field itself always apply. The card can only narrow them. The **Editable** roles on the card shape what people see. To truly stop a role from writing a field, use **Editable by roles** in the field settings: see [field rules](../database/field-rules.md).

## On the card

![A text field being edited, a linked customer and an attachment field](../../../screenshots/card-field-edit.png)

- A field you can change has the hint **Click to edit**. Press Enter or click elsewhere to save, and Esc to keep the old value. In a long text, Enter starts a new line, so click elsewhere to save it.
- A checkbox has the hint **Click to toggle**. One click changes it.
- The cross on a linked record is **Unlink record**. It removes the link, not the record.
- The clip icon is **Upload files**.
- Point at a value to see the copy button.
- If the name or the description is shown only as an information icon, the icons read **Field label** and **Field description**. Point at them to read the text.

## Good to know

- The title follows the field name unless you type your own in **Title & frame**. There you also choose whether the name stands above the value or next to it.
- Some field types are calculated and cannot be edited.
- If your role may not see a field, it looks empty. Ask the owner if a value is missing.
- How dates and numbers are written is set in the field: see [field display](../database/field-display.md).
