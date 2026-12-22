<!-- covers: widget:pivot -->
<!-- settings: widgets/Pivot/Config.jsx, widgets/Pivot/index.jsx, components/widgetConfig/viewDisplayCfgs/PivotDisplayCfg.jsx, components/widgetConfig/viewDisplayCfgs/PivotGroupingCfg.jsx -->
# Pivot

A Pivot is a summary table, such as months down the side and totals across the top. Each column can have its own filter.

![Pivot table of repair costs by month and kind](../../../screenshots/widget-pivot.png)

## When to use it

- To compare totals by month, person, category and so on.
- To put several numbers side by side, for example all invoices, paid ones and overdue ones.

## Add it

1. Add **Pivot** to the page. See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**, for example Invoices. Changing it later clears the rows, columns and filters.
3. Under **Metrics**, choose the row **Field** and click **Add metric** for each column.

## Rows

![The rows of a pivot table: one row for each month, from January 2026](../../../screenshots/setup-pivot-rows.png)

On the **Metrics** tab, **Rows** says what each line of the table is.

| Setting | What it does | Default |
|---|---|---|
| **Field** | One row for each value. Without a choice, the pivot takes the first date field, or else the primary field. | **(select field)** |
| Filter of the rows | For a link field: which linked records become rows. | all |
| **Date grouping** | For a date field, or a formula that gives a date: one row for each **Day**, **Week**, **Month** or **Year**. | **Month** |
| **Order** | Which row is first: newest or oldest, largest or smallest. | newest first, or largest first |
| **Fill empty periods** | Shows months or years without records too, with zero. | on |
| **From** / **To** | The first and last period, for example 2025-01 for a month or 2024 for a year. | empty, all periods |

## Columns

![The column Paid, which sums only the paid invoices](../../../screenshots/setup-pivot-metric.png)

Under **Metrics (columns)**, press **Add metric** for a new column. **Duplicate metric** copies one, **Remove metric** deletes it, and **Drag to reorder** changes the order.

| Setting | What it does | Default |
|---|---|---|
| **Label** | The header of the column. | name of the calculation |
| **Aggregate** | **Count of records**, **Sum**, **Average**, **Median**, **Min**, **Max** or **Distinct count**. They are explained in [chart metrics](chart.md#metrics). | **Count of records** |
| **Value field** | The field to calculate. Not needed for **Count of records**. | not set |
| **Prefix** / **Suffix** | Text before and after the number. | **Auto (from field)** |
| **Decimal places** | Digits after the decimal sign. | **Auto (from field)** |
| **Separator** | How thousands and decimals are written. | **Auto (from field)** |
| **Filter (this column only)** | Counts only matching records in this column, for example only unpaid ones. | none |
| **Visible to** | **Roles that see this column**. For other roles the column is missing, in exports too. | everybody |

A pivot can have up to 24 columns.

## Grouping

![Rows grouped by customer, highest gross value first](../../../screenshots/setup-pivot-grouping.png)

| Setting | What it does | Default |
|---|---|---|
| **Group rows by** > **Add grouping field** | Puts rows under group headers, for example months under each category. Each group has its own totals. | none |
| Direction and start | Next to the field: the order of the groups, and whether they are open or folded at first. | |
| **Sort groups by** | **Name** orders groups by their name. **Value** orders them by a column. | **Name** |
| **Sort by metric** | Which column decides when you sort by **Value**. **First metric** is the first column. | **First metric** |
| **Filter groups** | For a link field: which linked records become groups. Records of other groups are left out of the totals too. | all |

## Display

**Appearance** holds the size of the table:

| Setting | What it does | Default |
|---|---|---|
| **Widget height** | **Fixed** scrolls inside the size you drag. **Auto (fit content)** grows with the rows. | **Fixed** |
| **Reset column widths (fit to widget)** | Forgets the widths you dragged and spreads the columns evenly. | |

![The Display tab of a pivot table](../../../screenshots/setup-pivot-display.png)

## Other tabs

- [Filters](../designer/filters.md) apply to all columns. [User filters](../designer/user-filters.md) are for readers.
- **Interactions**: **Export (CSV / XLSX)** and **Export PDF**, each with roles. See [print and export](../designer/print-export.md).
- **Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md).

## On the page

![A pivot table grouped by status, with one group folded and the export menu open](../../../screenshots/daily-pivot-grouped.png)

- The row marked Σ is the total of all rows.
- Click a group to fold or open it.
- The export buttons save the table as CSV, XLSX or PDF. **Export PDF** opens a preview first.
- In Designer, drag the edge of a column header: **Drag to resize**. The width is saved for everybody. A column cannot be narrower than 56 pixels.

## Good to know

- With dates, a pivot shows at most 240 periods, the newest ones. With grouping, it shows at most 20,000 rows. If something is left out, a line in the widget says how many periods or groups are shown. Narrow the filter to see the rest.
- The numbers cover only records that the person may read.
- A pivot has no list of records behind a number. Use a [chart](chart.md) if people need to click through.
