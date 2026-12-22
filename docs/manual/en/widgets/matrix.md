<!-- covers: widget:matrix -->
# Matrix

A Matrix places records as cards in a grid. Rows come from one field and columns from another.

![Matrix of equipment by category and yard](../../../screenshots/widget-matrix.png)

## When to use it

- To see items by two things at once, such as category and location.
- To move items from one group to another by dragging.

## Widget or view?

This widget and the [matrix view](../views/matrix.md) have the same settings and work the same way. The view is one of several views in a [data widget](../views/data-widget.md). The widget shows only the matrix.

## Add it

1. Add **Matrix** to the page (it may read **Matrix (standalone)**). See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**.
3. Under **Display**, choose **Rows** and **Columns**.

![The setup of the Matrix widget: categories in rows, yards in columns](../../../screenshots/setup-matrix-widget.png)

## Settings

| Tab | What you set there |
|---|---|
| **Data Source** | The **Table**. Changing it clears the fields on **Display**. |
| **Display** | **Rows** (a single select or link field), **Columns** (a single select field), **Card label**, **Card detail**, **Cards can be dragged between cells** with roles, and **Show a "None" row and column**. Each is explained in [matrix view](../views/matrix.md#settings). |
| **Sort** | **Cards inside a cell ordered by** and **Order**. |
| **Interactions** | **Open record on card click** (on) and the record layout. See [interactions](../designer/interactions.md). |
| **Filters**, **User Filters** | Which records are shown. See [filters](../designer/filters.md) and [user filters](../designer/user-filters.md). |
| **Colours**, **Buttons** | See [colours](../designer/colors.md) and [buttons](../designer/buttons.md). |
| **Title & frame**, **Access**, **Visible** | As in other widgets. See [widgets](../designer/widgets.md). |

## Good to know

- Dragging a card changes both fields of the record in one step. You can undo it.
- Dropping a card into "None" clears the field.
- Cards cannot be dragged with a finger. On a touch screen, a tap opens the record.
