<!-- covers: chart:donut -->
# Donut chart
A donut chart shows parts of a whole as a ring. It works like a pie chart with a hole in the middle.

![Machines by state as a ring](../../../screenshots/chart-donut.png)

## When to use it
- A few categories that add up to one total.
- You prefer a lighter look than a [pie chart](pie.md).

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Donut**.

## Main settings
![The settings of a donut chart](../../../screenshots/setup-chart-donut.png)

**Display** tab:
- **X axis** > **Field**: each value becomes a part of the ring.
- **Include empty records** and **Top categories by value**.
- **Legend**.

**Metrics** tab: **Aggregate** and **Value field**.

**Sort** tab: **Sort by** and **Order**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- Colours are assigned by position. You cannot set them.
- Numbers stand next to the parts when there are at most 12 of them. A number that would overlap a larger one is left out.
- A second Y axis and **Group bars by** are not used.
- **Click bar to see records** also works on a part of the ring.
