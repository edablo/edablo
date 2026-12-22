<!-- covers: chart:scatter -->
# Scatter chart
A scatter chart shows each value as a separate point, without a line.

![Revenue by machine hours, one point per machine](../../../screenshots/chart-scatter.png)

## When to use it
- You want to see single values, not a trend line.
- Comparing several series at the same categories.

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Scatter**.

## Main settings
![The settings of a scatter chart](../../../screenshots/setup-chart-scatter.png)

**Display** tab:
- **X axis** > **Field** and, for dates, **Date grouping**.
- **Include empty records**, **Label angle**, **Y axis label** and **Legend**.

**Metrics** tab: **Aggregate** and **Value field**.

**Grouping** tab: **Group bars by** gives each value its own colour.

**Sort** tab: the order of the categories.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- Each point is a result for one category, not one record.
- With **Group bars by**, a group has a point only where it has records. A point at 0 is a real 0.
- If every value of the X axis is a number, the axis is a scale: points stand where their number belongs. Otherwise the categories stand next to each other at equal distances.
- **Click bar to see records** (on the **Interactions** tab) also works on a point.
