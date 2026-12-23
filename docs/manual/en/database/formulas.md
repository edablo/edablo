<!-- covers:  -->
<!-- settings: components/FormulaEditor.jsx, components/fieldEditor/FormulaPanel.jsx -->
# Formulas

A formula computes a value from other fields of the same record. edablo computes it again whenever one of these fields changes. Examples: the price of a rental, the days until a service, a full address in one line.

## Write a formula

![Formula editor with a live preview](../../../screenshots/field-formula-editor.png)

1. Add a field of the type **Formula**, or open an existing one.
2. Type the formula in the box **Formula**.
3. Look at the preview under the box. It shows the result for a real record.
4. Save. The database checks the formula. If it is wrong, you see a red message and nothing is saved.

Example: `field('Price') * 1.19` adds 19 % tax to the price.

### Help while you type

| Control | What it does |
|---|---|
| **Insert field** | Opens the list of fields. The shortcut is **Ctrl+Space** (**Insert a field reference (Ctrl+Space)**). |
| **Show formulas** | Opens the list of all functions with an explanation (**Browse every Baserow formula function**). You can search in it. A click inserts the function. |
| Suggestions | Appear while you type a name. Choose with the arrow keys, accept with **Enter** or **Tab**, close with **Esc**. |
| **example row (auto)** | Chooses the record for the preview. The default is the first record. Choose another one to test special cases. |
| Preview | Shows the result, "(blank)" for an empty result, or the error. "preview unavailable" means that this formula cannot be tried here, for example because it reads a lookup or a rollup. You can still save it, and the field computes normally. |

In [automations](../administration/automations.md) the same editor has **Insert variable** (**Insert a variable (Ctrl+Space)**) in place of the list of fields. There you can use values of the event that started the rule.

The functions come in these groups: **Fields & references**, **Text**, **Number**, **Logic**, **Date & time**, **Lookups & arrays** and **Buttons & links**.

## Help from AI

These buttons need an AI key. See [AI](../administration/ai.md).

![AI writes and explains a formula](../../../screenshots/field-formula-ai.png)

| Button | What it does |
|---|---|
| **AI assist** | Opens a box. Write what you want, for example "Days between pick-up and return, at least 1". |
| **Generate formula** | Writes the formula. **Ctrl+Enter** does the same. If the box already has a formula, AI changes it. |
| **Explain** | Explains the formula in plain words (**Ask AI to explain what this formula does**). |
| **Undo AI change** | Returns your formula (**Restore the formula from before this AI change**). |

Always check the preview before you save.

## Rules of writing

- A field stands in `field('Name')`. The name must be exact, with the same capital letters. If you rename the field later, edablo corrects the formula.
- Text stands in single quotes: `'Late'`.
- Numbers use a point: `0.23`.
- Signs: `+`, `-`, `*`, `/`, and `=`, `!=`, `>`, `<`, `>=`, `<=` to compare.
- `+` also joins texts. Change a number to text first: `'R-' + totext(field('Number'))`.
- Both results of `if` must be of the same kind: two texts, or two numbers.

## All functions

### Text functions

| Function | Result | Example |
|---|---|---|
| `concat(a, b, ...)` | Joins texts | `concat(field('City'), ', ', field('Street'))` |
| `length(text)` | Number of characters | `length(field('Note'))` |
| `trim(text)` | Text without spaces at the ends | `trim(field('Name'))` |
| `upper(text)`, `lower(text)` | Capital or small letters | `upper(field('Code'))` |
| `left(text, n)`, `right(text, n)` | First or last n characters | `left(field('Code'), 3)` |
| `contains(text, part)` | Yes, if the part is in the text | `contains(field('Note'), 'urgent')` |
| `search(text, part)` | Position of the part in the text. 0 if it is not there. | `search(field('Code'), '-')` |
| `split_part(text, sign, n)` | The n-th part between the signs. The first part is 1. | `split_part(field('Code'), '-', 2)` |
| `totext(value)` | Any value as text | `totext(field('Days'))` |
| `regex_replace(text, pattern, new)` | Replaces all places that match a pattern | `regex_replace(field('Phone'), '[^0-9]', '')` |

