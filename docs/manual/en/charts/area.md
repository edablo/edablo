<!-- covers: chart:area -->
# Area chart
An area chart is a line chart with the space under the line filled in.

![Invoice amounts by status as areas](../../../screenshots/chart-area.png)

## When to use it
- A trend over time where the size of the values matters.
- A few series that you want to compare.

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Area**.

## Main settings
![The settings of an area chart](../../../screenshots/setup-chart-area.png)

**Display** tab:
- **X axis** > **Field** and, for dates, **Date grouping**.
- **Include empty records**, **Top categories by value**, **Label angle**, **Y axis label** and **Legend**.

**Metrics** tab: **Aggregate** and **Value field**.

**Grouping** tab: **Group bars by** makes one area for each value.

**Sort** tab: the order of the categories. Dates should stay in the order of **Label**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- With a second measure, the chart becomes a [combo chart](combo.md).
- Colours are automatic. With groups from a single select field they are the colours of its options.
- Areas are drawn over each other. They are not added up, so there is no **Stacking** setting. To add values up, use a [bar chart](bar.md).
- **Click bar to see records** (on the **Interactions** tab) also works on points of the chart.
