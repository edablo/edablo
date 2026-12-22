<!-- covers: linked:chart -->
# Chart

Chart draws the linked records of one record as a picture. It can be a bar, line or pie chart, or a progress bar.

![A bar chart of the amount invoiced to a customer per month](../../../screenshots/linked-chart.png)

## When to use it

- You want to see how far an order or project has got.
- Linked records should be compared or added up at a glance.

## Add it

1. Add the link field to the card. See [Linked records](linked.md).
2. In **Views**, add a **Chart** view.
3. On the **Display** tab, choose the **Chart type**.

## Settings

The settings are the same as in the [chart widget](../widgets/chart.md). Only the linked records of the open record are counted.

![The setup of a chart of invoices per month on a card](../../../screenshots/card-linked-chart-setup.png)

| Tab | What you set there |
|---|---|
| **Display** | **Chart type**: **Bar**, **Line**, **Area**, **Pie**, **Donut**, **Scatter**, **Funnel** or **Progress bar**. Then the X axis **Field**, **Date grouping**, **Stacking**, **Legend** and the rest of the look. |
| **Metrics** | **Aggregate** and **Value field**: what is counted or added up. |
| **Grouping** | **Group bars by**: splits the values by a second field. |
| **Sort** | **Sort by** and **Order**. |
| **User Filters** | Filters for readers. See [user filters](../designer/user-filters.md). |
| **Interactions** | **Click bar to see records** (on). |
| **Title & frame** | Title, description and frame. |

**For a progress bar**, the **Display** tab holds **Chart type** (so you can switch back to any other chart), **Status field**, **One bar per**, the roles of the statuses or **Done when the value is**, **Label**, **Thickness**, **Legend**, **No data** and **Bar order**. Each is explained in [progress bar](../charts/progress.md).

## Good to know

- With **No data** set to **Hide**, a progress bar disappears from the card when the record has nothing to count.
- A progress bar needs no separate **Grouping** or **Sort** settings.
- **Filters** of the widget limit which linked records are counted.
- The colours are given automatically. There is no **Colours** tab for a chart.
