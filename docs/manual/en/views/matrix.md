<!-- covers: view:matrix -->
<!-- settings: widgets/Matrix/Config.jsx, widgets/Matrix/index.jsx, components/widgetConfig/viewDisplayCfgs/SiblingSortCfg.jsx -->
# Matrix
A matrix places records in a grid made of two fields: one for rows and one for columns. Drag a card to another cell to change both values at once.

![Machines by category and yard](../../../screenshots/view-matrix.png)

## When to use it
- You want to see records by two things at once, such as category and yard.
- Empty cells matter to you.

## Add it
1. In **Add widget**, pick **Matrix**. See [the designer](../designer.md). The tile **Matrix (standalone)** is a different widget: see [matrix widget](../widgets/matrix.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Rows** and **Columns**.

## Settings
![The Display tab of a matrix](../../../screenshots/setup-matrix-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Table** | The table whose records become cards. In a data widget it is on the **Data Source** tab. Changing it clears the fields below. | not set |
| **Rows** | One row for each value. A single select field or a link field. Required. | not set |
| **Columns** | One column for each option of a single select field. Required. | not set |
| **Card label** | The main text of a card. | primary field |
| **Card detail** | A second, smaller text on the card. | none |

**Board** holds the rules for moving cards and for empty values:

| Setting | What it does | Default |
|---|---|---|
| **Cards can be dragged between cells** | Lets people move cards with the mouse. | on |
| **Roles that can drag cards** | Limits dragging to the roles you tick. No ticks means everybody who may edit the records. | everybody |
| **Show a "None" row and column** | Adds a row and a column for records that have no value. | on |

**Sort** tab:

| Setting | What it does | Default |
|---|---|---|
| **Cards inside a cell ordered by** | The field that orders the cards in one cell. | **Row label (default)** |
| **Order** | Ascending or descending. | ascending |

![The Sort tab of a matrix](../../../screenshots/setup-matrix-sort.png)

## Other tabs
- **Interactions**: **Open record on card click** (on) and the record layout it opens. See [interactions](../designer/interactions.md).
- [Filters](../designer/filters.md), [user filters](../designer/user-filters.md), [colours](../designer/colors.md) and [buttons](../designer/buttons.md) work as in other views.

## On the page
- The numbers in the row and column headers are counts of cards.
- Drag a card to another cell. A move is one change, so one undo brings it back.
- Dropping a card in **None** clears that field.
- A click without moving opens the record. With the keyboard, go to a card with Tab and press Enter or Space.

## Good to know
- If a record links to several rows, its card appears in each of them.
- On a touch screen, a tap opens the record. Cards cannot be dragged with a finger.
- New records cannot be added in the matrix. Use a [button](../designer/buttons.md) or a table next to it.
