<!-- covers: chart:pie -->
# Pie chart
A pie chart shows parts of a whole as slices.

![Invoices by status](../../../screenshots/chart-pie.png)

## When to use it
- A few categories that add up to one total.
- With many categories, use a [bar chart](bar.md).

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Pie**.

## Main settings
![The settings of a pie chart with the six largest categories](../../../screenshots/setup-chart-pie.png)

**Display** tab:
- **X axis** > **Field**: each value becomes a slice.
- **Include empty records** and **Top categories by value**.
- **Legend**.

**Metrics** tab: **Aggregate** and **Value field**.

**Sort** tab: **Sort by** and **Order**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- Slice colours are assigned by position. You cannot set them.
- Numbers stand next to the slices when there are at most 12 of them. A number that would overlap a larger one is left out.
- A second Y axis and **Group bars by** are not used.
- **Click bar to see records** also works on a slice.
