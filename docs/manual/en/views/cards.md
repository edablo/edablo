<!-- covers: view:list -->
<!-- settings: components/widgetConfig/NumberProgressCfg.jsx, components/widgetConfig/viewDisplayCfgs/CardContentCfg.jsx, components/widgetConfig/viewDisplayCfgs/Slot2FieldsCfg.jsx, components/widgetConfig/viewDisplayCfgs/ListLevelsCfg.jsx, widgets/ListView/LevelsTree.jsx, widgets/ListView/index.jsx -->
# Cards
Cards show each record as one card in a vertical list. A card has a photo, a big title and a few chosen fields. It can also show linked records as levels.

![A list of hand-over cards](../../../screenshots/view-list.png)

## When to use it
- People use a phone or a tablet.
- A few fields per record are enough.
- You want to move from one record to its linked records, for example from a customer to its bookings and invoices.

## Add it
1. In **Add widget**, pick **Cards**. See [the designer](../designer.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, pick the fields for the card.

## What a card shows
![The Display tab with the content of a card](../../../screenshots/setup-cards-content.png)

The same settings build the cards of a [tree](tree.md), of a [kanban board](kanban.md), of [linked records](../record-card/linked.md) and the list of a [master detail](../widgets/master-detail.md).

| Setting | What it does | Default |
|---|---|---|
| **Photo** | The attachment field with the picture, also one looked up from a linked table. **(none)** shows no picture. | **(none)** |
| **Left** / **Right** | The side of the card where the picture stands. | **Left** |
| **Remove** | Takes the picture off the card. The files in the records stay. | |
| **Row 1 — big value** | The title of the card, in large text. | **(none)** |
| **Rows 2–3 — labels + values** | More fields under the title, each with its name. Press **+ add field**, pick a field, then drag it to its place. | empty |
| Own label | Type it in the box next to the name of the field. It changes only this card. | field name |
| **Show as** (number fields) | **Value**, **Bar** or **Bar + value**. A bar has its own **Bar colour** and a maximum, **Bar max**. An empty maximum uses the one set in the field, or 100. | **Value** |
| **Widget height** | **Auto** grows with the content up to the height of the screen. **Fixed** uses the height you drag at the bottom edge and scrolls inside. **Fill** stretches to the bottom of the screen, where the page allows it. | **Auto** |

If nothing is chosen, the card shows the primary field. If a field on the card was deleted from the table, its line in the setup is crossed out and marked "(removed)". With the mouse over it you read **This field no longer exists** or **This field no longer exists — remove it.** Press the bin to take it off the card.

## Levels
With levels, each card opens to show the records linked to it, and those open again. Example: Customers, then their Bookings, then the Invoices of each booking.

![Levels: customers, their bookings and invoices](../../../screenshots/setup-cards-levels.png)

1. Open the **Levels** tab and turn on the levels.
2. Press **+ Add level** and choose the **Link field** that leads to the next table.
3. Set the card of that level.

| Setting | What it does | Default |
|---|---|---|
| Levels switch | Shows linked records under each card. Grouping is off while it is on. | off |
| **+ Add level** | Adds one level below the last one. A list can have 5 levels, the first one included. | |
| **Level** | One block for each table. The arrow (**Collapse level** / **Expand level**) folds its settings. | |
| **Link field** | The link from the level above. Before you choose, it reads **— pick a link field —**. Changing it clears the levels under it. | not set |
| Filter | Narrows the records of this level, for everybody. See [filters](../designer/filters.md). | none |
| Open in | The record layout that a click on this card opens. Empty means the card does not open. | empty |
| Card | Photo, row 1 and rows 2 and 3 for this level, as in the table above. | primary field |
| **Remove level** | Deletes the last level. Remove levels from the bottom up. | |
| **Hide empty branches** | Hides cards that have no linked records below them. Cards of the last level always stay. | off |

The list of link fields leaves out links that lead straight back to the level above. Levels also work in the cards of [linked records](../record-card/linked.md) on a record card, but not in a [master detail](../widgets/master-detail.md).

## Other tabs
- **Grouping** puts cards under headers. See [grouping and sorting](../designer/grouping-sorting.md).
- **Sort** sets the order of the cards.
- **User Filters** adds tabs and dropdowns. See [user filters](../designer/user-filters.md).
- **Colours** colours the cards. See [colours](../designer/colors.md).
- **AI Extract** fills records from a file. See [AI extract](../designer/ai-extract.md).
- **Interactions**: **Open record on card click** (on), the tools in the toolbar (**Search**, **Sort**, **Filter**, **Group**, **Save own filters**), and **Add row**, **Create record**, **Duplicating rows** and **Deleting rows**. See [interactions](../designer/interactions.md).
- The shared tabs are described in [data widget](data-widget.md).

### Quick actions
On the **Interactions** tab you can give a card up to two quick actions, **Swipe left** and **Swipe right**. The same settings exist in [kanban](kanban.md), [gallery](gallery.md) and [tree](tree.md).

![Two quick actions: one moves a date, one sets a status](../../../screenshots/setup-cards-quick-actions.png)

| Setting | What it does |
|---|---|
| Action | **(none)**, **Set a value** (writes one value to one field), **Postpone (date)** (moves a date), **Open a form** (adds a record in any table) or **Open this record** (shows the record in the layout you choose). |
| Field and value | The field to change, and for **Set a value** the new value. |
| **Also write today into** | Only for **Set a value**: a date field that gets today's date in the same step. Example: **Not wanted** sets the status and writes down the day of the answer. |
| **Off when it is already** | Only for **Set a value** on a status: the values at which the button is switched off. Example: **Start** on an order that is already packed. |
| Table and form | For **Open a form**. If the form has a link to the table of the card, the card is filled in there. Example: **Hand over** on a booking opens the hand-over form with that booking in it. |
| Record layout | For **Open this record**. Make a short layout with only the fields people fill in at that moment, for example **Take back**. |
| Icon and label | How the action looks. Without both, the button describes the change by itself. |
| **Show as buttons** | **On hover (computer)** shows small buttons when the mouse is over a card. **Always, on a phone too** puts the buttons in a strip under each card, so nobody has to know the swipe. **Never** leaves only the swipe. |

After an action that changes a field, an undo button stays on screen for a few seconds.

How people use them:

- **On a touch screen**, swipe the card. The action shows behind it. Swipe at least about a third of the card, then let go. If you let go earlier, nothing happens. A swipe that starts at the very edge of the screen does not count.
- **With a mouse**, hover the card. The buttons appear in its bottom right corner. If the buttons are always shown, they stand under the card, for the mouse and for the finger. A button that would change nothing is pale.
- **Postpone (date)** counts from today, not from the date in the record.
- If the card no longer meets the filter after the change, it leaves the list.

## On the page
- Click a card to open the record. Right-click a card, or hold a finger on it, to open its menu: duplicate, insert, copy and delete, as far as you are allowed.
- With grouping, a line above the list shows the number of groups and records. **Expand all** and **Collapse all** open and fold every group. Click a group header to fold one group.
- **Add row** is the plus under the list. It shows when adding rows is allowed.
- With levels, the arrow on a card reads **Expand** or **Collapse**. The number next to it is how many linked records there are.

## Good to know
- A click opens a record only if a record layout is set.
- Levels load when you open a branch. Open branches are remembered in your browser.
- A branch without records reads "No linked records".
