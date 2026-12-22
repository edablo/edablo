<!-- covers: view:timeline -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/TimelineDisplayCfg.jsx, widgets/Timeline/UnscheduledPanel.jsx, widgets/Timeline/index.jsx -->
# Timeline
A timeline shows records as bars along a time axis. Bars can be grouped into lanes, for example one lane for each machine. People can drag bars to move dates.

![Bookings on a timeline, one lane per machine](../../../screenshots/view-timeline.png)

## When to use it
- Records have a start date and often an end date.
- You want to see overlaps and free time.
- You plan tasks with subtasks or dependencies.

## Add it
1. In **Add widget**, pick **Timeline**. See [the designer](../designer.md).
2. Choose the table under **Data Source**, for example Bookings.
3. On the **Display** tab, set **Start date field**. The timeline stays empty until you do.

## Display settings
![The Display tab of a timeline](../../../screenshots/setup-timeline-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Start date field** | Where the bar begins. Required. | not set |
| **End date field** | Where the bar ends. Without it, each bar covers one day. | **(none — 1-day bars)** |
| **Bar label** | The text on the bar. | **(primary field)** |
| **Group by (swimlanes)** | One lane for each value, for example for each machine. Records without a value go to "No group". | **(none — flat list)** |
| **Default zoom** | What the timeline opens with: **Day**, **Week**, **Month** or **Quarter**. | **Week** |
| **Bar height** | How tall the bars are: **S**, **M** or **L**. | **M** |

### Subtasks, dependencies and progress
![Settings for subtasks and dependencies](../../../screenshots/setup-timeline-tasks.png)

| Setting | What it does | Default |
|---|---|---|
| **Parent task field** | A link to the same table. Subtasks are drawn under their parent. | **(none — flat list)** |
| **Subtasks start** | **Expanded** shows subtasks at first. **Folded** hides them until you open the parent. Only with a parent field. | **Expanded** |
| **Parent bar** | **Own dates** uses the dates of the parent record. **Spans subtasks** draws the parent from the first to the last subtask. Only with a parent field. | **Own dates** |
| **Dependencies field** | A link to the same table. An arrow goes from the end of one bar to the start of the bar that depends on it. | **(none)** |
| **Move dependents** | What happens to the bars that depend on a bar you move. **Off**: nothing. **When pushed later**: they move by the same number of days, but only when the first bar goes to a later date. **Always**: they move in both directions. | **Off** |
| **Progress field** | A number from 0 to 100 that fills the bar. | **(none)** |

A move with its dependents is one undo step. If you may not change one of the records, none of them moves.

## Other tabs
- **Interactions**: **Open record on bar click** (on), **Drag bars to reschedule** (on), **Add row** and **Create record**. See [interactions](../designer/interactions.md).
- [User filters](../designer/user-filters.md) and [colours](../designer/colors.md) work as in other views. A timeline has no **Sort** tab, because the dates set the order.
- The shared tabs are described in [data widget](data-widget.md).

## On the page
![The timeline with the list of unscheduled records](../../../screenshots/daily-timeline-toolbar.png)

- The arrows move the period and **Today** returns to the current day.
- **Fit all bars in view** picks a zoom and a period that show everything.
- The zoom switch changes the scale for this visit only.
- The plus buttons start a new record today: **Add a row starting today** or **Create a record starting today**.
- Drag a bar to move it. Drag an edge to change one date: **Drag to change the start date** or **Drag to change the end date**.
- With a mouse, drag across an empty part of a lane to add a record for those days. In a lane made from a select or text field, the record gets the value of that lane.
- The arrow before a lane is **Expand group** or **Collapse group**. Folded lanes are remembered in your browser.
- The button with the number of "unscheduled" records opens the list **Records without a start date**. Click a record there to open it and give it a date.

## Good to know
- If **End date field** is set and a record has only a start date, it is drawn as a diamond (a milestone). Progress is not drawn on it.
- If the end is before the start, the bar has a warning icon.
- The widget grows up to 12 lanes and then scrolls inside.
- "No records in this date range." means that all bars are in another period. Press **Fit all bars in view**.
- A phone shows half as many days at once.
