<!-- covers:  -->
<!-- settings: components/fieldEditor/MetaSections.jsx, components/fieldEditor/DefaultValueSection.jsx, components/fieldEditor/TransitionsEditor.jsx, components/fieldEditor/AiFillSection.jsx, components/DefaultValuesPanel.jsx, components/SelectOptionsManager.jsx -->
# Rules for values

Rules keep your data correct. A field can start with a value, refuse an empty cell, accept only some dates, or be closed for some roles. You set the rules in the [field window](fields.md#the-edit-field-window).

Settings with the word **(everywhere)** work in all tables, forms and record cards. The server checks them when somebody saves in the panel, so nobody can go around them in another screen. A [data token](../administration/api-access.md) writes straight into the database, past these rules.

## Default values

A default value is written into every new record, for example the status Reserved in **Bookings**. People can change it.

![Default value Reserved of the select field Status](../../../screenshots/field-default-value.png)

Set it under **Default value** in the field window:

| Type | What you can set |
|---|---|
| Text, email, URL, phone, number, duration, long text | Type the value. |
| Boolean | **Check by default**: new records start checked. |
| Date | **No default**, **Today (current date, dynamic)** for the day on which the record is made, or **Specific date**. |
| Single select, multiple select | One or more options. **— No default —** means empty. |
| Rating | Click a sign. **Clear** removes the default. |
| Link to table | One or more records. You can set it only after the field was created. |
| File, collaborators and fields filled by the panel | No default is possible. |

### Where a default applies

| Mark | Types | Records made by |
|---|---|---|
| **All sources** | Text, number, boolean, single select, multiple select | People, imports, automations, webhooks and the API |
| **edablo only** | Email, URL, phone, date, rating, duration, long text, link | People who add a record in the panel |

- Defaults never change records that already exist.
- A value that a form or a button sets wins over the default.
- A typed value always wins.

### All defaults of a table

Click **Defaults** at the top of an open table. The window **Default values** lists all fields that can have one.

![All default values of the table Bookings](../../../screenshots/db-defaults-panel.png)

| Column | What it shows |
|---|---|
| **Field** | The name of the field |
| **Default** | The current value. A boolean shows **Checked**. |
| **Applies to** | Which records get the value: **All sources** or **edablo only** |
| Pencil **Edit field** | Opens the field window, where you change the value |

## Required, unique and range

The part **Constraints** holds three rules:

![Required and an allowed range from 1 to 5000 for the field Daily rate](../../../screenshots/field-constraints.png)

| Rule | What it does | Works for |
|---|---|---|
| **Required (everywhere)** | A form cannot be sent while this field is empty, and nobody can clear a value that is there. The default is off. | Text, long text, URL, email, phone, number, rating, date, duration, single select, multiple select, link. Not for the primary field. |
| **Unique (everywhere)** | Two records cannot have the same value. Empty cells may repeat. The default is off. | Text, long text, URL, email, phone, number |
| **Allowed range** Min and Max | Numbers below Min or above Max are refused. Leave a box empty for no limit. | Number |

Good to know:

- **Add row** in a table makes an empty row first. So a required field can be empty until somebody fills it. Use a [form](../designer/forms.md) if every record must be complete from the start.
- The rules work for new changes. Records that break a rule already stay as they are.
- **Unique** does not search for old duplicates. Find them first: sort by the field, or use **Distribution** in the [table footer](../daily/table.md#totals).
- A table with a required field does not let people clear this field with **Delete**.
- Rows with a unique field cannot be duplicated while the value would repeat. The panel says which field stops it.

## Date allowance

**Date allowance** limits which days people can pick in a date field. Example: the date of the next rental must not be in the past.

| Choice | Days that people can pick |
|---|---|
| Any date | All days. This is the default. |
| Future only | From tomorrow |
| Today and future | From today |
| Today only | Only today |
| Today and past (no future) | Up to today |
| Past only | Up to yesterday |

![A calendar in which the days before today are grey](../../../screenshots/field-date-allowance.png)

- Blocked days are grey in the calendar. A typed date that is not allowed turns red and is not saved.
- "Today" is the day in the time zone of the field. Without a zone, it is the day on the person's device.
- This rule is checked only where people pick a date in the panel. Imports, automations and the API can still write other dates.
- Old values stay, also when they break the rule.

## Roles of a field

The owner can hide a field from some roles, or let them only read it.

![The field Replacement value is hidden from the role Driver](../../../screenshots/field-roles.png)

| Setting | What it does | Default |
|---|---|---|
| **Visible to roles (everywhere)** | Other roles do not get the field at all: no column, no name, no value, also not in exports. | All roles |
| **Editable by roles (everywhere)** | Other roles see the value and cannot change it. | All roles |

Short names for the same settings, **Visible to roles** and **Editable by roles**, appear above the role menu. How the menu works: [Choose roles](../common-controls.md#choose-roles).

- The owner and every designer can always see and edit everything.
- Only the owner sees these two settings.
- A widget can hide a field from more roles. It cannot show a field that is closed here.
- See all rules about access in one place: [Permissions](../administration/permissions.md).

## Adding options and records from a picker

People often need a value that does not exist yet: a new option, or a new customer. You decide if they can add it without leaving the cell.

### New options of a select field

| Setting in **Select options** | What it does | Default |
|---|---|---|
| **Allow +New value from picker** | A person types a text that is not on the list and adds it as a new option. The panel then asks for a colour. The button **Manage options** appears too. The server checks it. The owner and designers can always add options. | Off |
| **Roles allowed to add** | Which roles may do it. The server checks it. Only the owner sets it. | All roles |

With **Manage options** in the picker, people change the list without opening the field window:

![Window that changes the options of the field Category](../../../screenshots/field-manage-options.png)

1. Open the picker and click the small icon at its search box. Its hint is **Manage options**.
2. Change names, drag options into another order, or choose an **Option colour**.
3. **Add option** adds a new line at the end of the list.
4. Click **Save**. **Cancel** or **Close** throws the changes away.

Options cannot be deleted here, because that would clear them in all records. Delete an option in the [field window](field-types.md#single-select-and-multiple-select). A list must have at least one option. **Ctrl+Z** takes the change back.

### New records of a linked table

| Setting in **Linked records** | What it does | Default |
|---|---|---|
| **Allow +New record from picker** | The picker shows **New record**. The new record is linked at once. | Off |
| **Form for new records** | The form that opens for the new record. | **— select —** |
| **+ New form** | Opens the form designer to make a form for the linked table. | |
| **Roles allowed to add** | Which roles may do it. Only the owner sets it. | All roles |

![Setting that lets people add a booking while they fill an invoice](../../../screenshots/field-new-record-from-picker.png)

Example: In **Invoices**, the field **Booking** allows new records with the form "New booking". A person types a number that does not exist, clicks **New record**, fills the form and saves. The new booking is in the invoice. See [Forms](../designer/forms.md) for the design of the **Form**.

## Picker filter

**Picker filter** limits which linked records people can choose. Example: in **Bookings**, the field **Equipment** offers only machines that need no inspection.

1. Open the link field.
2. Add conditions under **Picker filter**. They look at fields of the linked table. See [Filters](../designer/filters.md).
3. Save.

- The filter works on all pages. A widget can add its own conditions. It cannot remove these.
- It also works from the other side. When you open a machine and add a booking there, the machine must meet the conditions, otherwise the list is empty. A record that is just being created is not checked.
- A widget's own conditions only shorten the list on the screen. What must hold everywhere belongs here, in the field.
- Records that are already linked stay linked and visible, also when they no longer meet the conditions.

## Stages: allowed moves

A single select such as **Status** can work as a process. Then you decide who can move a record from which stage to which. Example: only the yard can move a booking from Reserved to Out.

You set the rules in **Edit field**, in the section **Allowed stage moves** (it appears for a single select field), or in the setup of the **Stages** element on a record card, under **Who may move it**. See [Stages](../record-card/stages.md). Only the owner can change the rules. They belong to the field, so they work everywhere in the panel: in tables, boards and forms, and also for a personal token. A [data token](../administration/api-access.md) writes straight into the database, so these rules do not stop it.

![Rules for moving between stages in the setup of the Stages element](../../../screenshots/field-stage-moves.png)

Each rule has three parts:

| Part | Choices |
|---|---|
| Who | **any role**, one role, or **Automations** |
| From | **any stage**, one stage, or **new record (create)** for the stage in which a record may be born |
| To | **— select —** until you choose a stage, **any stage**, or one stage |

- **Add a move** adds a rule. **Remove this rule** deletes it. In **Edit field** the rules are saved with **Save changes**, and **Cancel** leaves them as they were. In the setup of the **Stages** element each finished change is saved at once.
- A rule without a target stage is not saved.
- With no rules, everybody who can edit the field can choose any stage.
- With the first rule, edablo adds two more: automations may do every move, and any role may create a record in the first stage. Change or remove them if they do not fit.
- From then on, only moves on the list are accepted.
- When you remove the last rule, the process ends and every move is allowed again.
- In the picker, stages that a person cannot reach are grey. Hover one to see why.

## AI fill

AI fill writes the value of a field by itself. It reads a file or other fields of the record. Example: read the invoice number from a PDF in **Invoices**.

You need an AI key. See [AI](../administration/ai.md). Only the owner can set it up. It works for text, long text, email, URL, phone, number, date and single select fields.

![AI fill settings of a field](../../../screenshots/field-ai-fill.png)

| Setting | What it does | Default |
|---|---|---|
| **Enable AI fill for this field** | Switches it on. | Off |
| **Source** | **An attachment** reads a file of the record. **Other fields** reads values of the record. | **An attachment** |
| **Attachment field** | The file field to read. Only the first file in the cell is read. The file can have up to 25 MB. | **— Select an attachment field —** |
| **Instruction** | What to write, in your words: "The invoice number, without spaces". Optional for a file. Type `{` or click a name to insert a field. AI reads the first 4,000 characters; a note shows when yours is longer. | Empty |
| **Model** | Which AI model does the work: **Default (Sonnet)**, **Haiku (fast, cheapest)** or **Opus (best, priciest)**. A stronger model costs more. | **Default (Sonnet)** |
| **Recompute automatically when the source changes** | Writes the value again after every change of the file or the fields. | Off |

How it looks for users:

- While AI works, the cell shows "AI…".
- **Recompute with AI** in the cell starts it by hand.
- If a person already changed the value by hand, the panel asks before AI overwrites it.
- A value that AI wrote has a small AI mark. The mark goes away when a person changes the value.
- The automatic recompute writes only into empty cells and into cells that AI filled before. A value that a person typed stays.
- If it fails, the cell says "AI fill failed" and the reason.
- AI can make mistakes. Check important values. Every run uses your AI key and costs money at your AI provider.

For one window that reads many fields from one document, use [AI extract](../designer/ai-extract.md).
