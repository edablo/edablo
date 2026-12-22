<!-- covers: view:record_detail -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/RecordDetailDisplayCfg.jsx -->
# Record detail
Record detail shows one record directly on the page, with the same layout as the record window. People read and edit its fields there.

![One employee record with linked bookings](../../../screenshots/view-record-detail.png)

## When to use it
- A page is about one record, such as company settings or "my day".
- People should see the details without opening a window.

## Add it
1. In **Add widget**, pick **Record detail**. See [the designer](../designer.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, pick the record source and the record layout.

## Display settings
![The Display tab with a pinned record](../../../screenshots/setup-record-detail.png)

| Setting | What it does | Default |
|---|---|---|
| **Record source** > **First of filter** | Shows the first record that passes the filter on the **Filters** tab. With no filter, it is the first record of the table. | chosen |
| **Record source** > **Pinned row** | Always shows the same record. | |
| **Pinned record** | Search and pick the record. Only for **Pinned row**. **Clear pinned record** removes the choice. | not set |
| **Record layout** | Which layout draws the record. Without one, the widget has nothing to draw. | not set |
| **+ New layout** | Creates a layout for this table and opens it. | |
| **Manage layouts** | Opens the list of layouts. See [record layouts](../designer/record-layouts.md). | |
| **Widget height** | **Auto** grows with the layout. **Fixed** scrolls inside the height you drag. **Fill** stretches to the bottom of the screen, where the page allows it. | **Auto** |

The view has no other tabs of its own. What people can do depends on the widgets in the layout: see [record card](../record-card/overview.md).

## Good to know
- To show each person their own record, use a condition with the current user on the **Filters** tab and leave **First of filter**. See [filters](../designer/filters.md).
- Editing follows the permissions of each field. The widget has no separate switch for editing.
- If the filter matches no record, the widget is empty.
