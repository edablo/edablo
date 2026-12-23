<!-- covers: widget:scheduler -->
# Scheduler

A Scheduler shows bookings as blocks on a time line, with one row for each person or item. You can move blocks to plan work.

![Weekly fleet planner with bookings](../../../screenshots/widget-scheduler.png)

## When to use it

- To plan rentals, jobs or shifts.
- To spot free time and overloads.

## Widget or view?

This widget and the [scheduler view](../views/scheduler.md) have the same settings and the same board. The view is one of several views in a [data widget](../views/data-widget.md). The widget shows only the board.

## Add it

1. Add **Scheduler** to the page (it may read **Scheduler (standalone)**). See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**.
3. Under **Display**, choose **Resource (rows)**, **Start time** and **End time**.

![The setup of the Scheduler widget: one row for each mechanic](../../../screenshots/setup-scheduler-widget.png)

## Settings

| Tab | What you set there |
|---|---|
| **Data Source** | The **Table**. Changing it clears the fields on **Display**. |
| **Display** | **Resource (rows)**, **Start time**, **End time**, **Block label**, the **Board** (scale, hours, dragging, unassigned row) and the **Workload** bar. Each is explained in [scheduler view](../views/scheduler.md#display-settings). |
| **Interactions** | **Open record on block click** (on) and the record layout. See [interactions](../designer/interactions.md). |
| **Filters**, **User Filters** | Which records are shown. See [filters](../designer/filters.md) and [user filters](../designer/user-filters.md). |
| **Colours**, **Buttons** | See [colours](../designer/colors.md) and [buttons](../designer/buttons.md). |
| **Title & frame**, **Access**, **Visible** | As in other widgets. See [widgets](../designer/widgets.md). |

How to move, resize and copy blocks is in [scheduler: on the page](../views/scheduler.md#on-the-page).

## Good to know

- Each drag can be undone.
- On a phone or tablet, tap a block to open it. Dragging needs a mouse.
- Without an **End time**, a block is drawn one hour long (one day, if the start has no time) and cannot be resized.
