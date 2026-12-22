<!-- covers: chart:funnel -->
# Funnel chart
A funnel chart shows one stage for each category, one under another. The width of a stage shows its value.

![Bookings by status as a funnel](../../../screenshots/chart-funnel.png)

## When to use it
- Steps of a process, such as enquiry, offer and order.

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Funnel**.

## Main settings
![A funnel sorted by value, largest first](../../../screenshots/setup-chart-funnel.png)

**Display** tab:
- **X axis** > **Field**: each value is one stage.
- **Include empty records** and **Top categories by value**.

**Metrics** tab: **Aggregate** and **Value field**.

**Sort** tab: **Sort by** and **Order**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- Stages are not ordered by size on their own, so a funnel can get wider, as in the picture.
- For a shrinking funnel, sort by **Value**, largest first.
- With several series, only the first one is shown.
- **Click bar to see records** also works on a stage.
