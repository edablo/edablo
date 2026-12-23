<!-- covers: chart:progress, preset:progress, feature:progress:grouped -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/ProgressDisplayCfg.jsx, widgets/Chart/ProgressBars.jsx -->
# Progress bar
A progress bar shows how many of how many records are done. It is one bar made of coloured parts, one for each status.

![One progress bar for all elements](../../../screenshots/chart-progress.png)

## When to use it
- You track work by status.
- You want one bar, or one bar for each project.

## Add it
1. In **Add widget**, pick **Progress bar**. See [the designer](../designer.md). A [Chart](../widgets/chart.md) with the type **Progress bar** is the same thing.
2. Choose the table under **Data Source**, for example Work order parts.
3. On the **Display** tab, set **Status field**.
4. Give each status a role, so that the bar knows what is done.

**Chart type** stays at the top of the **Display** tab, so you can switch the widget back to any other chart at any time.

## What is counted
![Statuses with their colours and roles](../../../screenshots/setup-progress-statuses.png)

| Setting | What it does | Default |
|---|---|---|
| **Status field** | A single select or number field. It reads **(select field)** until you choose. Required. | not set |
| **One bar per** | **(one bar)** for everything, or a field: one bar for each of its values, for example for each work order. | **(one bar)** |
| **Statuses** | A colour and a role for each status of a single select field. | **In total** |
| **Done when the value is** | For a number field: the value that means done. | 100 |
| **Done** and **Everything else** | For a number field: the colours of the two parts. | palette colours |

| Role | What it means |
|---|---|
| **Done** | The status counts as finished. |
| **In total** | The status counts as work that is not finished. |
| **Skip** | Records with this status are not counted and not drawn, for example cancelled jobs. |

In "A of B", A counts the **Done** statuses. B counts **Done** and **In total**.

## How it looks
![The look of a progress bar](../../../screenshots/setup-progress-appearance.png)

**Appearance** holds the look of the bar:

| Setting | What it does | Default |
|---|---|---|
| **Label** | The text of the result: **A of B** ("4 of 10"), **Percent** ("40%") or **None**. | **A of B** |
| **Thickness** | How tall the bar is: **Thin** 8 px, **Medium** 16 px, **Thick** 28 px. | **Medium** |
| **Legend** | The names of the statuses with their counts: **Above** the bar, **Below** it or **Hidden**. | **Below** |
| **Legend layout** | **Row** puts the names next to each other, **Column** under each other, **2 columns** in two columns. | **Row** |
| **Include records with no status** | One bar: also counts the records whose status field is empty, as a status of its own. With **One bar per** set, the label reads **Include records without a value in "One bar per"** and adds a bar for the records that have none. | Off |
| **No data** | What to do when there is nothing to count: **Show** leaves the place with the words "No data to chart". **Hide** removes the bar; this works on a record card. | **Show** |

## One bar per group
![One progress bar for each order](../../../screenshots/feature-progress-grouped.png)

Set **One bar per**. Then **Bar order** appears:

| Bar order | What comes first |
|---|---|
| **As the options of the field** | The order from the field. Only for a single select field, and there it is the default. |
| **Alphabetical, A to Z** / **Alphabetical, Z to A** | The name of the bar. |
| **Most left to do first** | The bar with the most unfinished records. The default for other fields. |
| **Largest total first** | The bar with the most records. |

## Interactions
| Setting | What it does | Default |
|---|---|---|
| **Click bar to see records** | A click on a coloured part or on a name in the legend opens its records. | on |
| **On click — go to page** | Opens another page. If both are on, the arrow icon **Go to page** does this. If the first one is off, a click on the bar does it. | off |

**One bar per** and the **X axis** field of the other chart types are the same setting. If you change one and switch the type, the other has changed too.

The tabs **Grouping** and **Sort** are not used. [Filters](../designer/filters.md) and [user filters](../designer/user-filters.md) work as in other charts.

## Good to know
- Statuses that you add to the field later start with the role **In total**. Check their role in the setup.
- With one bar per group, the bars share the height of the widget. When they would get too thin, the list scrolls. Make the widget taller to see more bars at once.
- Very pale option colours are drawn darker, so that the parts stay visible.
- To draw a number inside a table as a bar, see [bars in a column](../views/table.md#bars-in-a-column).
