<!-- covers: record:linked -->
<!-- settings: widgets/recordWidgets/LinkedViewWidget.jsx -->
# Linked records

This widget shows the records that are linked to the record you are looking at. You choose how they look, for example as a table, cards, a calendar or a chart.

![Linked bookings shown as a list with details beside it](../../../screenshots/linked-master-detail.png)

## When to use it

- An order has items, documents or payments that belong to it.
- People should add or remove links while reading the record.

## Add it

1. In the record layout designer, add the link field with the **+** button.
2. Open its setup and go to **Views**.
3. Add a view. The base **List** view is the plain [field](field.md#link-fields) and always stays.

## Views

![The views of a linked records widget with the menu of Add view open](../../../screenshots/card-linked-views.png)

| View | What it shows | Tabs in the setup |
|---|---|---|
| **Table** | Rows and columns. See [table](../views/table.md). | **Columns**, **Grouping**, **Sort**, **User Filters**, **Title & frame**, **Display**, **Colours**, **Interactions** |
| **Cards** | One card for each record, with levels. See [cards](../views/cards.md). | as for a table, but **Levels** instead of **Columns** |
| **Calendar**, **Kanban**, **Gallery**, **Tree**, **Matrix** | See [calendar](../views/calendar.md), [kanban](../views/kanban.md), [gallery](../views/gallery.md), [tree](../views/tree.md) and [matrix](../views/matrix.md). | **Sort**, **User Filters**, **Title & frame**, **Display**, **Colours**, **Interactions** |
| **Timeline**, **Scheduler**, **Route map** | See [timeline](../views/timeline.md), [scheduler](../views/scheduler.md) and [route map](../views/route-map.md). | the same without **Sort** |
| **Production tree** | See [production tree](../views/production-tree.md). | **User Filters**, **Title & frame**, **Display** |
| **Master detail**, **Pivot**, **Chart** | See [master detail](linked-master-detail.md), [pivot](linked-pivot.md) and [chart](linked-chart.md). | in their chapters |

**Users can switch** lets people change between your views. How to rename, hide or copy a view is in [data widget](../views/data-widget.md#the-views-tab).

## Settings

![The switches for linking and unlinking, and the picker filter](../../../screenshots/card-linked-interactions.png)

| Setting | What it does | Default |
|---|---|---|
| **Data Source** > **Linked field** | The link that supplies the records. | the field you added |
| **Data Source** > **Lookup field** | Records reached through a lookup. They can only be read: linking, adding, copying, deleting and importing are off. | |
| **Filters** | Limits which linked records are shown, for everyone. Users cannot change it. See [filters](../designer/filters.md). | none |
| **Interactions** > **Linked record** > **Link** and **Unlink** | Who may add and remove links, by role. | |
| **Interactions** > **Picker filter** | Press **Set filter** to limit what can be picked. | none |
| **Link picker** | How records look in the window where people pick one: a list or cards. | list |
| **Picker card** | For cards: **From view** uses the card of the current view, **Custom** lets you choose the content. | **From view** |
| **+ New record** and **AI suggest** | Work as on a [link field](field.md#link-fields). | |
| **Widget height** | **Auto** grows with the content. **Fixed** scrolls inside the height you drag. | **Auto** |

The other interactions of a view (add rows, delete, export and more) work as on a page: see [interactions](../designer/interactions.md).

## On the card

- The link button opens the window where you pick a record. If the field allows only one link, the button disappears once a record is linked.
- A record you create here is linked to the open record automatically.
- **Unlink** removes the link and keeps the record. Deleting a row removes the record itself.
- Linking and unlinking can be undone.
- With **Users can switch**, the button for changing the view is in the bar above the data. A table without columns has no bar, so switch on its columns first.
- A click opens the linked record if its table has a card layout that opens on row click.
- If the name of the widget is shown only as an information icon, the icon reads **Field label**.

## Good to know

- With no links, the widget says "No linked records".
- Views are not available on forms.
- Numbers about linked records: use [Stat](stat.md), [pivot](linked-pivot.md) or [chart](linked-chart.md).
