<!-- covers: linked:pivot -->
# Pivot

Pivot sums up the linked records in a small table. Each row is a group, for example a month, and each column is a figure you choose.

![A table of bookings and invoiced amounts per month with totals](../../../screenshots/linked-pivot.png)

## When to use it

- You want totals per month, status or person for one record.
- A customer card should show turnover over time.

## Add it

1. Add the link field to the card. See [Linked records](linked.md).
2. In **Views**, add a **Pivot** view.
3. On the **Metrics** tab, choose the row **Field** and press **Add metric**.

## Settings

The settings are the same as in the [pivot widget](../widgets/pivot.md). Only the linked records of the open record are counted.

![The setup of a pivot of invoices per month on a card](../../../screenshots/card-linked-pivot-setup.png)

| Tab | What you set there |
|---|---|
| **Metrics** > **Rows** | **Field**: what the rows are grouped by. For dates also **Date grouping**, **Fill empty periods**, **From** and **To**. **Order** says which row is first. |
| **Metrics** > **Metrics (columns)** | For each column **Label**, **Aggregate**, **Value field**, **Prefix**, **Suffix**, **Decimal places**, **Separator**, **Filter (this column only)** and **Visible to**. |
| **Grouping** | **Add grouping field**, **Sort groups by** (**Name** or **Value**) and **Filter groups**. |
| **User Filters** | Filters for readers. See [user filters](../designer/user-filters.md). |
| **Display** | **Widget height**: **Fixed** or **Auto (fit content)**, and **Reset column widths (fit to widget)**. |
| **Interactions** | **Export (CSV / XLSX)** and **Export PDF**, each with roles. |
| **Title & frame** | Title, description and frame. |

## Good to know

- A total row appears at the bottom of the table.
- **Filters** of the widget apply to all columns.
