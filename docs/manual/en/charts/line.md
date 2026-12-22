<!-- covers: chart:line -->
# Line chart
A line chart joins values with a line. It is good for showing how something changes over time.

![Monthly revenue as a line](../../../screenshots/chart-line.png)

## When to use it
- A trend by day, week, month or year.
- Comparing a few series over the same dates.

## Add it
1. In **Add widget**, pick **Chart**. See [the designer](../designer.md) and [the chart widget](../widgets/chart.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Chart type** to **Line**.

## Main settings
![The settings of a line chart](../../../screenshots/setup-chart-line.png)

**Display** tab:
- **X axis** > **Field**. For a date field, set **Date grouping**: **Day**, **Week**, **Month** or **Year**.
- **Include empty records**.
- **Label angle** and **Y axis label**.
- **Second Y axis (combo)**: see [combo chart](combo.md).
- **Legend**: **Hidden**, **Top**, **Bottom**, **Left** or **Right**.

**Metrics** tab: **Aggregate** (**Count of records**, **Sum**, **Average**, **Median**, **Min**, **Max**, **Distinct count**) and **Value field**.

**Grouping** tab: **Group bars by** splits the data into several lines.

**Sort** tab: **Sort by** **Label** or **Value**, and **Order**.

All settings with their defaults are in [the chart widget](../widgets/chart.md).

## Good to know
- A single line has the main colour of your app. With groups from a single select field, the lines take the colours of its options.
- **Click bar to see records** (on the **Interactions** tab) also works on points of a line.
- Charts update when the data changes.
