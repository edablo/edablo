<!-- covers:  -->
<!-- settings: components/widgetConfig/GroupSortTabs.jsx, components/widgetConfig/GroupingRow.jsx, components/widgetConfig/GroupChipsEditor.jsx, components/ManualOrdersManager.jsx -->
# Grouping and sorting

Grouping puts records with the same value together under one header. Sorting decides the order. The designer sets the start for everybody. People can change it for themselves if you allow it.

![The table Fleet grouped by category and state, with subtotals](../../../screenshots/setup-grouping.png)

## Group records

1. Open the setup window and go to **Grouping**.
2. Click **Add grouping field** and pick a field. You can search the list.
3. Add more fields for groups inside groups. Drag them to change the order: the top one is the outer group.

You can group by every type of field, except password.

Each row has these controls:

| Control | What it does | Default |
|---|---|---|
| Direction | The order of the groups, for example A→Z or Z→A, 1→9 or 9→1. | Upwards |
| **Expanded** or **Collapsed** | If the groups are open when the page loads. The hint reads **Default: expanded — click to change** or **Default: collapsed — click to change**, so one click switches it. | **Expanded** |
| Bin | Ends the grouping by this field. | |

A field that is not shown as a column can still group. The row then has an icon with the hint **Hidden column in this view — its value shows in the group header**, which means that people still see the value.

If a field was deleted, its row turns yellow. Click **Remove** to take it out of the list.

When a list uses [levels](../views/cards.md), grouping waits. It comes back when you switch the levels off.

## Subtotals in group headers

The part **Subtotals** adds small numbers to each group header, for example the number of machines and the sum of their daily rates.

1. Click **Add subtotal**. It starts as **Records (count)**, the number of records in the group.
2. Open it to choose a column and a way to calculate.

A group header shows at most 6 subtotals.

| Setting | What it does | Default |
|---|---|---|
| **Column** | The field to calculate. With **— no column (count rows) —** it counts the records. | No column |
| **Aggregation** | Sum, average, smallest, largest, number of filled cells, and others. The list depends on the type of the field. | Sum for numbers, filled cells for other types |
| **Appearance** | An icon and a label for the number. | No icon |
| **Show label** | Writes the label next to the number. When it is off, people see the icon and the number, and the label when they hover. | On |
| **Access** | Holds **Visible to roles**: only the chosen roles see this number. The hint of the button is **Roles that see this subtotal**, and it only keeps the header tidy. To keep a value secret, limit the field itself. | All roles |
| **Rules** | Colours that depend on the number. A rule can also hide the number. | No rules |
| **Remove subtotal** | The bin. Deletes the number from the header. | |

Use the handle **Drag to reorder** to change the order. Screen readers call the same handle **Drag to reorder subtotal**, so it can be found by name.

## Sort records

1. Go to **Sort** in the setup window.
2. Click **Add sort field** and pick a field. Hidden fields work too.
3. Click the direction to turn it around.
4. Add a second field for records that are equal in the first. Drag to change which one comes first.

| Type of field | Upwards | Downwards |
|---|---|---|
| Text | A→Z | Z→A |
| Number | 1→9 | 9→1 |
| Date | earliest→latest | latest→earliest |
| Checkbox | no→yes | yes→no |
| Select | first→last, in the order of the options | last→first |

The server sorts the whole table, not only the rows on the screen. This is the order when the page opens. If **Sort** is on under [Interactions](interactions.md), people can choose another order for themselves.

## Arrange records by hand

A manual order lets people drag rows up and down. The order is saved and everybody sees it. Use it for a plan of the day or for priorities.

1. On the **Interactions** tab, switch on **Manual order**.
2. Under **Order**, choose which order to use. See [Interactions](interactions.md#manual-order).
3. To make a new order, click the gear **Manage manual orders**. Owners and designers can do it.

![Two manual orders of the table Deliveries](../../../screenshots/setup-manual-orders.png)

| Control | What it does |
|---|---|
| **Add manual order** | Adds an order. Type a name, for example "Route plan". |
| Round button, **Default manual order** | Marks the order that is used when a place does not name one. |
| **Delete manual order** | Deletes the order and its saved positions after a question. The records stay. |

Click **Save** to keep the changes. The panel then adds a number field to your table, which stores the positions. If you close the window without saving, it asks first.

A table can have several orders. On a record card, each linked list has its own order for each record.

## Good to know

- Sorting by a field and a manual order do not work together. When a person sorts by a column, the dragged order waits until they return to it.
- **Sort** > **Save as manual order** writes the current sort into the manual order. The same roles that may drag rows can use it. For an order with a name, a table on a page also needs **Bulk edit selected rows** switched on. With **Global (Baserow row order)**, it can move up to 200 rows at once.
- The PDF and the export keep the groups and the order.
- The calendar, the kanban board and the timeline have their own grouping on the **Display** tab.
