<!-- covers: chart:combo -->
# Combo chart
A combo chart shows two different measures on one chart, each with its own axis. For example, amounts as bars and a number of invoices as a line.

![Revenue as bars and utilisation in percent as a line](../../../screenshots/chart-combo.png)

## When to use it
- Two measures have very different scales.
- You want to see how they move together.

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source** and set the **X axis** field.
3. On the **Metrics** tab, set the first measure under **Y axis**.
4. Set a second measure under **Second Y axis (combo)**.

## Main settings
![Two measures on the Metrics tab: the sum of Gross and the number of records](../../../screenshots/setup-chart-combo.png)

**Metrics** tab:
- **Y axis**: **Aggregate** and **Value field**.
- **Second Y axis (combo)**: **Aggregate** and **Value field**. **(none)** turns it off, and that is the default.

**Display** tab, under **Second Y axis (combo)** (shown after the second measure is set):
- **Y2 label**: the name of the right axis. It is also the name in the legend. Without it, the legend shows a short word such as "avg".
- **Y2 chart type**: **Line** (default), **Scatter** or **Bar**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- The first measure is drawn as bars, a line or points: set **Chart type** to **Bar**, **Line** or **Scatter**. With another type it is drawn as bars.
- With **Bar orientation** **Horizontal**, the second axis is at the top.
- Pie and donut charts have no second axis.
- **Filters** apply to both measures. For two numbers with different filters, use a [pivot](../widgets/pivot.md).
