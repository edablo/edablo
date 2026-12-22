<!-- covers: view:tree -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/TreeDisplayCfg.jsx, components/widgetConfig/viewDisplayCfgs/SiblingSortCfg.jsx, widgets/Tree/index.jsx -->
# Tree
A tree shows records nested under their parent records. People open and close branches and search inside the tree.

![A tree of machines with their attachments](../../../screenshots/view-tree.png)

## When to use it
- Records have parts or sub-items: machines and attachments, categories and sub-categories.
- You want to read the structure, not many columns. For columns, use a [table with a parent field](table.md#rows-as-a-tree).

## Add it
1. In **Add widget**, pick **Tree**. See [the designer](../designer.md). The tile **Tree (standalone)** is a different widget: see [tree widget](../widgets/tree.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, set **Parent field**. It must be a link to the same table. If the table has no such link yet, add one in [Databases](../database/fields.md) first.

## Display settings
![The Display tab of a tree](../../../screenshots/setup-tree-display.png)

**Structure** says how the records are nested and how much is open:

| Setting | What it does | Default |
|---|---|---|
| **Parent field** | The link to the record above. Only links to the same table are on the list. Required. | **— select —** |
| **On open** | How much is open at first: **First level open**, **Everything open** or **All closed**. | **First level open** |
| **Show descendant counts** | Shows next to each parent how many records are below it. | on |

Also on this tab:

| Setting | What it does | Default |
|---|---|---|
| Card content | **Photo**, **Row 1 — big value** and more rows. See [cards](cards.md#what-a-card-shows). | primary field |
| **Widget height** | **Auto**, **Fixed** or **Fill**. See [widget height](../designer/widgets.md#widget-height). | **Auto** |
| **Row height** | From **XS** (one line) to **XL** (six lines). | **M** |

**Sort** tab: **Siblings ordered by** picks the field that orders records under the same parent. The default is **Row label (default)**. **Order** sets ascending or descending.

## Other tabs
- **Interactions**: **Open record on row click** (on), **Search the tree** (on), **Row height** (off, lets people change it for themselves) and [quick actions](cards.md#quick-actions). See [interactions](../designer/interactions.md).
- **User Filters**: tabs can show counts. See [user filters](../designer/user-filters.md).
- **Colours** colour the rows. See [colours](../designer/colors.md).
- The shared tabs are described in [data widget](data-widget.md).

## On the page
- The arrow before a record is **Expand** or **Collapse**. **Expand all** and **Collapse all** in the toolbar work on the whole tree.
- The toolbar also shows the number of top records and of all records.
- **Open the record** by clicking its row.
- The **Row height** button changes the height for you only. **Reset to default** returns to the designer's choice.
- Search looks at every field the row shows. It shows the matches and the path to them. Rows of the path are not matches, so they get no colour rule.

![Searching in a tree, with the Row height menu open](../../../screenshots/daily-tree-search.png)

## Good to know
- A record with no parent is a top record. So is a record whose parent is hidden by the **Filters** tab.
- User filters keep the matching records and all their parents.
- A record with two parents is shown under both.
- If records point at each other in a circle, the tree stops at the repeated record.
