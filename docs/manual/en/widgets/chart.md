<!-- covers: widget:chart -->
<!-- settings: widgets/Chart/Config.jsx, widgets/Chart/index.jsx, components/widgetConfig/viewDisplayCfgs/ChartDisplayCfg.jsx, components/widgetConfig/viewDisplayCfgs/ChartSortCfg.jsx, components/widgetConfig/viewDisplayCfgs/ChartColorsCfg.jsx -->
# Chart

A Chart draws your records as bars, lines, slices or points. It updates from the table you choose.

![Stacked bar chart of equipment by category and state](../../../screenshots/chart-bar-standard.png)

## When to use it

- To compare groups, such as items per category.
- To see how a number changes over days, weeks, months or years.

## Add it

1. Add **Chart** to the page. See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**.
3. On the **Display** tab, choose the **X axis** field, for example the category of Equipment.
4. On the **Metrics** tab, choose what to count or add up.

This chapter describes all settings. What is special about one type is in its own chapter.

| Chart type | Use it for |
|---|---|
| **Bar** | Comparing categories. See [bar](../charts/bar.md). |
| **Line** | A change over time. See [line](../charts/line.md). |
| **Area** | A change over time where the size matters. See [area](../charts/area.md). |
| **Pie** and **Donut** | A few parts of one total. See [pie](../charts/pie.md) and [donut](../charts/donut.md). |
| **Scatter** | Single values as points. See [scatter](../charts/scatter.md). |
| **Funnel** | Stages of a process. See [funnel](../charts/funnel.md). |
| **Progress bar** | How much is done. It has its own settings: see [progress bar](../charts/progress.md). |
| Two measures at once | See [combo](../charts/combo.md). |

## Display settings

![The Display tab of a bar chart with a second measure, upper part](../../../screenshots/setup-chart-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Chart type** | The shape of the chart. | **Bar** |
| **Bar orientation** | **Vertical** bars stand, **Horizontal** bars lie. Bar charts only. | **Vertical** |
| **X axis** > **Field** | What the categories are. If nothing is chosen, the chart takes the first field with options, or else the primary field. | automatic |
| Filter of the X axis | For a link field: which linked records become categories. | all |
| **Date grouping** | For a date field, or a formula that gives a date: one category for each **Day**, **Week**, **Month** or **Year**. | **Month** |
| **Include empty records** | Adds a category "(empty)" for records without a value. | off |
| **Top categories by value** | A number, for example 10. All records are counted, then only the largest categories are drawn. | "All" |
| **Label angle** | How the texts under the axis are turned: **Auto**, **Horizontal**, 45° or **Vertical**. **Auto** turns them when there are more than 6 categories or the texts do not fit. Not for horizontal bars, pie and donut. | **Auto** |
| **Y axis label** | A text next to the axis, for example the unit. | empty |

Texts under the axis are cut after 18 characters. Point at a bar to read the full text.

![The Display tab of a chart, lower part, with Stacking, the second axis and the legend](../../../screenshots/setup-chart-appearance.png)

| Setting | What it does | Default |
|---|---|---|
| **Stacking** | **Grouped** puts bars side by side. **Stacked** puts them on top of each other. **100%** shows shares. Only for bar charts with a group field. | **Grouped** |
| **Y2 label** | The text at the right axis. Only with a second measure. | empty |
| **Y2 chart type** | The shape of the second measure. Only with a second measure. | **Line** |
| **Appearance** > **Legend** | Where the names of the colours stand: **Hidden**, **Top**, **Bottom**, **Left** or **Right**. | **Bottom** |

## Metrics

![The Metrics tab of a chart](../../../screenshots/setup-chart-metrics.png)

| Setting | What it does | Default |
|---|---|---|
| **Y axis** > **Aggregate** | What to calculate for each category. See the next table. | **Count of records** |
| **Value field** | The field to calculate. Not needed for **Count of records**. It reads **(select field)** until you choose. | not set |
| **Second Y axis (combo)** | A second measure with its own axis. **(none)** switches it off. Not for pie and donut. | **(none)** |

| Aggregate | What it gives |
|---|---|
| **Count of records** | How many records there are. |
| **Sum** | The total of the field. |
| **Average** | The mean value. |
| **Median** | The middle value. One very large number does not change it much. |
| **Min** / **Max** | The smallest or the largest value. |
| **Distinct count** | How many different values there are. |

## Grouping

**Group (stacking)** > **Group bars by** splits each category by a second field, for example by status. Each value becomes a bar, line or area in its own colour. **(none - single series)** switches it off, and that is the default. For a link field, **Filter groups** chooses which linked records become groups. In the pie, donut and funnel only the first series is drawn, so do not set a group there.

![The Grouping tab of a chart, grouped by the link field Customer](../../../screenshots/setup-chart-grouping.png)

## Sort

This orders the categories, not the records.

| Setting | What it does | Default |
|---|---|---|
| **Sort by** > **Label** | By the name of the category. Dates go in time order, and options in the order of the field. | chosen |
| **Sort by** > **Value** | By the size of the result. | |
| **Order** | Ascending or descending. | ascending |

## Colours

The **Colours** tab is grey for a chart. Colours are given automatically: **Bars** and other single **Series** take the main colour of your app. Groups made from a single select field take the colours of its options. Other groups, slices and stages take colours from a fixed palette. The progress bar is the exception: there you choose the colours on its **Display** tab. On a panel where colours were chosen earlier, **Reset** returns to the automatic ones.

## Other tabs

- [Filters](../designer/filters.md): conditions that always apply. [User filters](../designer/user-filters.md): filters that readers can use.
- **Interactions** > **Click bar to see records** (on). See below and [interactions](../designer/interactions.md).
- **Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md).

## On the page

![The records behind the bar Won](../../../screenshots/daily-chart-records.png)

- Point at a bar, point or slice to see the exact numbers.
- Click it to open the list of records behind it. The chart above the list then shows only the records in the list.
- Click an empty part of the chart to open **All records** of the chart. With **Top categories by value**, this list holds only the records of the categories that are drawn.

## Good to know

- The numbers cover only records that the person may read.
- The chart has no limit on the number of records. Many categories are hard to read, so use **Top categories by value** or a coarser **Date grouping**.
- **Top categories by value** picks the largest categories first and sorts them afterwards. With 5 and the order A to Z you see the five largest categories in alphabetical order, not the first five letters.
- A chart for one record belongs on its card: see [linked chart](../record-card/linked-chart.md).
