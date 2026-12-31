<!-- covers:  -->
<!-- settings: components/FilterControl/ConditionRow.jsx, components/FilterControl/FilterGroup.jsx, components/FilterControl/LinkedRecordPicker.jsx, components/FilterControl/index.jsx, components/FilterControl/utils.js, components/SingleConditionRow.jsx -->
# Filters

A filter decides which records a widget shows. The designer sets it on the **Filters** tab of the setup window. People who use the page cannot see it or switch it off.

Use a designer filter for what the widget is about, for example "Bookings that are not returned". If people should choose for themselves, add [user filters](user-filters.md).

![Filter editor with two conditions and a group](../../../screenshots/setup-filters.png)

## Add a filter

1. Open the setup window of the widget and go to **Filters**.
2. Click **Add condition** to add one rule.
3. Pick a field, then an operator, then a value.
4. Add more conditions if you need them. The widget changes at once.

You do not save. The filter is kept in the draft until you [publish](publishing.md).

## The editor

| Control | What it does |
|---|---|
| **Add condition** | Adds a rule at the end of the list or of the group. |
| **Add group** | Adds a box with its own conditions. Only the top level has it: a group cannot contain another group. |
| **Delete group** | Deletes the box and every condition in it. |
| **Remove condition** | Deletes one rule. |
| **Copy** | Copies the whole filter to the clipboard. |
| **Paste** | Puts a copied filter here, in place of the current one. Use it to give two widgets the same filter. |
| **Clear all filters** | Deletes every condition. The icon appears when there is at least one. |
| Grip at the start of a row | Drag a condition to a new place or into a group. Groups can be moved too. Phones do not show the grip. |

A condition with a missing part, for example without a value, is ignored. It does not hide any record.

### AND and OR

The first row starts with **Where**. The next rows start with **AND** or **OR**. Click the word to switch it. The switch applies to the whole list or the whole group, so one list never mixes AND and OR.

- **AND**: a record must match every condition.
- **OR**: a record must match at least one condition.

To mix them, use a group. Example: Status has none of Returned, Cancelled **AND** ( Transport is Delivery **OR** Days is higher than 7 ).

### Describe a filter in words

The box "Describe a filter in your own words..." turns a sentence into conditions. Type, for example, "rentals from this month that are not paid" and press **Enter**. The result can replace your conditions or add to them, so write "add" when you want to keep the old ones. Read the conditions before you use them. **Esc** empties the box.

The box needs AI to be set up in the workspace. It is missing in small filters, such as the picker filter of a link field or the condition of a button.

## Operators by field type

The list of operators depends on the type of the field.

### Text

For single line text, long text, email, URL and phone number. Capital letters do not matter.

| Operator | Which records match |
|---|---|
| **is** | The text is the same as the value. |
| **is not** | The text is different, or the field is empty. |
| **contains** | The value stands somewhere in the text. |
| **doesn't contain** | The value does not stand in the text. |
| **contains word** | The value stands in the text as a whole word. "pump" finds "water pump" and not "pumping". |
| **doesn't contain word** | The whole word is not in the text. |
| **starts with** | The text begins with the value. |
| **length is lower than** | The text has fewer characters than the number. |
| **is empty** | The field has no text. |
| **is not empty** | The field has any text. |

Signs such as `%`, `_`, `*`, `(` and `?` have no special meaning. "50%" finds exactly the text 50%.

### Numbers

For number, duration, autonumber, count, and formulas or rollups that give a number.

| Operator | Which records match |
|---|---|
| **is** | The number is equal to the value. |
| **is not** | The number is different. |
| **higher than** | The number is bigger than the value. |
| **higher than or equal** | The number is bigger than the value or the same. |
| **lower than** | The number is smaller than the value. |
| **lower than or equal** | The number is smaller than the value or the same. |
| **contains**, **doesn't contain** | Looks at the digits. "15" is found in 1500 and in 2150. |
| **starts with** | The digits begin with the value. |
| **is even and whole** | The number is whole and can be divided by 2. There is no value to fill in. |
| **is empty**, **is not empty** | The field has no number, or has one. Autonumber is never empty, so it does not have them. |

A rating has only **is**, **is not** and the four comparisons.

### Dates

For date, created on, last modified, and formulas that give a date.

