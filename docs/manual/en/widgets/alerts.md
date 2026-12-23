<!-- covers: widget:alerts -->
<!-- settings: widgets/AlertBoard/Config.jsx, widgets/AlertBoard/alertModel.js, widgets/AlertBoard/index.jsx -->
# Alert board

The Alert board checks your rules and lists what needs a reaction. A rule fires when a number passes a limit.

![Alert board with red and amber warnings](../../../screenshots/widget-alerts.png)

## When to use it

- To watch overdue returns, unpaid invoices or new requests.
- To gather warnings from several tables in one place.

## Add it

1. Add **Alert board** to the page. See [Designer](../designer.md).
2. Under **Data Source**, click **Add rule**.
3. Name the rule, choose the table and the filter, and set the **Threshold**.

Example: "Overdue returns", red, table Handovers, **Count of rows** **is more than** 0, with a filter for handovers where **Return due** is before today and **Returned on** is empty.

## Rules

![One rule of the alert board: Handovers that are past their return date and not returned](../../../screenshots/setup-alerts-rule.png)

Each rule under **Rules** on the **Data Source** tab has these settings:

| Setting | What it does | Default |
|---|---|---|
| **What needs a reaction (label)** | The text people read when the rule fires. | empty |
| Severity | **Red — action**, **Amber — watch** or **Info**. It sets the colour and the order on the board. | **Red — action** |
| Table | The table to check. Before you choose, it reads **— table —**. A rule without a table checks nothing, and the board says so: "Choose a table in the setup". | not set |
| What to measure | **Count of rows**, or **Sum of**, **Average of**, **Minimum of** or **Maximum of** a field. The field list starts with **— field —**. | **Count of rows** |
| Comparison | **is more than**, **is at least**, **is less than**, **is at most**, **equals** or **is not**. | **is more than** |
| **Threshold** | The number to compare with. | 0 |
| **Which rows count** | A filter. Only matching rows are measured. See [filters](../designer/filters.md). | all rows |
| **Text when quiet (optional)** | The text shown when the rule does not fire, for example "All machines are back". | empty |
| **Add rule** / **Remove rule** | Adds a rule at the end, or deletes this one. | |

## Display

![The Display tab of the alert board](../../../screenshots/setup-alerts-display.png)

**Board** holds the settings for the whole list:

| Setting | What it does | Default |
|---|---|---|
| **Show quiet rules too** | Lists rules that do not fire as well. The hint says: **Greyed, under the firing ones -- so "nothing is wrong" is visible.** | on |
| **Re-check every N seconds (live changes re-check at once)** | How often the numbers are checked again. At least 15. | 60 |

**Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md) and [visibility](../designer/visibility.md).

## On the page

- The top line says how many rules need a reaction, or "All quiet". Next to it is the time of the last check.
- "All quiet" means that every rule was checked. If a rule has no table, or its check failed, the top line says for example "1 of 3 rules is not checked". The rule itself says why, also when **Show quiet rules too** is off.
- **Re-check now** checks all rules at once.
- Rules that fire are on top, the most severe first. Each has a mark: **Action** for red, **Watch** for amber, **Note** for info. A rule without a label is called **Alert**.
- Click a rule, or press Enter on it, to see **Open the rows behind this number**: the filtered list of records.
- The list starts with a few columns: the name, the fields of the rule, and the next ones of the table. To choose others, open it in the Designer, right-click it, choose **Settings** and pick the **Columns**. Each rule keeps its own list.

## Good to know

- The board only shows warnings. To send a message when something happens, use [automations](../automations/overview.md).
- A person sees only records that their role may read, so two people can see different numbers.
