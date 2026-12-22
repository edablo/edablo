<!-- covers: chart:bar, chart:bar:standard, chart:bar:vertical, chart:bar:horizontal, chart:bar:none, chart:bar:100 -->
# Bar chart
A bar chart compares values between categories. Bars can stand or lie, and series can be side by side or stacked.

![Stacked bars by category and state](../../../screenshots/chart-bar-standard.png)

## When to use it
- Comparing counts or sums between categories.
- Showing what each total is made of.

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Bar**.

## Main settings
![The settings of a bar chart, with Bar orientation and Stacking](../../../screenshots/setup-chart-bar.png)

**Display** tab:
- **Bar orientation**: **Vertical** (default) or **Horizontal**.
- **X axis** > **Field**. Date fields have **Date grouping**.
- **Include empty records** and **Top categories by value**.
- **Stacking**: **Grouped**, **Stacked** or **100%**. It shows when a group field is set. The default is **Grouped**.
- **Legend**, **Label angle** and **Y axis label**.

**Metrics** tab: **Aggregate** and **Value field**.

**Grouping** tab: **Group bars by**.

**Sort** tab: the order of the bars, by **Label** or by **Value**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Stacking
Stacked bars (above) show totals and their parts. **Grouped** puts the series side by side:

![Bars side by side](../../../screenshots/chart-bar-none.png)

**100%** shows the share of each part:

![Bars as shares of 100 percent](../../../screenshots/chart-bar-100.png)

## Horizontal bars
Use them when category names are long.

![Horizontal bars](../../../screenshots/chart-bar-horizontal.png)

## Good to know
- **Click bar to see records** (on the **Interactions** tab) shows the records behind a bar.
- Bars take the main colour of your app. With groups from a single select field, they take the colours of its options.
- **Label angle** is not used for horizontal bars. On **Auto**, the labels turn aslant by themselves when they do not fit side by side.