There are no functions with the names FIND, MID or SUBSTRING. Use `search`, `split_part`, `left` and `right`.

### Number functions

| Function | Result | Example |
|---|---|---|
| `tonumber(text)` | Text as a number | `tonumber(field('Weight text'))` |
| `round(number, places)` | Rounded number | `round(field('Total') * 1.2, 2)` |
| `abs(number)` | Number without the minus | `abs(field('Balance'))` |
| `greatest(a, b, ...)` | The largest of the numbers | `greatest(field('Days'), 1)` |

### Logic functions

| Function | Result | Example |
|---|---|---|
| `if(condition, yes, no)` | One of two values | `if(field('Paid'), 'Paid', 'Open')` |
| `and(a, b)`, `or(a, b)` | Two conditions together. They take exactly two. For three, write `and(a, and(b, c))`. | `and(field('Out'), field('Late'))` |
| `not(condition)` | The opposite | `not(field('Paid'))` |
| `isblank(value)` | Yes, if the value is empty | `isblank(field('Return date'))` |
| `when_empty(value, other)` | The other value, if the first is empty. Both must be of the same kind. | `when_empty(field('Discount'), 0)` |

### Date functions

| Function | Result | Example |
|---|---|---|
| `today()`, `now()` | The day, or the day with the time. They are updated about every 10 minutes. | `today()` |
| `date_diff(unit, start, end)` | Days, weeks, months or years between two dates. The unit is `'day'`, `'week'`, `'month'` or `'year'`. | `date_diff('day', field('Start'), field('End'))` |
| `datetime_format(date, format)` | Date as text. `'D'` gives the day of the week, where Sunday is 1. | `datetime_format(field('Start'), 'YYYY-MM')` |
| `todate(text, format)` | Text as a date | `todate(field('Text date'), 'YYYY-MM-DD')` |
| `year(date)`, `month(date)`, `day(date)` | One part as a number | `month(field('Start'))` |

### Functions for linked records

| Function | Result | Example |
|---|---|---|
| `field('Link')` | The names of the linked records | `field('Machines')` |
| `lookup('Link', 'Field')` | The values of one field of the linked records | `lookup('Payments', 'Amount')` |
| `join(values, sign)` | All values in one text | `join(lookup('Machines', 'Number'), ', ')` |
| `sum`, `avg`, `count` | Sum, mean value or number of the values | `sum(lookup('Payments', 'Amount'))` |
| `any`, `every` | Yes, if one value or all values are yes | `every(lookup('Machines', 'Checked'))` |
| `filter(values, condition)` | Only values that meet the condition. Put it inside `sum`, `count`, `avg` or `join`. | `sum(filter(lookup('Payments', 'Amount'), lookup('Payments', 'Confirmed')))` |

Often a [rollup](field-types.md#rollup) or a [lookup](field-types.md#lookup) does the same without writing a formula.

### Buttons and links

| Function | Result | Example |
|---|---|---|
| `button(address, text)` | A button in the cell | `button('https://maps.example.com/?q=' + field('City'), 'Map')` |
| `link(address)` | A link | `link('mailto:' + field('Email'))` |

How they look and how to run a button in the background: [Text, link or button](field-display.md#text-link-or-button).

## Examples for an equipment rental

| You want | Formula |
|---|---|
| Days of a rental, at least one | `greatest(date_diff('day', field('Start'), field('End')), 1)` |
| Number such as R-0042 | `'R-' + right('0000' + totext(field('No')), 4)` |
| Late or on time | `if(and(field('End') < today(), isblank(field('Returned on'))), 'Late', 'On time')` |
| Open amount | `field('Total') - field('Paid')` |

Show "Late" and "On time" in colour with [Display as select](field-display.md#formula-shown-as-a-select).

## Good to know

- A formula field is read-only. Nobody can type a value over it.
- A formula reads only its own record and linked records. It cannot read a table without a link.
- If you delete a field that a formula uses, the formula shows an error and the table gets a red dot. Bring the field back, or correct the formula. See [Dependencies](editor-tools.md#dependencies-of-a-table).
- For results that depend on hours or on events, use an [automation](../administration/automations.md). `now()` is not exact to the minute.
