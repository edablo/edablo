<!-- covers:  -->
<!-- settings: components/widgetConfig/UserFiltersTab.jsx, components/widgetConfig/DateRangeDropCfg.jsx, components/widgetConfig/ChoiceDropCfg.jsx, components/UserFilterBar.jsx -->
# User filters

User filters are the tabs and drop-down lists above a widget. People click them to narrow the records. You decide which ones exist.

The designer sets them on the **User Filters** tab of the setup window. What a person chooses is added to the [designer filter](filters.md). It never shows more than the designer filter allows.

![User filters in the setup window and above the table Bookings](../../../screenshots/setup-user-filters.png)

## Which kind to use

| Kind | Best for | Example |
|---|---|---|
| Filter tab | A few ready views that people switch between all day | All, Active, Overdue |
| Filter dropdown | One field with many values | Customer, Category |
| Choice list | Several ready filters in one drop-down list, when tabs would need too much space | Paid, Not paid, Partly paid |
| Date dropdown that covers a period | Records that last from one day to another | Which machines are out on this day |

## Filter tabs

1. **Filter tabs** is on from the start. If somebody switched it off, switch it on.
2. Click **Add tab**. A tab with the name "New tab" appears, and its settings are open.
3. Add conditions, as in any [filter](filters.md).
4. Type the name directly in the row.

Each tab has these controls:

| Control | What it does | Default |
|---|---|---|
| Grip | Drag to change the order of the tabs. | |
| Icon | Adds an icon before the name. **Remove icon** takes it away again. | No icon |
| Name | The text on the tab. | New tab |
| **Visible to roles** | Only people with these roles see the tab. The records are still reachable under All, so this keeps the row short. It does not protect data. | All roles |
| **Set default** | Makes this the tab that opens first. The button then reads **Default**. The hints are **Set as default tab** and **Default tab (shown first for new visitors)**, which mark the choice. | All |
| Eye | Hides the tab without deleting it. The hint reads **Visible (click to hide)** or **Hidden (click to show)**, depending on the state. | Visible |
| Bin | Deletes the tab and its conditions. | |

The tab **All** is always there. It has no conditions. You can rename it, give it an icon, move it and make it the default. You cannot delete or hide it.

### Counts on tabs

| Setting | What it does | Default |
|---|---|---|
| **Show counts on tabs** | Each tab shows how many records it holds, with the current dropdowns and search included. The table opens first; the numbers follow a moment later. They are refreshed at most about every 45 seconds. | Off |
| **Hide tabs with 0** | Tabs without records disappear. The open tab and All always stay. It needs the counts. | Off |

Counts work in the Table and Tree views. In other views the switches are grey.

## Filter dropdowns

1. **Filter dropdowns** is on from the start. If somebody switched it off, switch it on.
2. Click **Add dropdown** and choose a field. You can search the fields. A field can have one dropdown. Hidden columns and lookups work too.
3. Choose the operator and, if you want, a value that is set from the start.

Each dropdown has these controls:

| Control | What it does | Default |
|---|---|---|
| Grip | Drag to change the order. | |
| Icon and label | What people see on the dropdown. **Remove icon** takes the icon away. | Name of the field |
| Operator | How the choice is compared, for example **has any of**. All operators are in [Filters](filters.md#operators-by-field-type). | Depends on the field |
| **Default value** | The value that is set when somebody opens the page for the first time. The row then shows a count such as "2 def". A checkbox field offers **Any** (no filter), **Checked** and **Unchecked**, which set the starting state. | Nothing |
| Funnel, **Show options filter** | Only for link fields. Opens the part where you limit which records the list offers. Click **Set filter** and add conditions. The filter of the field itself still applies. | All records |
| **Visible to roles** | Only these roles see the dropdown. | All roles |
| Eye | Hides the dropdown. The hint then reads **Hidden for everyone — its filter and default value do not apply (click to show)**, because a hidden dropdown does nothing. | Visible |
| Bin | Deletes the dropdown. | |

A dropdown that a role cannot see does not filter for that role, and its default value does not count. These people see more records, not fewer. To limit records for a role, use [row visibility](../administration/roles.md#row-visibility).

If a field is deleted, its dropdown disappears.

### A day inside a period

A dropdown for a date field can check if a day lies between two dates. Use it for rentals or absences: pick a day and see everything that is going on that day.

Open the dropdown. The part "Covers a period (one picked day)" has these settings. It is offered for date fields, with or without time, and for formulas that give a date.

| Setting | What it does | Default |
|---|---|---|
| Ends at (**End date field**) | The field with the last day. The field of the dropdown is the first day. A record matches when start, picked day and end are in this order. A record that starts or ends on the picked day matches too. | **— not a period (plain date filter) —**, which compares the date field as usual |
| **Workdays only (a Saturday or Sunday shows nothing)** | When a person picks a day of the weekend, the list is empty. | Off |

### Choice list

A choice list puts several ready filters in one dropdown. It works like tabs, but needs less space.

1. Click **Add dropdown** and choose **Choice list (named filters)**. The hint says **Named options, each one a filter (like tabs)**, and that is what you get.
2. A new list has the name **Choice** and two options: **All**, which shows everything, and "New option".
3. Open an option and add its conditions.

| Control | What it does |
|---|---|
| Name | The text of the option. |
| Count next to the name | Shows how many conditions the option has, or "no filter (all rows)". |
| **Set default** | Makes the option the one that is chosen from the start. The button then reads **Default**. The hints are **Set as default option** and **Default option**, which mark the choice. |
| **Move up** | Moves the option one place up. |
| **Remove option** | Deletes the option. The default one is locked: **The default option cannot be removed**, so choose another default first. |
| **Add option** | Adds one more option at the end. |
| **Remove icon**, **Visible to roles** | Work as in other dropdowns: the icon of the list, and who sees it. |
| Eye | Hides the whole list. The hints are **Visible (click to hide)** and **Hidden for everyone — its filter and default value do not apply (click to show)**, the same as above. |

Exactly one option is chosen at any time.

## Remember selection

**Remember selection** brings people back to what they chose last time: the tab, the dropdowns and the search text. It is on by default.

- The choice is stored in the browser of that person. On another computer they start with the defaults.
- The defaults apply until a person chooses something.
- Switched off, every visit starts with the defaults. Choose this for a shared screen.

## Filters that people save themselves

People can save their own set of filters under a name. You allow it with the switch **Save own filters** on the [Interactions](interactions.md#viewer-toolbar) tab. It is off by default. The list that opens from a tile does not have this switch.

![Typing a name for an own set of filters above the bookings](../../../screenshots/daily-save-own-filter.png)

1. Choose tabs, dropdowns or a filter.
2. Click the bookmark icon, **Save these filters as mine**, next to the tabs.
3. Type a name and press **Enter**. **Esc** or a click outside cancels.

The set holds everything that filters the rows at that moment: the tab, the values of the dropdowns and the conditions of the **Filter** button. The search text is not part of it. Choosing the set puts the dropdowns back to the saved values.

The saved set appears as an extra tab next to yours. It is stored with the account, so it is there on every computer. Other people do not see it.

## What people see

- When there are tabs and dropdowns, the dropdowns stand in their own row above the tabs.
- Everything is combined with AND: the designer filter, the tab, the dropdowns, the search and the filter button.
- The filter button for free conditions is a separate switch, **Filter**, on the [Interactions](interactions.md) tab.

## Good to know

- Tabs and dropdowns filter on the server, so they also work for long tables.
- The export and the PDF contain what the person sees after filtering.
- In [record layouts](record-layouts.md), linked lists can have user filters too.
