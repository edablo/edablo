<!-- covers: view:kanban -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/KanbanDisplayCfg.jsx, widgets/Kanban/GroupByPopover.jsx, widgets/Kanban/boardModel.js, widgets/Kanban/index.jsx -->
# Kanban
A kanban board shows records as cards in columns. Each column is one value of a single select field, such as a status. Drag a card to another column to change that value. While you drag, a dashed placeholder shows where the card will land and the other cards move apart. Press Escape or drop outside the board to cancel.

![A board of bookings by status](../../../screenshots/view-kanban.png)

## When to use it
- Records move through stages.
- People need to see how much work is in each stage.

## Add it
1. In **Add widget**, pick **Kanban**. See [the designer](../designer.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, pick the field in **Stack by**.

## Display settings
![The Display tab of a kanban board with lanes by transport](../../../screenshots/setup-kanban-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Widget height** | **Auto** grows to the tallest column. **Fixed** keeps the height you drag (480 px at first), and taller columns scroll. | **Fixed** |
| **Stack by** | The single select field that makes the columns. | **(auto: first single select)** |
| **Group rows by** | Splits the board into horizontal lanes, one for each value of a second field. Any field except an attachment works. | **(none — single axis)** |

**Board** has four switches:

| Setting | What it does | Default |
|---|---|---|
| **Uncategorized stack** | Adds a column for records with no value in the stack field. | on |
| **Hide empty stacks** | Hides columns without cards. | off |
| **Show empty lanes** | Keeps lanes that have no cards. Only with **Group rows by**. | off |
| **Record count** | Shows the number of cards in each column header. | on |

**Columns** lists the values of the stack field. Drag a value to change the order of the columns. The eye switches between **Show column** and **Hide column**. **Reset** has the hint **Reset to the field's option order** and brings back the order from the field. Your order stays when an option gets a new name. New options are added at the end.

### The card
![The content of a kanban card](../../../screenshots/setup-kanban-card.png)

| Setting | What it does | Default |
|---|---|---|
| **Photo (top of card)** | A picture across the top of the card: an attachment field, or one looked up from a linked table. **Remove** takes it away. | **(none)** |
| **Row 1 — big value** | The title of the card. | **(primary field)** |
| Rows 2 and 3 | More fields with their names. They work as described in [cards](cards.md#what-a-card-shows). | empty |

## Other tabs
- **Sort**: the order of cards in a column. See [grouping and sorting](../designer/grouping-sorting.md).
- [User filters](../designer/user-filters.md) and [colours](../designer/colors.md) work as in other views.
- **Interactions** has the switches below. Each can be limited to roles. See [interactions](../designer/interactions.md).
- The shared tabs are described in [data widget](data-widget.md).

| Interaction | What people can do | Default |
|---|---|---|
| **Drag cards between stacks** | Change the status by dragging. | on |
| **Card sorting** | Change the order of cards inside a column. | on |
| **Collapse stacks** | Fold a column to a narrow strip. | on |
| **Open record on card click** | Open the record. Needs a record layout. | on |
| **Viewer toolbar**: **Search**, **Filter**, **Group** | Tools above the board. | on |
| Quick actions | One or two buttons on each card. See [quick actions](cards.md#quick-actions). | none |

## On the page
![The menu that sorts one column](../../../screenshots/daily-kanban-column-menu.png)

- **Search** looks in the fields that are shown on the cards.
- **Group by** opens **Group by (your session)**. There you can pick another **Stack field (columns)** and another **Swimlane field (rows)**, or **None** for no lanes. A table without a suitable field shows **(no single-select fields)**. **Reset to default** returns to the designer's choice.
- **Sort column** in a column header sorts one column by a field on the card, **Ascending** or **Descending**. **Reset to default** removes it.
- **Collapse stack** folds a column. Click the folded column to open it. Its hint reads `Expand "` followed by the column name.
- Cards without a value are in the column **Uncategorized**.
- **Reset view** undoes your own changes. Its hint says: **Reset your view (search, filters, grouping, column sort and order) to the designer default**.
- A designer can change columns on the board itself: **Drag to reorder this column** on a column header, or **Hide this column (designer)**.

## Good to know
- Drop a card on **Uncategorized** to clear the value.
- You can also drop a card on a folded column.
- Press Ctrl+Z to undo a move. A move to another column and another lane at once is one step. If a change is refused, the card goes back.
- On a phone, hold your finger on a card for half a second to drag it.
- The order of cards you arrange by hand and the folded columns are remembered only in your browser. Search, filters, grouping and column sort last until you close the browser tab.
- Dragging a card to another lane also changes the lane field. This works only if the lane field is a single select.
- If the table has no single select field, or the stack field was deleted, the board shows a message instead of columns.
