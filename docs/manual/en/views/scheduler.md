<!-- covers: view:scheduler -->
<!-- settings: widgets/Scheduler/Config.jsx, widgets/Scheduler/SchedulerToolbar.jsx, widgets/Scheduler/index.jsx, widgets/Scheduler/DayList.jsx -->
# Scheduler
A scheduler is a planning board. Each row is a resource, such as a person or a machine. Records are blocks on a time axis, and you drag them to plan the work.

![Deliveries planned for each driver](../../../screenshots/view-scheduler.png)

## When to use it
- You assign work to people, rooms or machines.
- You want to see who is busy, who is free and who has too much work.

## Add it
1. In **Add widget**, pick **Scheduler**. See [the designer](../designer.md). The tile **Scheduler (standalone)** is a different widget: see [scheduler widget](../widgets/scheduler.md).
2. Choose the table under **Data Source**, for example Service work.
3. On the **Display** tab, set **Resource (rows)** and **Start time**.
4. Set **End time**, if jobs have different lengths.

## Display settings
![The fields and the board settings of a scheduler](../../../screenshots/setup-scheduler-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Table** | The table whose records become blocks. In a data widget it is on the **Data Source** tab. Changing it clears the fields below. | not set |
| **Resource (rows)** | One row for each value: a single select field or a link field. Required. | not set |
| **Filter the rows** | Which records of the linked table get a row, for example only the people who see customers. Blocks of a record without a row are not shown. Only when the resource is a link field. | all |
| **Start time** | When the block begins. A date field, with or without a time. **A date without a time takes the whole day.** Required. | not set |
| **End time** | When the block ends. A date without a time counts as the last full day of the block. Without this field, a block is drawn one hour long (one day, if the start has no time) and cannot be resized. | not set |
| **Block label** | The text on the block. | primary field |

**Board** holds the time scale and the rules for moving blocks:

| Setting | What it does | Default |
|---|---|---|
| **Default scale** | What the page opens with: **Day (hours)**, **Week (days)** or **Month (days)**. People can switch. | **Week (days)** |
| **Day starts** / **Day ends** | The hours shown in the day scale. | 06:00 and 22:00 |
| **Day scale on a phone** | **Board (scrolls sideways)** or **List by hour**. The list has one row for each block, under its hour, and a picker on top: **All rows** shows everybody, a name shows only the blocks of that resource. Week and month always use the board. | **Board (scrolls sideways)** |
| **Blocks can be dragged** | Lets people move and resize blocks. | on |
| **Roles that can drag blocks** | Limits dragging to the roles you tick. | everybody |
| **Show an Unassigned row** | A row for records without a resource. Drag them from there onto a person or machine. | on |

### Workload
Workload draws a bar in each row that compares planned hours with capacity.

![Workload settings and a mechanic over capacity](../../../screenshots/setup-scheduler-workload.png)

| Setting | What it does | Default |
|---|---|---|
| **Hours per block** | The field that says how much work a block is: a duration or a number. The length of the block on the board is not used. Records with this field empty are not counted, and the bar shows how many were left out. | not set, no bar |
| **Number unit** | How to read a plain number: **Minutes** or **Hours**. Not needed for a duration field. | **Minutes** |
| **Capacity per window (hours)** | The hours one resource can take in the period on screen, for example 40 for a week. Empty or 0 means no bar. | empty |
| **Capacity from the resource** | A number field on the resource record, in hours. If it is filled, that resource has its own capacity. If it is empty, the number above applies. Only when the resource is a link field. | not set |
| **Overload above (%)** | From this share of the capacity on, the bar turns red. | 100 |

The capacity is for the whole period on screen. If people often switch between week and month, remember that the same number is used for both.

## Other tabs
- **Interactions**: **Open record on block click** (on), with roles and the record layout it opens. See [interactions](../designer/interactions.md).
- [Filters](../designer/filters.md), [user filters](../designer/user-filters.md), [colours](../designer/colors.md) and [buttons](../designer/buttons.md) work as in other views.

## On the page
![A week of service work on the board](../../../screenshots/daily-scheduler-board.png)

- The toolbar has **Earlier**, **Today**, **Later**, the scale switch and, in the week scale, **Copy week**.
- The header of the first column reads **Resource** or the name of your field. The line marked **Now** shows the current time.
- Drag a block sideways to change the time, or up and down to change the resource. With dates without a time it moves by whole days. Each drag is one undo step.
- Drag the right edge of a block: **Drag to change the end**.
- Moves snap to 15 minutes in the day scale, 1 hour in the week scale and 1 day in the month scale. The shortest block is 15 minutes.
- **Copy week** creates the same blocks one week later, for every resource on screen. Only the times, the resource and the text on the block are copied; other fields stay empty. One undo removes them. It shows only if dragging is allowed for you.
- A click opens the record. With the keyboard, go to a block with Tab and press Enter or Space.

## Good to know
- If a record links to several resources, its block is drawn in each of their rows.
- Blocks of one resource that overlap are drawn under each other, and the row gets taller. So you see a double booking at once.
- The board is as high as its rows, so the whole team is in view. If the page is long, the page scrolls.
- Dragging works with a mouse. On a phone or tablet, a tap opens the block.
- New blocks cannot be drawn on the board. Use a [button](../designer/buttons.md) or a table next to it.
- If the resource field has no values, the board shows only the row for records without a resource. When that row is switched off, the board is empty.
