<!-- covers: widget:master_detail -->
<!-- settings: components/widgetConfig/MasterDetailConfig.jsx, widgets/MasterDetail/index.jsx -->
# Master detail

Master detail shows a list of records on the left and the selected record on the right. You can work through records without leaving the page.

![List of hand-overs with the selected one opened beside it](../../../screenshots/widget-master-detail.png)

## When to use it

- To review or fill in records one after another.
- When the page is mainly about one table.

## Add it

1. Add **Master detail** to a section. See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**, for example Customers.
3. Under **Display**, choose the **Record layout (right pane)**.

## Display settings

![The Display tab of a master detail](../../../screenshots/setup-master-detail-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Data Source** > **Table** | The table of the list. Changing it resets the list settings and the layout. | not set |
| **Panes** > **Record layout (right pane)** | What the right side shows. A layout without a name is listed as **Untitled**. Without a layout, the right side stays empty. | not set |
| **Manage layouts** | Opens the list of layouts. See [record layouts](../designer/record-layouts.md). | |
| **+ New layout** | Creates a layout for this table and opens it. | |
| **List width (px)** | The width of the left side, from 200 to 800. | 360 |
| **Widget height** | **Auto**, **Fixed** or **Fill**. See [widget height](../designer/widgets.md#widget-height). | **Auto** |
| Cards | The content of the list: **Photo**, **Row 1 — big value** and more fields. See [what a card shows](../views/cards.md#what-a-card-shows). | primary field |

## Other tabs

- **Filters**, **Grouping**, **Sort** and **Colours** shape the list. See [filters](../designer/filters.md), [grouping and sorting](../designer/grouping-sorting.md) and [colours](../designer/colors.md).
- **User Filters** adds tabs and dropdowns above the list. See [user filters](../designer/user-filters.md).
- **Interactions**: what people can do in the list: **Search**, **Sort**, **Filter**, **Group**, **Save own filters**, **Add row**, **Create record**, duplicating and deleting rows. **Open record on card click** (on) opens the **Layout** you choose. There are also [quick actions](../views/cards.md#quick-actions). See [interactions](../designer/interactions.md).
- **Buttons**, **Title & frame** and **Access** work as in other widgets. There is no **Visible** tab.

What people can edit on the right depends on the widgets of the record layout. See [record card](../record-card/overview.md).

## On the page

- On a wide screen, the first record is selected when the page opens.
- The selected record is part of the page address. You can copy the address and send it, and the other person sees the same record.
- A click on a linked record on the right opens it in a window above the page. Close the window to return to the same record. If you pick another record in the list, such windows close by themselves.
- On a phone, you see the list first. A tap opens the record in its place, and **Back to list** returns.

![Master detail on a phone: an open handover with Back to list above it](../../../screenshots/daily-master-detail-phone.png)

## Good to know

- A search or a filter that hides the selected record in the list does not close it. It stays on the right until you pick another one.
- If you delete the selected record, the first record of the list is selected instead. With an empty list the right side reads "No records to display".
- A PDF of the page contains the selected record in its layout, not the list.
- For the records linked to one record, use [master detail on a card](../record-card/linked-master-detail.md).
