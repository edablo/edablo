<!-- covers:  -->
# What edablo adds to Baserow

edablo is built on [Baserow](https://baserow.io), an open-source database. Your tables, fields, links and formulas are Baserow tables, fields, links and formulas, and most of what a field can do is the work of the Baserow team. Thank you for it.

On top of that, edablo adds settings that help in daily work. This page lists them, and says what Baserow has for the same need.

We read Baserow's documentation and release notes on 22 December 2026, and checked the versions 2.4.1 (part of our package for your own server) and 2.4.3. "Not described" means that we did not find it in Baserow's documentation or field settings on that day. Baserow grows quickly. If something here is out of date, write to contact@edablo.com.

## Results from linked records

| In edablo | In Baserow |
|---|---|
| **Conditions for a rollup, count or lookup.** Add up only unpaid invoices: click the conditions together in the field window. See [Filter linked records](field-types.md#filter-linked-records). | Possible with a formula that you write, such as `sum(filter(...))`. [1] |
| **Join text** as a choice in a rollup, with a separator. See [Rollup](field-types.md#rollup). | Possible with a formula: `join(lookup(...), ', ')`. [1] |
| **The order of the joined text**, by up to five fields. See [Join text in order](field-types.md#join-text-in-order). On your own server it needs the "Baserow fixes" of the installation guide. | Not described. |

![Join text with a comma, sorted by the start date](../../../screenshots/field-rollup-join.png)

## How a value looks

| In edablo | In Baserow |
|---|---|
| **Progress bar** for a number, with your maximum and colours. See [Progress bar](field-display.md#progress-bar). | Not described. |
| **Location**: an address with a pin on a map, also for map and route widgets. See [Location and maps](../daily/location.md). | Not described. |
| **A formula as a coloured label**, such as Paid in green. See [Formula shown as a select](field-display.md#formula-shown-as-a-select). | Not described. Colours for whole rows are part of the paid plans. [2] |
| **A short text instead of a web address.** See [Link text](field-display.md#link-text). | A formula with `link()` or `button()` can show a text of your own. [1] |
| **Checklist** with a count, such as 3/5. See [Checklist](field-display.md#checklist-a-long-text-with-items-to-tick). | Long text can hold a list of check boxes. A count is not described. [3] |
| **Signs and colours of a checkbox.** See [Signs of a checkbox and a rating](field-display.md#signs-of-a-checkbox-and-a-rating). | For a rating: yes. For a checkbox: not described. [4] |
| **Another name for a linked record** than its first field. See [Name of a linked record](field-display.md#name-of-a-linked-record). | Not described. |

## Rules for values

| In edablo | In Baserow |
|---|---|
| **Date allowance**: for example only today and later. See [Date allowance](field-rules.md#date-allowance). | Not described. |
| **Range** of a number. See [Required, unique and range](field-rules.md#required-unique-and-range). | Named as "under development". [5] |
| **Required** in all tables, forms and record cards of the panel. | Yes, in forms. [6] |
| **Unique**, also for phone numbers. | Yes, for many field types, and kept by the database itself. This holds for every way of writing. [5] |
| **Allowed moves**: who may change a stage, from where to where. See [Stages](field-rules.md#stages-allowed-moves). | Not described. |
| **New options and new records from a picker**, with the roles that may add them and a form of your choice. See [Adding options and records](field-rules.md#adding-options-and-records-from-a-picker). | Yes, both can be added from the picker. Roles for it are not described. [7] |
| **Roles of a field**: who sees it and who edits it. See [Roles of a field](field-rules.md#roles-of-a-field). | Who edits it: in the Advanced and Enterprise plans. Hiding a field is a setting of a view. [8] |

![A calendar in which the days before today are grey](../../../screenshots/field-date-allowance.png)

## Help from AI

These need your own AI key. Your AI provider charges for the use.

| In edablo | In Baserow |
|---|---|
| **AI fill** for an ordinary text, number, date or single select field, from a file or from other fields. It marks its values. See [AI fill](field-rules.md#ai-fill). | A field type of its own, the AI prompt field, from the Premium plan on. It reads files too. [9] |
| **AI writes a formula** from your words. See [Help from AI](formulas.md#help-from-ai). | Yes, from the Premium plan on. [10] |
| **AI changes or repairs the formula** that is already there. | Not described. |
| **AI explains a formula** in plain words. | Not described. |
| **Preview** of a formula with a record of your choice, before you save. See [Write a formula](formulas.md#write-a-formula). | Not described. |

## What comes from Baserow

These work so well in edablo because Baserow brings them:

- all [field types](field-types.md), and links between tables
- the formula language, with `link()` and `button()`
- number formats with prefix and suffix, date formats and time zones, duration formats
- long text with formatting, and small pictures of files
- the check for unique values in the database
- live updates, when several people work in one table

Baserow also has things of its own that edablo does not show, such as its application builder. Its button field works in edablo, see [Button field of Baserow](field-display.md#button-field-of-baserow).

## Sources

All read on 22 December 2026.

1. [Understanding formulas](https://baserow.io/user-docs/understanding-formulas), [Rollup field](https://baserow.io/user-docs/rollup-field), [Lookup field](https://baserow.io/user-docs/lookup-field), [Count field](https://baserow.io/user-docs/count-field)
2. [Row colouring](https://baserow.io/user-docs/row-coloring)
3. [Long text field](https://baserow.io/user-docs/long-text-field)
4. [Rating field](https://baserow.io/user-docs/rating-field), [Boolean field](https://baserow.io/user-docs/boolean-field)
5. [Field value constraints](https://baserow.io/user-docs/field-value-constraints)
6. [Baserow field overview](https://baserow.io/user-docs/baserow-field-overview), [Forms](https://baserow.io/user-docs/guide-to-creating-forms-in-baserow)
7. [Single select field](https://baserow.io/user-docs/single-select-field), [Link to table field](https://baserow.io/user-docs/link-to-table-field)
8. [Field-level permissions](https://baserow.io/user-docs/field-level-permissions)
9. [AI field](https://baserow.io/user-docs/ai-field)
10. [Generate formulas with AI](https://baserow.io/user-docs/generate-formulas-with-baserow-ai)

Also read: [Number field](https://baserow.io/user-docs/number-field), [Date field](https://baserow.io/user-docs/date-and-time-fields), [File field](https://baserow.io/user-docs/file-field), [Duration field](https://baserow.io/user-docs/duration-field), [URL field](https://baserow.io/user-docs/url-field), [Time zones](https://baserow.io/user-docs/working-with-timezones), [Formula field](https://baserow.io/user-docs/formula-field-overview), [Button field](https://baserow.io/user-docs/button-field), [Release notes of 2.4](https://baserow.io/blog/baserow-2-4-release-notes).
