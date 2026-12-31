<!-- covers:  -->
<!-- settings: components/fieldEditor/catalog.js, components/fieldEditor/optionsPanels.jsx, components/fieldEditor/ComputedPanel.jsx, components/fieldEditor/RollupJoinOptions.jsx, components/fieldEditor/rollupJoin.js, components/fieldEditor/TypePickerControl.jsx -->
# Field types

The type decides what a field can hold and how people edit it. This chapter describes every type with every option. The options stand in the [field window](fields.md#the-edit-field-window), under **Field type**.

![List of all field types](../../../screenshots/field-types-list.png)

## Choose a type

| Group | Type | Use it for | Who fills it |
|---|---|---|---|
| **Text** | [Single line text](#single-line-text) | Names, numbers such as EX-001, short notes | People |
| | [Long text](#long-text) | Descriptions, notes, formatted text | People |
| | [URL](#url) | Web addresses | People |
| | [Email](#email-and-phone-number) | Email addresses | People |
| | [Phone number](#email-and-phone-number) | Phone numbers | People |
| **Number** | [Number](#number) | Prices, quantities, percent | People |
| | [Rating](#rating) | One to ten stars | People |
| | [Duration](#duration) | Hours and minutes | People |
| | [Autonumber](#autonumber) | Running numbers | The panel |
| **Select** | [Single select](#single-select-and-multiple-select) | One choice from a list, for example a status | People |
| | [Multiple select](#single-select-and-multiple-select) | Several choices from a list | People |
| | [Boolean](#boolean) | Yes or no | People |
| **Date** | [Date](#date) | A day, with or without the time | People |
| | [Created on](#created-on-and-last-modified) | When the record was made | The panel |
| | [Last modified](#created-on-and-last-modified) | When the record was last changed | The panel |
| **Relation** | [Link to table](#link-to-table) | A connection to records of another table | People |
| | [Count](#count) | How many records are linked | The panel |
| | [Rollup](#rollup) | A sum or another result of the linked records | The panel |
| | [Lookup](#lookup) | A value of the linked records | The panel |
| **Other** | [File](#file) | Photos, PDF files, drawings | People |
| | [Collaborators](#collaborators) | People from your company | People |
| | [Created by](#created-by-and-last-modified-by) | Who made the record | The panel |
| | [Last modified by](#created-by-and-last-modified-by) | Who changed it last | The panel |
| | [UUID](#uuid) | A long code that is different for every record | The panel |
| | [Formula](#formula) | A result computed from other fields | The panel |

A field that the panel fills is read-only. People cannot type in it, and you cannot import into it.

## Single line text

Holds one line of text.

![The text types on a record card](../../../screenshots/field-values-text.png)

![Edit window of a single line text field](../../../screenshots/field-edit-text.png)

| Setting | What it does | Default |
|---|---|---|
| **Location field** | The field holds an address with a pin on the map. Cells get a map picker. See [Location](field-display.md#location-a-text-field-with-a-map). | Off |
| **Display as URL** | A web address in the field becomes a link. See [Links and buttons](field-display.md#text-link-or-button). | Off |
| Default value | Text that new records start with. | Empty |

## Long text

Holds many lines. It can hold plain text or formatted text.

![Edit window of a long text field](../../../screenshots/field-edit-long-text.png)

| Setting | What it does | Default |
|---|---|---|
| **Enable rich text formatting** | Cells and cards get the editor with headings, lists and links. | Off |
| **Display formatting as** | How formatted text is read. | **Markdown** for a new field, **Auto-detect** for an old one |
| **Location field** | Same as for single line text. | Off |
| **Checklist field** | The field holds a list of items to tick off. See [Checklist](field-display.md#checklist-a-long-text-with-items-to-tick). | Off |

The three choices of **Display formatting as** are explained under [Formatted text](field-display.md#formatted-text).

## URL

Holds a web address. Cells show it as a link. The small arrow on hover opens it in a new tab.

![Edit window of a URL field with a link text](../../../screenshots/field-edit-url.png)

| Setting | What it does | Default |
|---|---|---|
| **Link text** | A short text that people see instead of the address. See [Links and buttons](field-display.md#text-link-or-button). | Empty |

## Email and Phone number

On hover, an **Email** cell shows an icon that starts a new message, and a **Phone number** cell shows an icon that calls the number on a phone. These types have no options of their own.

![Edit window of an email field](../../../screenshots/field-edit-email.png)

![Edit window of a phone number field](../../../screenshots/field-edit-phone.png)

## Number

Holds a number, for example a price or a quantity.

![The number types in a table](../../../screenshots/field-display-numbers.png)

![Edit window of a number field](../../../screenshots/field-edit-number.png)

| Setting | What it does | Default |
|---|---|---|
| **Decimal places** | Digits after the decimal point, 0 to 10. The server refuses a number with more digits. | 0 |
| **Allow negative** | Allows numbers below zero. If it is off, a negative number is refused. | On |
| **Number format** | Signs between thousands and before decimals. See the list below. Choose **None (1000.00)** for years, codes and other numbers that are not amounts. | **Space / comma (1 000,00)** |
| **Prefix** | Text before the number, for example $. | Empty |
| **Suffix** | Text after the number, for example % or kg. | Empty |
| **Allowed range** | The smallest and the largest number. See [Rules for values](field-rules.md#required-unique-and-range). | No limit |
| **Progress bar** | Draws the number as a bar. See [Progress bar](field-display.md#progress-bar). | Normal number |

| Number format | Sign between thousands | Sign before decimals | Example |
|---|---|---|---|
| **None (1000.00)** | none | point | 1250.50 |
| **Comma / period (1,000.00)** | a comma as sign | a point as sign | 1,250.50 |
| **Period / comma (1.000,00)** | a point as sign | a comma as sign | 1.250,50 |
| **Space / period (1 000.00)** | space character | point | 1 250.50 |
| **Space / comma (1 000,00)** | space character | comma | 1 250,50 |

The format, the prefix and the suffix only change how the number looks. They are not stored in the value. A widget can use another format for its own column.

## Rating

Holds a number of stars, for example how good a machine is.

![Edit window of a rating field](../../../screenshots/field-edit-rating.png)

| Setting | What it does | Default |
|---|---|---|
| **Maximum rating** | The number of signs, 1 to 10. | 5 |
| **Icon style** | Opens **Rating icon**, where you choose the sign and its colour. The table behind the window shows it before you save. | Star |

Click a sign to set the value. Click the same sign again to clear it.

## Duration

Holds a length of time, for example working hours. Type it as hours and minutes, such as 2:30.

![Edit window of a duration field](../../../screenshots/field-edit-duration.png)

| Duration format | Example |
|---|---|
| h:mm | 26:30 (default) |
| h:mm:ss | 26:30:15 |
| h:mm:ss.s, h:mm:ss.ss, h:mm:ss.sss | With one, two or three digits after the seconds |
| d h | 1d 2h |
| d h:mm | 1d 2:30 |
| d h:mm:ss | 1d 2:30:15 |

Set it with **Duration format**. Choose a format with seconds only if you need seconds: a shorter format rounds what you type.

## Autonumber

Gives every record the next number: 1, 2, 3. Nobody can change it. A number of a deleted record is not used again. There are no options.

![Edit window of an autonumber field](../../../screenshots/field-edit-autonumber.png)

For numbers such as R-0001, add a formula that puts text and the number together. See [Formulas](formulas.md).

## Single select and Multiple select

People choose from a list of options. Each option has a colour. **Single select** keeps one option, **Multiple select** keeps several.

![The select types on a record card](../../../screenshots/field-values-choices.png)

![Edit window of a single select field](../../../screenshots/field-edit-single-select.png)

![Edit window of a multiple select field](../../../screenshots/field-edit-multiple-select.png)

![Options of the field Status with the colour palette open](../../../screenshots/field-select-options.png)

| Control in **Options** | What it does |
|---|---|
| Dotted handle | Drag an option up or down. Boards, groups and lists use this order. |
| **Option colour** | Opens 20 colours: a light and a darker tone of blue, cyan, green, yellow, orange, red, brown, purple, pink and grey. |
| Name | Type a new name. Records that use the option keep it and show the new name. |
| **Remove option** | Deletes the option. It disappears from all records that use it. When records use it, saving first asks and shows how many. The history of each of these records then shows the old value. |
| **Add option** | Adds an option at the end. |
| **Sort options A → Z**, **Sort options Z → A** | Puts the options in alphabetical order once. New options are not sorted by themselves. |

| Setting | What it does | Default |
|---|---|---|
| **Allow +New value from picker** | People can add an option while they fill a record. See [Adding options](field-rules.md#adding-options-and-records-from-a-picker). | Off |
| **Sort values alphabetically** | Multiple select only. Shows the chosen values in alphabetical order, not in the order of choosing. | Off |

## Boolean

Yes or no, shown as a checkbox.

![Edit window of a boolean field](../../../screenshots/field-edit-boolean.png)

| Setting | What it does | Default |
|---|---|---|
| **Checkbox style** | Opens **Checkbox icon**, where you choose the sign and its colour. It applies everywhere in the panel. | Check mark |
| **Check by default** | New records start checked. | Off |

## Date

Holds a day, with or without the time.

![The date types on a record card](../../../screenshots/field-values-dates.png)

![Edit window of a date field with the time](../../../screenshots/field-edit-date.png)

| Setting | What it does | Default |
|---|---|---|
| **Date format** | The order of day, month and year: **European (25/04/2025)**, **US (04/25/2025)** or **ISO (2025-04-25)**. | European |
| **Include time** | Adds the time to the day. | Off |
| **24 hour**, **12 hour** | The way to write the time. Shown only with **Include time**. | 24 hour |
| **Timezone** | The zone in which times are shown and entered. Shown only with **Include time**. See [Time zones](field-display.md#time-zones). | Server default |
| **Show timezone label in cell** | Writes the short name of the zone after the time. | Off |
| **Date allowance** | Which days people may pick. See [Date allowance](field-rules.md#date-allowance). | Any date |

## Created on and Last modified

**Created on** holds the moment when the record was made. **Last modified** holds the moment of the last change. The panel fills them, also for old records. Both have the options **Date format**, **Include time**, **Timezone** and **Show timezone label in cell** of the [date type](#date).

![Edit window of a created on field](../../../screenshots/field-edit-created-on.png)

![Edit window of a last modified field](../../../screenshots/field-edit-last-modified.png)

## Link to table

Connects records of two tables. At Northfield Rentals, every record in **Bookings** links to one record in **Customers** and to one record in **Equipment**.

![Linked records and the values taken from them](../../../screenshots/field-values-links.png)

![Edit window of a link field](../../../screenshots/field-edit-link.png)

| Setting | What it does | Default |
|---|---|---|
| **Linked table** | The table that you connect. edablo adds a matching link field in that table by itself. | None |
| **Allow linking to multiple records** | If it is off, a record can link to only one record. Switching it off in a filled field keeps only the first link of each record. The window shows how many records this touches. It cannot be undone. | On |
| **Limit rows to view** | Offers only the records of one view of the linked table. These are the views of the data engine under edablo, not the saved views in **Databases**. In most cases a picker filter is the better choice. | **— all rows (no limit) —** |
| **Allow +New record from picker** | People can add a record of the linked table while they choose. See [Adding records](field-rules.md#adding-options-and-records-from-a-picker). | Off |
| Picker filter | Offers only records that meet conditions. See [Picker filter](field-rules.md#picker-filter). | No conditions |
| **Display field** | Which field of the linked record people see. See [Name of a linked record](field-display.md#name-of-a-linked-record). | **— Primary field (default) —** |
| **Sort values alphabetically** | Shows the linked names in alphabetical order. | Off |

A table can link to itself. At Northfield Rentals, an attachment such as a bucket can link to its main machine in **Equipment**. Such a link can also show the table as a [tree](../views/tree.md).

## Count

Counts the linked records. Example: the number of bookings of a customer.

![Edit window of a count field](../../../screenshots/field-edit-count.png)

| Setting | What it does |
|---|---|
| **Through link field** | The link whose records are counted. |
| **Filter records (optional)** | Counts only records that meet conditions, for example bookings with the status Reserved. See [Filter linked records](#filter-linked-records). |
| Number options | **Number format**, **Prefix** and **Suffix**, as for a [number](#number). |

## Rollup

Computes one result from the linked records. Example: the sum of the days of all linked bookings.

![Edit window of a rollup field](../../../screenshots/field-edit-rollup.png)

![Rollup of the days of linked bookings with a filter condition](../../../screenshots/field-rollup-options.png)

| Setting | What it does |
|---|---|
| **Through link field** | The link that leads to the records. |
| **Field to** **roll up** | The field in the linked table that is used for the result. |
| **Aggregation** | The kind of result. See the list below. The panel offers only what fits the field. |
| **Separator** | Only for **Join text**: what stands between the values: **Comma**, **Semicolon**, **Space**, **New line**, or **Custom** for your own text in the field **Custom separator**. |
| **Sort by (optional)** | Only for **Join text**: the order of the values. See [Join text in order](#join-text-in-order). |
| **+ Custom aggregation formula** | Write your own formula instead of a ready one. |
| **Filter records (optional)** | Uses only records that meet conditions. See [Filter linked records](#filter-linked-records). |
| Number or date options | The look of the result, as for a [number](#number) or a [date](#date). |

| Aggregation | Result |
|---|---|
| **Sum** | All values added up |
| **Average** | The mean value |
| **Min** | The smallest value, or the earliest date |
| **Max** | The largest value, or the latest date |
| **Count** | The number of values |
| **All checked (every)** | Yes, if all linked records are checked |
| **Any checked (any)** | Yes, if at least one is checked |
| **Join text** | All values as one text, for example the descriptions of all linked invoices |

### Join text in order

By default the values stand in the order in which the linked table keeps its records. To choose the order yourself:

1. Set **Aggregation** to **Join text**.
2. In **Sort by (optional)** pick a field of the linked table, for example the invoice date.
3. Click the direction next to the field to turn it round, for example from earliest to latest.
4. To settle ties, add another field, up to five. Drag the rows to change which one decides first. The bin, **Remove sort field**, takes one away.
5. Save.

![Join text with a comma, sorted by the start date](../../../screenshots/field-rollup-join.png)

- The text follows the order by itself when somebody changes a value or a sort field.
- Records with an empty sort field come last, in both directions.
- A single select is sorted by the names of its options, from A to Z.
- You cannot join or sort by a multiple select, a link, a file, people, or a lookup with several values.
- People who may not see a sort field do not see the rollup either, unless you give the rollup its own list of roles. See [Roles of a field](field-rules.md#roles-of-a-field).

If **Sort by** is grey, the database server cannot keep an order yet. The reason stands below the field. Joining without an order works all the same. On your own server, the administrator can switch it on: see "Baserow fixes" in the installation guide.

### Custom aggregation formula

Write a formula in which the word `values` means the list of values from the linked records. Click a ready piece to insert it: sum, avg, min, max, count or join(values, ', ').

- **AI assist** writes the formula for you. Describe the result in plain words and click **Generate**.
- **Use preset instead** returns to the list of ready results.

Example: `join(values, ', ')` writes all values in one cell.

## Lookup

Shows a value from the linked records, for example the city of the customer in a booking. When the customer record changes, the lookup changes too.

![Edit window of a lookup field](../../../screenshots/field-edit-lookup.png)

| Setting | What it does |
|---|---|
| **Through link field** | The link that leads to the records. |
| **Field to** **look up** | The field in the linked table whose value you want to see. |
| **Filter records (optional)** | Uses only records that meet conditions. |
| **Sort values alphabetically** | Shows several values in alphabetical order. Off by default. |
| Number or date options | The look of the values. |

A link to several records gives several values. A lookup is read-only. To change the value, open the linked record.

## Filter linked records

Count, rollup and lookup can skip some of the linked records. Example: **Open bookings** of a customer counts only bookings whose status is not Returned.

1. Open **Filter records (optional)**.
2. Add one or more conditions on fields of the linked table. See [Filters](../designer/filters.md).
3. Save.

Behind the scenes such a field becomes a formula. You still edit it in this window. If somebody deletes a field that the filter or the order uses, the window warns you. Repair the setting and save again.

## File

Holds files: photos, PDF files, drawings, tables. See [Files](../daily/files.md).

![A file field on a record card](../../../screenshots/field-values-files.png)

![Edit window of a file field](../../../screenshots/field-edit-file.png)

| Setting | What it does | Default |
|---|---|---|
| **Max files** | The largest number of files in one cell, 1 to 99. | Empty, no limit |
| **Max size per file (MB)** | The largest size of one file, in whole MB. It cannot be above the limit of the server, which the window names. | Empty, the server limit |
| **Max total size (MB)** | The largest size of all files of one cell together. It cannot be smaller than the size per file. | Empty, no limit |
| **Sort values alphabetically** | Shows the files in the order of their names. | Off |

The limits apply when a file is added, on the server too. The panel names a file that is too large before it uploads it; other files chosen with it are still added. When there are more files than **Max files** allows, the first ones go in and the panel says how many there would be. A record that already holds more keeps its files, and you can open and remove them.

## Collaborators

Holds people from your company, for example the driver of a delivery. People choose from the list of users. A person deleted in **Users** is no longer offered, but stays in the records where they already stand.

![Calculated and system fields on a record card](../../../screenshots/field-values-system.png)

![Edit window of a collaborators field](../../../screenshots/field-edit-collaborators.png)

| Setting | What it does | Default |
|---|---|---|
| **Notify user when added to a record** | The person gets a message when somebody puts them in this field. | On |

## Created by and Last modified by

**Created by** shows who made the record. **Last modified by** shows who changed it last. The panel fills them. There are no options.

![Edit window of a created by field](../../../screenshots/field-edit-created-by.png)

![Edit window of a last modified by field](../../../screenshots/field-edit-last-modified-by.png)

## UUID

Gives every record a long code that exists only once, for example for links with another system. Nobody can change it. There are no options.

![Edit window of a UUID field](../../../screenshots/field-edit-uuid.png)

## Formula

Computes a value from other fields of the record. The [formula editor](formulas.md) has its own chapter.

![Edit window of a formula field](../../../screenshots/field-edit-formula.png)

When the result is known, more options appear: the [number options](#number) for a number, the [date options](#date) for a date, and [Display as select](field-display.md#formula-shown-as-a-select) for a text. For a new formula they appear after the first save.

## Good to know

- You can [change the type](fields.md#change-the-type-of-a-field) later. Read the notice before you save.
- Every simple type can have a default value. Some defaults work for **All sources** of records, some for **edablo only**. See [Default values](field-rules.md#default-values).
- A widget can hide a field or show it in another way. It cannot change its type.
