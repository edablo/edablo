<!-- covers: linked:master_detail -->
<!-- settings: widgets/LinkedMasterDetail.jsx -->
# Master detail

Master detail shows the linked records as a list on the left. The record you select opens on the right, using a record layout of its table.

![A list of bookings with the selected one shown beside it](../../../screenshots/linked-master-detail.png)

## When to use it

- People go through many linked records one after another.
- You do not want to open a new card for each one.

## Add it

1. Design a record layout for the linked table. See [Record card](overview.md).
2. Add the link field to the card. See [Linked records](linked.md).
3. In **Views**, add a **Master detail** view.
4. In **Display**, pick the **Record layout (right pane)**.

## Settings

![The setup of a master detail of handovers on a card](../../../screenshots/card-linked-md-setup.png)

| Setting | What it does | Default |
|---|---|---|
| **Record layout (right pane)** | What the right side shows. With no layout picked, nothing is shown there. | not set |
| **Manage layouts** | Opens the list of layouts to add or change one. | |
| **List width (px)** | The width of the list, from 200 to 800. It never takes more than 55% of the widget. | 300 |
| **Widget height** > **Auto** | The widget is as tall as the layout on the right. The list scrolls inside. | chosen |
| **Widget height** > **Fixed** | Drag the bottom edge to set the height. It starts with 480 px. | |
| Card content | What each record in the list shows. See [what a card shows](../views/cards.md#what-a-card-shows). | primary field |

The tabs **Sort**, **Grouping**, **User Filters**, **Colours**, **Interactions** and **Title & frame** shape the list. They work as in [master detail](../widgets/master-detail.md#other-tabs) on a page.

## On the card

- Click a record in the list to show it on the right.
- On a narrow screen only one side is visible. **Back to list** returns from the record.

## Good to know

- The right side is for reading and using the record. Change its design with **Manage layouts**.
- A master detail inside a master detail shows only its list.
