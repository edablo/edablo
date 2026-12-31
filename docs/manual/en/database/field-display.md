<!-- covers:  -->
<!-- settings: components/fieldEditor/MetaSections.jsx, components/fieldEditor/optionsPanels.jsx -->
# How fields are displayed

The same value can look different: an address can be plain text, a link or a button, and a number can be a bar. This chapter shows all these choices and where you find them.

Most of them are in the [field window](fields.md#the-edit-field-window). They apply everywhere: in tables, cards, record cards and PDF files.

## Overview

| You have | You can show it as | Where |
|---|---|---|
| A text with a web address | Plain text, link, link with a short text | [Text, link or button](#text-link-or-button) |
| A URL field | Link, link with a short text | [Text, link or button](#text-link-or-button) |
| A formula that makes an address | Link, button, button that works in the background | [Text, link or button](#text-link-or-button) |
| A number | Number, bar, bar with number | [Progress bar](#progress-bar) |
| A text with an address of a place | Plain text, location with a map | [Location](#location-a-text-field-with-a-map) |
| A long text | Plain text, formatted text | [Formatted text](#formatted-text) |
| A long text with steps to do | Checklist | [Checklist](#checklist-a-long-text-with-items-to-tick) |
| A formula with a text result | Text, coloured label | [Formula shown as a select](#formula-shown-as-a-select) |
| A link to a record | Primary field or another field | [Name of a linked record](#name-of-a-linked-record) |
| A checkbox or a rating | Other signs and colours | [Signs of a checkbox and a rating](#signs-of-a-checkbox-and-a-rating) |
| Files | List or thumbnails | [Files](#files) |

## Display label

**Display label** under **Panel display** is another name for the field in the panel. People see the label, while formulas and the API keep the real name. Leave it empty to show the field name. A widget or a record layout can have its own label, which wins over this one.

## Text, link or button

A depot at Northfield Rentals has a page with the manual on the web. These are all the ways to show it:

![The same address as text, link, link with a text and button](../../../screenshots/field-display-link-variants.png)

| Look | How to get it |
|---|---|
| Plain text | A **Single line text** field with **Display as URL** switched off. This is the default. |
| Link that shows the address | A **URL** field, or a **Single line text** field with **Display as URL** switched on. |
| Link with a short text, for example "Open manual" | One of the two above with **Link text** filled in. |
| Link made by a formula | A **Formula** whose result starts with http:// or https://. It becomes a link by itself. **Link text** works here too. |
| Button | A **Formula** with the function `button`. |
| Button that does something in the background | The same formula with **Run in background (no new tab)** switched on. |

How to open it: in a table, hover the cell and click the small arrow. A click on the text of an editable cell opens the editor. A button opens its address with one click. Both use a new tab.

### Display as URL

For a **Single line text** field. Values that start with http:// or https:// become links. All other values stay plain text. Use it when a field holds sometimes an address and sometimes a remark.

### Link text

For **URL** fields, formulas and text fields with **Display as URL**. Type a short text, for example **Open manual**. All cells show this text instead of the long address. Hover it to see the address. Leave it empty to show the address.

### Button from a formula

1. Add a field of the type **Formula**.
2. Write the function `button` with the address and the text of the button:

   `button('https://maps.example.com/?q=' + field('Address'), 'Open map')`

3. Save. Every row now shows a button.

The address can contain values of the record, as in the example. The button opens in a new tab.

### Run in background

A formula button has one more part in the field window, **Button behaviour**.

| **Run in background (no new tab)** | What a click does |
|---|---|
| Off (default) | Opens the address in a new tab. |
| On | The server calls the address. No tab opens. A message says if it worked. |

Use it to start something in another system. For safety the server calls only https addresses on the list of allowed hosts. The person who runs your server keeps this list. Any other address is refused.

For buttons that change records, run AI or make documents, use [Buttons](../designer/buttons.md) instead.

## Button field of Baserow

Baserow has a field type of its own called Button. Its actions run in Baserow: for example it creates or updates a row, calls an address or opens a page. You add the field and its actions in Baserow. edablo shows the button in tables and on record cards and runs it.

- It needs Baserow 2.4 or newer on the server. The package for your own server brings it.
- The press counts as done by the person who pressed, so the history of the record names them.
- A button is grey when it has no actions in Baserow, or when the person may not change this record.
- An action can take longer than a minute. Then you read that it is still running, and it goes on without you.
- The field has no value. You cannot sort, filter or group by it, and it is not on forms.
- If the button should open a page and the browser stops it, allow pop-ups for your panel.

This is another thing than a **Formula** with the function `button`, which only opens or calls an address. Those formulas work as before.

## Progress bar

A number can be drawn as a bar, for example how full the fuel tank is, or how much of a rental is paid.

![The same percent as a number, a bar and a bar with the number](../../../screenshots/field-display-numbers.png)

![Scale and colours of a progress bar in the field window](../../../screenshots/field-display-progress.png)

In the field window, part **Progress bar**, you set the scale and the colours:

| Setting | What it does | Default |
|---|---|---|
| Max (= 100%) | The number at which the bar is full. | 100 |
| Start colour | The colour of an empty bar. | Red |
| End colour | The colour of a full bar. Between them the colour changes step by step. | Green |

Then you choose for each column if it shows the bar. Open the menu of the column in a widget and set **Show as** to the value, the bar, or the bar with the value. See [Columns](../designer/columns.md).

It works for numbers and for formulas, rollups, lookups and counts with a number as the result.

## Location: a text field with a map

An address can be a plain line of text or a real place with a pin.

| | Plain line | Location field |
|---|---|---|
| How to get it | A normal **Single line text** or **Long text** field | The same field with **Location field** switched on |
| What people do in a cell | They type the text. | A window opens with an address search and a map. They pick the place. |
| What the cell shows | The text | The text with a pin, or without a pin if no point is set |
| Works on maps and routes | No | Yes, in the [map](../widgets/map.md) and the [route map](../views/route-map.md) |

![The same address as plain text and as a location](../../../screenshots/field-display-addresses.png)

![Window that opens for a location field](../../../screenshots/field-display-location.png)

1. Open the field and switch on **Location field**.
2. Save. Texts that are already in the field stay as they are. They are addresses without a pin.
3. Open such a cell and pick the place to add the pin.

How people use the window: [Location and maps](../daily/location.md). If you switch the setting off, the values stay, but people see a plain text.

## Checklist: a long text with items to tick

A **Long text** field can hold a list of small steps, for example what to check before a delivery.

1. Open the field and switch on **Checklist field**. Rich text formatting and **Location field** switch off, because a cell holds one kind of value.
2. Save.
3. Open a record or click a cell and add the items.

| Place | What people see |
|---|---|
| Table, single line on a card | How many items are done, for example 3/5, and a small bar |
| Record, form | The whole list. People with the right to edit tick, add, rename, delete and reorder items. |
| PDF and export | One line for each item, with ☑ or ☐ |

A text that is already in the field stays as it is, with the note "This text is not a checklist". **Turn lines into items** makes one item from each line. If you switch the setting off, the values stay, but people see the stored text with its signs.

Good to know:

- Items are not records. They have no person, date or file of their own. For such tasks, use a separate table and a [link](field-types.md#link-to-table).
- Filters, sorting and formulas see the stored text, not the single items. "Is empty" works.
- The list is saved as a whole. If two people change the same list in the same second, the later change stays.

How people use the list: [Checklists](../daily/records.md#checklists).

## Formatted text

A **Long text** field can hold headings, lists, bold text and links. Switch on **Enable rich text formatting**, then choose **Display formatting as**:

| Choice | Use it when | What people see |
|---|---|---|
| **Markdown** | People write in edablo. This is the choice for new fields. Signs such as `**bold**` or `# Title` become formatting. | Formatted text |
| **HTML** | Texts come from another system, for example a web shop, with tags such as `<b>`. | Formatted text. Unsafe parts are removed. |
| **Auto-detect** | The field has both kinds. edablo looks at each value. Fields that existed before this setting use it. | Formatted text |

Without **Enable rich text formatting**, the text appears exactly as typed, with all signs.

![Formatted text in a record](../../../screenshots/field-display-richtext.png)

The editor with its buttons is described in [Working with records](../daily/records.md#formatted-text).

## Formula shown as a select

A formula often gives a text such as "Paid" or "Open". **Display as select** shows such a result as a coloured label, as in a select field.

![Formula result shown as coloured labels](../../../screenshots/field-display-formula-labels.png)

![Options of Display as select in the field window](../../../screenshots/field-display-formula-select.png)

1. Open the formula field and save it once, so that edablo knows the result is a text.
2. Go to the part **Display as select**. There is no switch: it works as soon as it has one option.
3. Click **Add option**. Type the exact text of the result and choose a colour with **Option colour**.
4. Repeat it for every result. **Remove option** deletes a line.
5. Under **If the output matches no option**, choose what happens with other results:

| Choice | What people see |
|---|---|
| **— show the raw text —** | The text without a colour. This is the default. |
| One of your options | This option, whatever the text is. |

Only the look changes. For filters, sorting, groups and formulas the result is still a text. The labels appear in tables, record cards, board cards and PDF files.

## Number formats

**Decimal places**, **Number format**, **Prefix** and **Suffix** set how a number looks. All choices are listed under [Number](field-types.md#number). The same settings exist for formulas, rollups, lookups and counts with a number as the result. A column of a widget can use other settings.

## Date formats

**Date format** offers European, US and ISO. **Include time** adds the time in 24 hour or 12 hour style. See [Date](field-types.md#date). A column of a widget can use another format, without changing the field.

### Time zones

A date with time is stored as one moment. The zone decides which hour people see.

| **Timezone** | What people see |
|---|---|
| **— server default —** | The zone set on the server. This is the default. |
| A chosen zone, for example Europe/London | Always the time of this zone, wherever the person is. |

- The small text **(optional — overrides server default)** reminds you that you can leave it empty.
- **Clear (use server default)** removes your choice.
- **Show timezone label in cell** writes the short name of the zone next to the time. Switch it on when people work in different countries.
- Changing the zone does not change the stored moment. Only the shown hour changes.

## Duration format

The formats from h:mm to d h:mm:ss are listed under [Duration](field-types.md#duration).

## Name of a linked record

A link shows the primary field of the linked record. With **Display field** you show another field, for example the customer name instead of the customer number.

- **— Primary field (default) —** is the normal choice.
- The list offers only fields that read as text.

## Signs of a checkbox and a rating

**Checkbox style** and **Icon style** open a list of signs and colours. A checkbox "Insured" can be a green shield, a rating can be red hearts. For "paid" there are money signs: a wallet, a dollar in a circle, a banknote and coins. The table behind the window shows the choice at once. It becomes final when you save.

## Files

A file field shows thumbnails or a list of names. You set this for each column of a widget. See [Columns](../designer/columns.md).

## Order of several values

**Sort values alphabetically** exists for multiple select, links, lookups and files. It is off by default, so values stand in the order in which people added them. It changes only the look.
