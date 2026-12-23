<!-- covers: view:table, widget:table, feature:table:hierarchy, feature:table:tab_counts, feature:table:progress_bar -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/HierarchyCfg.jsx -->
# Table
A table shows records as rows and fields as columns. People can edit cells in place, sort, filter, group and export. It can also show records as a tree, count records on tabs and draw numbers as bars.

![A table of the latest bookings](../../../screenshots/view-table.png)

## When to use it
- You work with many records and many fields.
- You need fast editing, like in a spreadsheet.
- You want to export or print a list.

## Add it
1. In **Add widget**, pick **Table**. See [the designer](../designer.md).
2. Choose the table under **Data Source**.
3. On the **Columns** tab, choose and order the columns. A new table shows no columns ("No columns selected") until you switch some on. **Show all** switches on all of them.

The table is also one of the views of a [data widget](data-widget.md).

## Settings
| Tab | What you set there |
|---|---|
| **Columns** | Which columns are shown, their order and their options. Start with **Show all** or **Hide all**, then use the eye on single columns. See [columns](../designer/columns.md). |
| **Grouping** | Up to several levels of groups with **+ Add grouping field**, and **Subtotals** on group headers. See [grouping and sorting](../designer/grouping-sorting.md). |
| **Sort** | The order the table opens with. |
| **User Filters** | Tabs and dropdowns that people use to narrow the list. See [user filters](../designer/user-filters.md). |
| **Display** | Height, rows, grid lines and the tree. Described below. |
| **Colours** | Colours of rows, by a condition or by a single select field. See [colours](../designer/colors.md). |
| **Interactions** | What people may do, and for which roles. Described below. |
| **AI Extract** | Filling records from a file. See [AI extract](../designer/ai-extract.md). |

The shared tabs (**Views**, **Data Source**, **Filters**, **Title & frame**, **Buttons**, **Access**, **Visible**) are described in [data widget](data-widget.md).

### Display
![The Display tab of a table](../../../screenshots/setup-table-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Widget height** | **Auto** grows with the rows up to the height of the screen. **Fixed** keeps the height you drag at the bottom edge and scrolls inside. It gets smaller when there is less to show. **Fill** stretches to the bottom of the screen, where the page allows it. | **Auto** |
| **Row height** | How many lines of text a row shows: **XS** 1, **S** 2, **M** 3, **L** 4, **XL** 6. | **XS** |
| **Grid** > **Row numbers** | Numbers in front of the rows. | off |
| **Grid** > **Horizontal lines** | Lines between the rows. | on |
| **Grid** > **Vertical lines** | Lines between the columns. | off |
| **Grid** > **Freeze columns** | How many first columns stay in place when you scroll sideways. | 0 |
| **Hierarchy** | Shows rows as a tree. See [rows as a tree](#rows-as-a-tree). | off |

### Interactions
![The Interactions tab of a table with one list of roles open](../../../screenshots/setup-table-interactions.png)

Each switch can be limited to roles. The full list is in [interactions](../designer/interactions.md).

- For reading: **Search**, **Sort**, **Filter**, **Group**, **Row height**, **Resize columns**, **Summary footer**.
- For exchange: **Import (CSV / XLSX / XLS)**, **Export (CSV / XLSX)** and **Export PDF**. See [print and export](../designer/print-export.md).
- For editing: **Fill handle (selection mode)**, **Add row**, **Create record**, **Duplicating rows**, **Deleting rows**, **Bulk edit selected rows** and **Manual order**.
- For a public form: **Public form link (row menu)**. See [forms](../designer/forms.md).
- **Open record details** shows an icon that opens the record card. It is off by default and needs a record layout.

What each of these does on the page is in [working with a table](../daily/table.md).

## Rows as a tree
![A table with rows nested under their parents](../../../screenshots/feature-table-hierarchy.png)

The table needs a field that links to records of the same table, for example Categories with a parent category.

![Hierarchy settings of a table](../../../screenshots/setup-table-hierarchy.png)

| Setting | What it does | Default |
|---|---|---|
| **Parent field** | The link to the row above. **Off — plain table** switches the tree off. Only links to the same table are on the list. | **Off — plain table** |
| **Lead column** > **Level number (1, 2, 3)** | Shows how deep each row is. | chosen |
| **Lead column** > **Level letter (A, B, C)** | The same with letters. | |
| **Lead column** > **Outline number (2.1.3)** | Shows the place of the row in the tree. | |
| **Lead column** > **Nothing -- chevron and colour only** | Only the arrow and the colour of the level. | |

- A row whose parent is filtered out is shown as a top row.
- Search opens every branch.
- If you also group the table, grouping wins.
- PDF prints what is open. CSV and Excel files get a **Level** column.

## Counts on tabs
![Tabs with a record count on each](../../../screenshots/feature-table-tab-counts.png)

1. On the **User Filters** tab, set up tabs.
2. Turn on **Show counts on tabs**.
3. Turn on **Hide tabs with 0** if empty tabs should disappear.

These two options work in the Table and Tree views. Counts load after the table.

## Bars in a column
Number columns can be shown as bars (number, decimal, currency, percent and number formulas).

1. Open the menu in the column header.
2. Under **Progress (this view)**, set **Show as** to **Value**, **Bar** or **Bar + value**.
3. Set the bar colours and the maximum in **Edit field > Progress bar**.

## Good to know
- The table loads all records that pass the filters, so counts and sorting are always complete. Very large tables open faster with a filter on the **Filters** tab.
- The column header menu can also freeze columns (**Freeze up to here**).
- The row menu can insert, duplicate, copy, enlarge or delete a row, if allowed.
- For one bar that sums up statuses, see the [progress bar](../charts/progress.md).
