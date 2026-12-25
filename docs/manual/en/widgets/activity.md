<!-- covers: widget:activity -->
<!-- settings: widgets/Activity/Config.jsx, widgets/Activity/activityModel.js, widgets/Activity/index.jsx -->
# Activity

Activity is a feed of recent changes in your tables. It shows who changed what and when.

![List of recent changes](../../../screenshots/widget-activity.png)

## When to use it

- To follow what your team changes.
- To check recent edits without opening each record.

## Add it

1. Add **Activity** to the page. See [Designer](../designer.md).
2. Under **Data Source**, tick the **Tables to watch**, for example Bookings and Invoices.

## Settings

![The Data Source tab of the Activity widget with four tables ticked](../../../screenshots/setup-activity-data.png)

**Data Source**

| Setting | What it does | Default |
|---|---|---|
| **Tables to watch** | Only changes in the ticked tables are listed. | none |
| **How far back** | **Today** means the last 24 hours. **Last 7 days** and **Last 30 days** go further back. | **Last 7 days** |
| **How many entries** | The length of the list, from 1 to 200. | 50 |
| **What counts as activity** > **Show records created, deleted and restored — not only field changes** | Off leaves only changes of values in existing records. | on |
| **Only this person (optional)** | Type the full name or the sign-in e-mail of one person to see only their changes. The name is better: the setting is part of the page, so an e-mail in it reaches everybody who opens the page. | empty, everybody |

**Interactions** > **Opening a record**: nothing to choose here. A click on an entry opens the record in the layout assigned to the row-click of its own table (set under **Record layouts**, for each table). An entry from a table with no layout assigned cannot be clicked.

![The layout that opens from an entry](../../../screenshots/setup-activity-interactions.png)

**Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md) and [visibility](../designer/visibility.md).

## On the page

- The newest change is on top. Each entry shows the person, the kind of change, the time, and each changed field with its old and new value.
- An entry for a created, deleted or restored record shows the filled fields of the record, without fields that were deleted since. There is no old value to compare with.
- A save that left every value as it was is not listed.
- The list does not update by itself. Press **Refresh** to load new changes.

## Good to know

- Fields your role may not read show as changed, without the value.
- Administration events are not shown.
- Leave **What counts as activity** on in most cases. A large part of what happens in a table is records that arrive and leave.
- For older creations and deletions, the fact is kept but not the content.
- Each table opens its own layout. With several tables ticked, each entry uses the layout of its table.
- With a filter for one person, the list shows that person's newest entries, also when others changed much more.
