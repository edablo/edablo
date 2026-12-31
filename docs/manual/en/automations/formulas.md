<!-- covers:  -->
<!-- settings: components/automations/AutomationFormulaEditor.jsx, components/automations/VariablePicker.jsx, components/automations/conditionTree.js -->
# Formulas in automations

A formula calculates a value while the automation runs. You use it to take values from earlier steps, to build texts and to write conditions. Switch a value from Text to Formula to write one. The owner and designers can do it.

**These formulas are not the same as the formulas of a formula field.** `field('Name')` does not work here. For formula fields see [Formulas in tables](../database/formulas.md).

## Insert a value

1. Switch the value to Formula.
2. Click **Variables** next to the box.
3. Click a value. It is inserted where the cursor stands.

![Picking a value from the trigger row](../../../screenshots/auto-formula-variables.png)

| Part of **Variables** | What is there |
|---|---|
| **Data** | The fields of the trigger row and the results of earlier steps. In a loop also the current item. Only steps before this one are listed. |
| **Functions** | All functions with a short help |
| **Operators** | Ready pieces for comparing and calculating |

The number of a step in **Variables** is the number shown on its card. The trigger has no number.

A picked value looks like `get('previous_node.12.field_34')`, and a value of the trigger row like `get('previous_node.12.0.field_34')`. Do not change these numbers by hand.

