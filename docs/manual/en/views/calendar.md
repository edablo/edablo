<!-- covers: view:calendar -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/CalendarDisplayCfg.jsx, components/widgetConfig/viewDisplayCfgs/CalendarSpecialDaysCfg.jsx, widgets/Calendar/CalendarChip.jsx, widgets/Calendar/MonthGrid.jsx, widgets/Calendar/index.jsx, widgets/Calendar/useCalendarWrites.js -->
# Calendar
A calendar places records on days, using a date field. People can change the scale, open records and move events to another day.

![A month calendar of service orders, public holidays in red](../../../screenshots/view-calendar.png)

## When to use it
- Records have a date: visits, inspections, deliveries, deadlines.
- People plan by day, week or month.

## Add it
1. In **Add widget**, pick **Calendar**. See [the designer](../designer.md).
2. Choose the table under **Data Source**, for example Service work.
3. On the **Display** tab, set **Date field**. The calendar stays empty until you do.
4. Set **Event label**, so each event shows more than its date.

## Display settings
![The Display tab of a calendar](../../../screenshots/setup-calendar-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Date field** | The day each record stands on. A date, a date with time, the creation or last change date, or a formula that gives a date. Required. | not set |
| **End date field** | Makes an event last several days. **(none)** keeps every event on one day. An end before the start is treated as one day. | **(none)** |
| **Event label** | The field shown as the text of the event. Without it, or if it is empty in a record, the event reads "(untitled)". | **(none)** |
| **Label image** | A small picture on the event: an attachment, a looked-up attachment or a web address of a picture. **Left** or **Right** sets its side. **Remove** takes the picture away. | **(none)** |
| **Row height** | How many events a day shows before "+N more": **S**, **M** or **L**. **Auto** lets the week grow to show all events. | **M** |
| **Event size** | The text size of events, from **XS** to **XL**. | **M** |
| **Default view** | The scale the calendar opens in. See the next table. | **Month** |
| **Viewers can switch the view** | Shows the scale menu to everybody. When it is off, only the default view is available. | on |
| **Weekends** | **Show** draws Saturday and Sunday as full columns. **Collapse** makes them narrow. **Hide** removes them. Available for scales that show whole weeks. | **Show** |
| **Viewers can change weekend display** | Adds a weekend menu to the toolbar. | on |

| Scale | What you see |
|---|---|
| **Day** and **3 day** | One or three columns, starting from the chosen day. |
| **Week** and **2 week** | Whole weeks. A week starts on Monday. |
| **Month** | All weeks that touch the month. |
| **Custom days** | 1 to 6 days. The number box is next to it. The start value is 3. |
| **Custom weeks** | 1 to 12 weeks. The start value is 3. |

### Special days
Mark days from another table, such as public holidays or days when the depot is closed.

![Special days taken from a table of holidays, shaded in the calendar](../../../screenshots/setup-calendar-special-days.png)

| Setting | What it does | Default |
|---|---|---|
| **Special days** > **Table** | The table that holds the days. Pick **(none)** to switch the function off. | **(none)** |
| **Date field** | The day to mark. Required for this group. | not set |
| **End date field** | The last day, when one record covers several days. | **(none)** |
| **Label field** | The text shown on the marked day. | **(none)** |
| **Colour** | The colour of the marked day. Pick one from the palette. | a palette colour |
| **On these days** | **Show only** marks the day and changes nothing else. **Block drops** also refuses events dragged there ("Day off — pick another day") and hides the add buttons of that day. | **Show only** |

**Block drops** works only in this calendar. People can still type such a date in a table or on a record card. For an event of several days, only its first and last day are checked. A person who may not read the table of special days does not see the marks.

## Other tabs
- **Sort**: the order of events inside one day. See [grouping and sorting](../designer/grouping-sorting.md).
- **User Filters**: tabs and dropdowns above the calendar. See [user filters](../designer/user-filters.md).
- **Colours**: the colour of events, by a condition or by a single select field. See [colours](../designer/colors.md).
- **Interactions**: who may open, add, move, copy and delete. See [interactions](../designer/interactions.md). The calendar has **Open record on event click** (on), **Drag events to another day** (on), **Add row**, **Create record**, **Duplicating rows** and **Deleting rows**.
- The shared tabs are described in [data widget](data-widget.md).

## On the page
![The calendar toolbar with the menu of scales open](../../../screenshots/daily-calendar-toolbar.png)

- The arrows go to the previous or next period. **Today** returns to the current day.
- Click the period name to open **Jump to date**, a small calendar.
- The scale menu changes the view. For **Custom days** type the number in the **Days** box, and for **Custom weeks** in the **Weeks** box.
- The plus sign on a day adds a row with that date: **Add a row on this day**. The form sign opens a form with the date filled in: **Create a record on this day**. Values from the current filters are filled in too.
- Click "+N more" to open **Show all events**, a list of everything on that day.
- Drag an event to another day. Its time of day and its length stay the same.
- With an end date, drag the edges of an event. The left edge is **Change the start date** and the right edge is **Change the end date**.
- Right-click an event for **Open record**, **Duplicate** and **Delete**. You see only what the designer turned on, and **Open record** needs a record layout. If nothing is on, no menu opens. **Delete** asks first. Press **Cancel** to keep the record. After deleting, you can still undo: the step is called **Delete event** in the undo history in the top bar.

## Good to know
- The calendar loads only the records of the days on screen. There is no limit on how many records the table has.
- Changes made by other people appear without a reload.
- Each person's chosen scale and weekend display are remembered in their browser. When you change **Default view** or **Weekends** in the setup, the calendar on the page switches to it at once.
- A calendar whose date comes from a linked record is read-only. A date from a formula cannot be changed by dragging either: the event goes back to its day.
- On a phone or tablet, hold a finger on an event of several days for half a second to move it. An event of one day cannot be dragged with a finger: a tap opens it.
- A click opens a record only if a record layout is chosen on the **Interactions** tab.