| Operator | Which records match |
|---|---|
| **is** | The date is the chosen day, or lies in the chosen period. |
| **is not** | The date is another day, or lies outside the period. |
| **is before** | The date is earlier than the day, or earlier than the first day of the period. |
| **is on or before** | The date is the day or earlier. For a period: up to its last day. |
| **is after** | The date is later than the day, or later than the last day of the period. |
| **is on or after** | The date is the day or later. For a period: from its first day. |
| **is within** | The date lies between today and the chosen moment. See [below](#is-within). |
| **day of month is** | The day number is the value, from 1 to 31. Use it for monthly invoices. |
| **contains**, **doesn't contain** | Looks at the date as text, for example 2026-07. |
| **is empty**, **is not empty** | The field has no date, or has one. |

### Checkbox

| Operator | Which records match |
|---|---|
| **is** | The box is in the chosen state: **checked** means a tick, **not checked** means no tick. A new condition starts with **checked**. |
| **is empty**, **is not empty** | The box has no tick, or has one. |

### Single select

| Operator | Which records match |
|---|---|
| **is** | The chosen option is exactly this one. |
| **is not** | Another option is chosen, or none. |
| **has any of** | The option is one of those that you tick. Use it for several statuses. |
| **has none of** | The option is not one of those that you tick. |
| **contains**, **doesn't contain** | Looks at the name of the option as text. |
| **contains word**, **doesn't contain word** | Looks for a whole word in the name of the option. |
| **starts with** | The name of the option begins with the value. |
| **is empty**, **is not empty** | No option is chosen, or one is. |

Formula text that is displayed as a select has the same operators. The first four compare the option that you see. The text operators compare the raw result of the formula.

### Multiple select and links

A multiple select holds several options. A link field holds several records. Both use these operators.

| Operator | Which records match | Field holds A and B, you pick A |
|---|---|---|
| **has any of** | At least one of your picks is there. | Match |
| **has all of** | All your picks are there. Others may be there too. | Match |
| **has none of** | None of your picks is there. An empty field matches. | No match |
| **is exactly** | Your picks are there and nothing else. | No match |
| **is not exactly** | The content differs from your picks. | Match |
| **has only** | Everything in the field is one of your picks. | No match |
| **count is** | The number of items equals the value. | 2 matches |
| **count more than** | There are more items than the value. | 1 matches |
| **count fewer than** | There are fewer items than the value. | 3 matches |
| **count at least** | There are as many items as the value, or more. | 2 matches |
| **count at most** | There are as many items as the value, or fewer. | 2 matches |
| **contains**, **doesn't contain** | Looks at the names as text. | |
| **contains word**, **doesn't contain word** | Looks for a whole word in the option names. Only for multiple select. | |
| **is empty**, **is not empty** | There is no item, or at least one. | |

For links, the small **i** next to the operator opens **Operator examples**: a list that shows with the letters A, B and C what each operator finds. It has one line each for **has any of**, **has all of**, **has none of**, **is exactly**, **is not exactly** and **has only**. The last lines group the rest: **contains / doesn't contain** look at text inside a linked name, **count is / more than / fewer than / at least / at most** count the linked records, and **is empty / is not empty** check if there is any link.

### Lookup

A lookup can show several values, one for each linked record. The operators check each value on its own. A record matches when at least one value fits. The operators that start with "doesn't have" match when no value fits.

| Operator | What it looks for among the values |
|---|---|
| **has value equal**, **doesn't have value equal** | A value that is the same as yours. |
| **has value contains**, **doesn't have value contains** | A value with your text in it. |
| **has value contains word**, **doesn't have value contains word** | A value with your whole word in it. |
| **has value length is lower than** | A value with fewer characters than the number. |
| **has value higher than**, **doesn't have value higher than** | A number bigger than yours. |
| **has value higher or equal**, **doesn't have value higher or equal** | A number bigger than yours or the same. |
| **has value lower than**, **doesn't have value lower than** | A number smaller than yours. |
| **has value lower or equal**, **doesn't have value lower or equal** | A number smaller than yours or the same. |
| **has date**, **doesn't have date** | A date on the chosen day or in the chosen period. |
| **has date before**, **doesn't have date before** | A date earlier than the chosen one. |
| **has date on or before**, **doesn't have date on or before** | A date on the chosen day or earlier. |
| **has date after**, **doesn't have date after** | A date later than the chosen one. |
| **has date on or after**, **doesn't have date on or after** | A date on the chosen day or later. |
| **has date within**, **doesn't have date within** | A date between today and the chosen moment. |
| **has any of**, **has none of** | One of the options that you tick. |
| **has empty value**, **doesn't have empty value** | A linked record whose looked-up field is empty. |
| **is empty**, **is not empty** | The lookup shows nothing at all, or shows something. |

When the looked-up field is a select, you pick options from a list, and only the operators for options, for text and for empty values are offered.

### File

| Operator | Which records match |
|---|---|
| **filename contains** | One of the files has the text in its name. |
| **has file type** | There is a file of the kind **image**, **document**, **video** or **audio**. A new condition starts with **image**. |
| **files lower than** | There are fewer files than the number. |
| **is empty**, **is not empty** | There is no file, or at least one. |

### People

| Field | Operators | What they match |
|---|---|---|
| Collaborators | **has**, **doesn't have**, **is exactly**, **is empty**, **is not empty** | The person is in the field, is not in it, is the only one in it, or the field has nobody or somebody. |
| Created by, last modified by | **is**, **is not** | The person is the one who made the record or changed it last, or is somebody else. |
| Password | **is empty**, **is not empty** | Only checks if a password is stored. The password itself cannot be used. |
| UUID | **is**, **is not** | Compares the whole identifier. |

## Date values

A relative date moves with the calendar. A filter "is today" is right every day, and you never have to change it. A new date condition starts with **today**. Hover over the value to see the real dates.

| Value | Which day or period |
|---|---|
| **today**, **yesterday**, **tomorrow** | One day, counted from now. |
| **last week**, **this week**, **next week** | A whole week, from Monday to Sunday. |
| **last month**, **this month**, **next month** | A whole calendar month. |
| **last year**, **this year**, **next year** | A whole calendar year. |
| **one week ago (that day)**, **one month ago (that day)**, **one year ago (that day)** | One single day, that far back. |
| **days ago**, **weeks ago**, **months ago**, **years ago** | One single day in the past. You type the number, 1 or more. |
| **days from now**, **weeks from now**, **months from now**, **years from now** | One single day in the future. You type the number, 1 or more. |
| **exact date** | The day that you pick in the calendar. Until you pick a day, the condition is ignored. |

### is within

With **is within**, a moment becomes a span:

- "is within 7 days from now" means from today up to the day 7 days from now.
- "is within 30 days ago" means from the day 30 days ago up to today.
- "is within this month" means the whole month, the same as "is this month".

## The current user

A filter can compare a field with the person who looks at the page. One widget then shows everybody their own records.

- **Text field**: click the person icon next to the value. It inserts the current user. You can use the name or the email address. Click **Stop matching the current user** to type a normal text again.
- **Collaborators, created by, last modified by**: the current user stands first in the list of people.

| Choice | What it stands for |
|---|---|
| Current user | The display name of the person, or the email address when the account has no name. |
| Current user (email) | The address that the person signs in with. |
| Current user (name only) | The display name. Nothing, when the account has no name. |

The safest choice is an email field in your table and the email of the current user, because two people can have the same name.

On a link to the People table, the current user is the record of that person. A table, a stat tile, a chart and a pivot with the same filter count the same records. For a person who has no record in the People table, this condition is ignored.

The negative conditions (**has none of**, **doesn't contain**) with the current user show the records of everybody else, and the records where the link is empty. **is exactly** and **has only** with the current user show the records where that person is alone: a record shared with somebody else is left out, and so is one with an empty link. The window that picks a linked record follows the same conditions.

A filter with the current user is a convenience. To keep rows secret from people, use [row visibility](../administration/roles.md#row-visibility).

## Linked records as a value

When you filter by a link field, click **Link record**. A search window opens. Pick one or more records. **Unlink record** takes one out again.

Some filters belong to a record that is open, for example the filter of a linked list on a record card. They can take their value from that record. A small switch chooses the source:

| Choice | What it does | Example |
|---|---|---|
| **value** | You pick fixed records. | Category has any of Earthmoving |
| **from field** | Takes the records from a link field of the open record. Choose it under **Select field...** Only fields that link to the same table are offered. If there is none, you read **No matching field**. | Show only machines of the category that this rental asks for |
| **this record** | Uses the open record itself. Offered when the link field points to the table of the open record. | Show other service jobs of this machine |

With **from field**, the field can be empty. A second control decides what happens then:

- **if empty: skip** leaves the condition out, so more records are shown. This is the default.
- **if empty: strict** shows no records until the field is filled in.

A widget on a page, such as a chart, has no open record. There the switch offers only **value**. A condition that was saved with **from field** anyway, for example by the API, is still shown, with the warning **No source record here, so this condition is ignored and the data is not filtered by it.** Change it to **value**.

## Variables in automations

In an [automation](../administration/automations.md), the value can also be a **variable**, such as a field of the record that started it. Switch from **value** to **variable** and choose it. If the step that gave the value was deleted, you see **(unknown variable)**. Choose another one, because the old one has nothing to give.

## Simple conditions

Some settings use one short condition instead of the full editor, for example a default value of a user filter. They have one field, one operator and one value. A list starts with **— select —** until you choose. A checkbox field offers **checked** and **not checked** as the value.

## When a field is deleted

If a field or an option that a filter uses is deleted, the row turns yellow. It shows the last known name and what is wrong.

- Click **Re-point** to open the row again and choose another field or value.
- Click **Remove condition** to delete the rule.

## Filters that can do less

| Place | What is different |
|---|---|
| Rollup and count fields with a filter | No conditions on lookup, file, collaborators or password. Linked records are compared by name. Multiple select has no "all", "only", "exactly" or count. Dates have no "contains". The editor lists this under "Matching limitations". |
| Conditions that show or hide a button, a widget or a section | Only: is, is not, contains, the four number comparisons, any of, none of, checkbox, empty. |
| Conditions of a form field | The same, without date comparisons. |

When you paste a filter into such a place, conditions that it cannot use are left out. A message tells you how many.

## Good to know

- The filter runs on the server, before anything else. A record that does not match is not in the widget, not in its totals, not in the export and not in the PDF.
- You can filter by a field that is not shown as a column.
- A widget with several views has one common filter, which works in every view. See [Views](views.md).
- A section can also have a filter. It is added to the filters of its widgets. See [Sections](sections.md).
- A list that opens from a number or a chart shows the inherited filters, but people cannot change them. What they add can only narrow the list.
- What people choose in [user filters](user-filters.md) is always added on top.