**A value of the trigger row is the value of the first row.** When many rows change at once, for example by pasting, bulk edit or a button on many records, only the first one is read. To handle every row, use [Iterate on items](actions.md#iterate-on-items). This is also the safe choice for changes that come one after another: an automation starts at most 10 times in 5 seconds, unfinished runs count too, and what comes above that is not handled. After several such refusals in a row the automation is switched off.

If an older automation has the trigger values without the `0`, they come out empty. Open it in the editor and publish it again: the editor adds the `0` by itself.

### Choice fields and links

A picked value of a choice field has an ending. The ending makes it a text.

| Field | How the picked value ends | What it gives |
|---|---|---|
| Single select | `.value` | The name of the option, for example `Returned` |
| Multiple select, Link to table, Lookup | `.*.value` | All names, joined with commas, for example `Urgent,Paid` |

A lookup that shows a choice field of another table is an exception: it keeps technical data. Use **contains** with the name of the option there.

Without the ending you get technical data, and a comparison with the name of an option is never true. An empty field gives an empty text.

To check for one option of a Multiple select, put commas around both sides: `contains(concat(',', get('… .*.value'), ','), ',Urgent,')`. The condition builder of a [Router](actions.md#router) does it for you with **has any of**.

If an older automation has a condition on a choice field that never fits, open it in the editor and publish it again. The editor adds the ending by itself.

### Operators

| Operator | What it does |
|---|---|
| **= (equal)** | Checks if both sides are the same |
| **not_equal(a, b)** | Checks if they are different |
| **> (greater than)**, **>= (greater or equal)** | Compares two numbers or dates |
| **< (less than)**, **<= (less or equal)** | Compares the other way round |
| **and(a, b)**, **or(a, b)** | Joins two conditions |
| **if(cond, then, else)** | Chooses one of two values |
| **+ (add)**, **- (subtract)** | Plus and minus |
| **\* (multiply)**, **/ (divide)** | Times and divided by |
| **concat(a, b, …)** | Joins values into one text |
| **concat(x, '') — as text** | Turns a value into text, so that you can compare it with text |
| **add(x, 0) — as number** | Turns text into a number |

## Let AI write it

If AI is [switched on](../administration/ai.md), click **Ask AI**, describe what you need and click **Generate** to fill the box. Example: "Customer name in capitals and the booking number". Read the formula before you save.

## Examples

`…` stands for a value you pick with Variables.

| You want | Formula |
|---|---|
| A subject line | `concat('Your booking ', get('…'), ' is ready')` |
| A condition on a status (Single select) | `equal(get('… .value'), 'Returned')` |
| Two conditions | `and(equal(get('… .value'), 'Open'), greater_than(get('…'), 100))` |
| Today as text | `datetime_format(now(), 'DD.MM.YYYY')` |
| A text for an empty field | `if(is_empty(get('…')), 'no phone', get('…'))` |

## All functions

### Reading

| Function | What it gives | Example |
|---|---|---|
| `get('previous_node.<node>.field_<id>')` | Takes a value from an earlier step. For the trigger row there is a `0` before `field`. Insert it with Variables, do not type it. |  |

### Conditions

| Function | What it gives | Example |
|---|---|---|
| `equal(a, b)` | True when both are the same. You can also write `a = b`. | `equal(1, 1)` gives true |
| `not_equal(a, b)` | True when they differ. There is no sign `<>` here. |  |
| `greater_than(a, b)` | a is larger than b. Also `a > b`. |  |
| `greater_than_or_equal(a, b)` | a is larger or the same. Also `a >= b`. |  |
| `less_than(a, b)` | a is smaller than b. Also `a < b`. |  |
| `less_than_or_equal(a, b)` | a is smaller or the same. Also `a <= b`. |  |
| `and(a, b)` | True when both are true. It takes exactly two. For three write one inside the other. | `and(a, and(b, c))` |
| `or(a, b)` | True when one is true. It takes exactly two. | `or(a, or(b, c))` |
| `if(condition, when_true, when_false)` | Gives the second value when the condition is true, otherwise the third. Both are always calculated, so it does not protect from an error. For "not" write `if(c, false, true)`. |  |
| `is_empty(x)` | True for no value and for empty text. 0 is not empty. |  |

### Text

| Function | What it gives | Example |
|---|---|---|
| `concat(a, b, ...)` | Joins values into one text. `concat(x, '')` turns any value into text. | `concat('Booking ', 12)` gives Booking 12 |
| `upper(text)` | All letters large |  |
| `lower(text)` | All letters small |  |
| `capitalize(text)` | First letter large |  |
| `length(text)` | Number of characters |  |
| `contains(text, search)` | True when the second text occurs in the first. Large and small letters count, so put `lower()` around both. |  |
| `replace(text, search, replacement)` | Replaces each occurrence of a text | `replace('a-b', '-', ' ')` gives a b |
| `split(text, separator)` | Cuts a text into a list. Take one part with `at()`. |  |
| `join(list, separator)` | Makes one text from a list |  |
| `reverse(text)` | Turns the text around |  |
| `strip(text)` | Removes spaces at both ends |  |

### Numbers

| Function | What it gives | Example |
|---|---|---|
| `add(a, b)` | Sum. Also `a + b`. `add(x, 0)` turns text into a number. Empty or other text stops the run. Also moves a moment forward: start from `now()`, not from `today()`. |  |
| `minus(a, b)` | Difference. Also `a - b`. Also takes a duration away from a date. | `minus(now(), to_duration('1d'))` is yesterday |
| `multiply(a, b)` | Product. Also `a * b`. |  |
| `divide(a, b)` | Quotient. Also `a / b`. |  |
| `round(x, places)` | Rounds to this many decimals | `round(2.345, 2)` |
| `abs(x)` | The number without a minus |  |
| `is_even(x)` | True for an even number |  |
| `is_odd(x)` | True for an odd number |  |
| `number_format(x, ...)` | Writes a number as formatted text |  |

### Dates and time

| Function | What it gives | Example |
|---|---|---|
| `today()` | The date of today |  |
| `now()` | Date and time now |  |
| `datetime_format(datetime, 'YYYY-MM-DD')` | Writes a date as text | `datetime_format(now(), 'DD.MM.YYYY')` |
| `to_datetime(text[, format])` | Reads a date from text. The format is optional. | `to_datetime('2027-03-01')` |
| `to_duration('1d')` | A length of time, for calculating with dates | `to_duration('1d')` is one day |
| `duration_format(duration, ...)` | Writes a duration as text |  |
| `year(d)` | The year as a number |  |
| `month(d)` | The month as a number: 8, not 08 |  |
| `day(d)` | The day of the month |  |
| `hour(d)` | The hour |  |
| `minute(d)` | The minute |  |
| `second(d)` | The second |  |

### Lists

| Function | What it gives | Example |
|---|---|---|
| `at(list, index)` | One element of a list, by its position. A position after the end stops the run. |  |
| `to_array(x)` | Makes a list from one value |  |
| `range(n)` | A list of numbers |  |
| `sum(list)` | Total of a list of numbers |  |
| `avg(list)` | Average of a list of numbers |  |

### Other

| Function | What it gives | Example |
|---|---|---|
| `get_property(object, 'key')` | One value from structured data, for example from a web request | `get_property(x, 'email')` |
| `to_json(x)` | Writes a value as JSON text |  |
| `from_json(text)` | Reads JSON text |  |
| `encode_uri(text)` | Makes a whole web address safe |  |
| `encode_uri_component(text)` | Makes one part of a web address safe, for example a name with spaces |  |
| `generate_uuid()` | A new unique code |  |
| `random_int(min, max)` | A random whole number between the two |  |
| `random_float(min, max)` | A random decimal number between the two |  |
| `random_bool()` | True or false by chance |  |
| `null()` | No value. A required field stays required. |  |

## Rules and common mistakes

- Text stands in single quotes: `'Returned'`.
- An apostrophe inside such a text needs a backslash before it: `'It\'s ready'`. Double quotes work too: `"It's ready"`. In a field set to **Text** you type it as it is.
- Compare like with like. If one side may be a number, turn both into text with `concat(x, '')`.
- An empty number stops the run in a calculation. Check it first with a [Router](actions.md#router), because `if()` calculates both sides.
- In a loop the fields of the current item are taken by their name. If you rename the field, repair the formula.
- When you save, the panel checks the names of the functions. An unknown one is refused, and the message says which.
