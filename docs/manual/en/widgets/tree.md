<!-- covers: widget:tree -->
<!-- settings: widgets/Tree/Config.jsx -->
# Tree

A Tree shows records that sit inside other records, such as machines and their attachments. You can open and close each branch.

![Tree of machines with their attachments](../../../screenshots/widget-tree.png)

## When to use it

- For parts, sub-parts, categories and other parent and child data.

## Widget or view?

This widget and the [tree view](../views/tree.md) have the same settings and work the same way. The view is one of several views in a [data widget](../views/data-widget.md). The widget shows only the tree.

## Add it

1. Add **Tree** to the page (it may read **Tree (standalone)**). See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**.
3. Under **Display**, choose the **Parent field**: a link to the same table.

![The setup of the Tree widget](../../../screenshots/setup-tree-widget.png)

## Settings

| Tab | What you set there |
|---|---|
| **Data Source** | The **Table** with the records. |
| **Display** | The content of a row, **Parent field**, **On open**, **Show descendant counts**, **Widget height** and **Row height**. Each is explained in [tree view](../views/tree.md#display-settings). |
| **Sort** | **Siblings ordered by** and **Order**. |
| **Interactions** | **Open record on row click** (on), **Search the tree** (on), **Row height** (off) and [quick actions](../views/cards.md#quick-actions). |
| **Filters**, **User Filters** | Which records are shown. See [filters](../designer/filters.md) and [user filters](../designer/user-filters.md). |
| **Colours**, **Buttons** | See [colours](../designer/colors.md) and [buttons](../designer/buttons.md). |
| **Title & frame**, **Access**, **Visible** | As in other widgets. See [widgets](../designer/widgets.md). |

## Good to know

- A record with no parent is at the top level.
- If a filter hides a parent, its children move to the top level.
- With user filters, a match stays together with all its parents.
