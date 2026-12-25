<!-- covers: widget:stat, feature:stat:goal, feature:stat:comparison, feature:stat:sparkline -->
<!-- settings: widgets/StatTile/ColorRulesEditor.jsx, widgets/StatTile/CompareBlock.jsx, widgets/StatTile/Config.jsx, widgets/StatTile/GoalBlock.jsx, widgets/StatTile/MultiAggConfig.jsx, widgets/StatTile/SparkBlock.jsx, widgets/StatTile/index.jsx -->
# Stat Tile

A Stat Tile shows one big number: a count, a sum or an average of your records. It can also show progress towards a goal and how the number changed over time.

![Stat tile with a count of machines on hire](../../../screenshots/widget-stat.png)

## When to use it

- To show a key figure at the top of a page, such as open orders or monthly revenue.
- To let people click a number and see the records behind it.

## Add it

1. Add **Stat Tile** to the page. See [Designer](../designer.md).
2. Under **Data Source**, choose the **Table** and the **Type**.
3. On the **Filters** tab, choose which records count. See [filters](../designer/filters.md).

## What the number is

![The Data Source tab of a stat tile with the Summary type list open](../../../screenshots/setup-stat-data.png)

| Setting | What it does | Default |
|---|---|---|
| **Table** | The table to read. Before you choose, it reads **— select table —**. | not set |
| **Type** > **Count** | Counts the records. | chosen |
| **Type** > **Summary** | Works on one field. Choose **Field** and **Summary type**. | |
| **Type** > **Multi** | Combines up to 8 numbers with a formula. See [several numbers in one](#several-numbers-in-one). | |
| **Field** | The field to sum up. Number and date fields are on the list. Before you choose, it reads **— select —**. If the field was deleted later, a warning appears. **Clear** removes it from the setup. | not set |
| **Summary type** | What to calculate. See the next table. When you choose the field, the tile takes the first type on that field's list. A type that you chose yourself stays if the new field has it too. | |

Switching to **Multi** clears the filters of the tile, because each number then has its own.

| Summary type | For | What it gives |
|---|---|---|
| **Sum**, **Average**, **Median** | numbers | The total, the mean, or the middle value. |
| **Min**, **Max**, **Range** | numbers | The smallest, the largest, or the difference between them. |
| **Standard Deviation** | numbers | How far the values spread around the average. |
| **Earliest Date**, **Latest Date** | dates | The first or the last date. |
| **Date Range (days)**, **Date Range (months)** | dates | The time between the first and the last date. |
| **Empty**, **Filled**, **Unique** | numbers and dates | How many records have no value, have a value, or how many different values there are. |
| **Percent Empty**, **Percent Filled**, **Percent Unique** | numbers and dates | The same as a share of all records. |

### Several numbers in one

With **Multi**, the tile can show for example all invoices minus the paid ones.

![Two sources: A is all invoices, B is the paid ones](../../../screenshots/setup-stat-multi.png)

1. Press `+ Add source (`n`/8)`. The sources are named A to H.
2. For each source choose a table (**— table —**), a function and a field (**— field —**). The functions are **Sum**, **Average**, **Min**, **Max** and **Count rows**.
3. Press **Filter** to choose which records of this source count.
4. Type the **Formula**, for example `A + B - C`. You can use + - * / and brackets. The result shows at the right end of the box, or "not valid" if the formula has a mistake.

The setup shows the result of each source. **Recalculate** reads them again. If the formula is empty, the tile shows source A. On a record card, a source can read the **Whole table** or only the records linked to the current record: see [stat on a card](../record-card/stat.md).

## Goal

![Stat tile with a goal bar](../../../screenshots/feature-stat-goal.png)

| Setting | What it does | Default |
|---|---|---|
| **Goal** > **Show progress towards a target** | Draws a bar under the number with the percent, the value and the target. | off |
| **Target value** | The number to reach. It must be above zero. | empty |

## Comparison and sparkline

![Stat tile with a comparison to the month before](../../../screenshots/feature-stat-comparison.png)

![Stat tile with a sparkline of the last months](../../../screenshots/feature-stat-sparkline.png)

Both need a **Date field**. It says to which month a record belongs. Before you choose, it reads **— select field —**. The list reads **No date field** if the table has none, and then the comparison and the sparkline are not available.

![Goal, comparison and sparkline settings](../../../screenshots/setup-stat-compare.png)

| Setting | What it does | Default |
|---|---|---|
| **Comparison** > **Compare with the previous period** | Shows the change since the period before, with an arrow. | off |
| **Period** | Month, Quarter or Year. The current period is compared with the one before it. | Month |
| **Good direction** | **Up is good** paints growth green. **Down is good** paints it red, for example for costs. | **Up is good** |
| **Sparkline** > **Show the last 12 periods** | Draws a small line of the last 12 periods. It works for counts and for sum, average, median, min, max and unique values. | off |

## Look of the number

![The Display tab of a stat tile](../../../screenshots/setup-stat-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Number format** > **Format** > **Prefix** and **Suffix** | Text before and after the number, for example a currency. | **Auto (from field)** |
| **Decimal places** | 0 to 4 digits after the decimal sign. | **Auto (from field)** |
| **Separator** | How thousands and decimals are written, or no formatting. When the field has no format of its own, a new tile starts with the one usual in the language of your panel. | **Auto (from field)** |
| **Value size** | The size of the number. | |
| **Align** | Left, centre or right. | centre |

### Colours

![Two colour conditions of a stat tile, the second one open](../../../screenshots/setup-stat-colors.png)

On the **Colours** tab, press **Add condition**. Choose a comparison (=, ≠, >, <, ≥, ≤), a number and a colour. The first condition that matches wins. "Otherwise" is the colour for all other numbers.

| Setting | What it does | Default |
|---|---|---|
| Background colour | Colours the whole tile. Off colours only the number. | on |
| **Blinking** | Makes the tile pulse to draw attention: **Pulse the tile background**, or **Pulse the value** when the background colour is off. | off |
| Hide when matched | **Render nothing at all for values matching this rule**. Useful to hide a tile that shows 0. In the list, such a rule has an icon with the hint **Hidden: this rule renders nothing**. | off |

## Interactions

| Setting | What it does |
|---|---|
| **On click — open filtered list** | Shows the records behind the number. On the tile its icon reads **Show filtered list**. |
| **On click — go to page** | Opens another page of the app. Its icon reads **Go to page**. |

Each can be limited to roles. The icons are in the top right corner of the tile. The filtered list starts with a few columns: the name, the fields of the tile and its filters, and the next ones of the table. To choose others, open it in the Designer, right-click it, choose **Settings** and pick the **Columns**. More in [interactions](../designer/interactions.md). **Title & frame**, **Access** and **Visible** work as in other widgets: see [widgets](../designer/widgets.md).

## Good to know

- The big number follows the filters, not the comparison period. To show only this month, add a filter.
- The sparkline needs at least two periods with data and a tile about 8 grid rows tall. If you switch it on and see no line, make the tile taller. A lower tile keeps the number and cuts the rest from the bottom.
- If the sparkline cannot be switched on, the setup says why: the date field is missing, or the summary type cannot be drawn over time.
- If the two periods cannot be compared, for example an average with no data in one of them, the comparison shows nothing. A **Count** can always be compared: a period without records counts as 0.
- The number is always shown in full. In a small tile the caption gives way first: it gets one line, and the description is left out. After that the number gets smaller. In a tile with a goal, a comparison or a sparkline, a line that does not fit is left out. Hover the tile to read what was shortened or left out.
- The number covers only records that the person may read.
- The tile updates when the data changes.
