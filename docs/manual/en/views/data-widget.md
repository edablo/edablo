<!-- covers: widget:data -->
# Data widget and its views
One widget can show the same table in several ways. For example, a table, a kanban board and a calendar of the same records. People switch between these views inside the widget.

![One table shown as a timeline](../../../screenshots/view-timeline.png)

## When to use it
- People need the same records in different shapes.
- You want one place on the page, not several widgets with the same data.
- All views should share the same data and the same base filter.

## Add it
1. In **Add widget**, pick the view you want first, for example **Table**. See [the designer](../designer.md).
2. In the widget setup, choose the table under **Data Source**.
3. Open the **Views** tab and press **+ Add view**.
4. Pick the view type and set it up. A new view gets a simple name, for example "List" for cards or "Grid" for a table. You can rename it.

## The Views tab
![The Views tab with three views and the menu of one view](../../../screenshots/setup-data-widget-views.png)

| Control | What it does |
|---|---|
| **+ Add view** | Adds a view of the type you pick. It starts with the same table and base filter. |
| Drag a view | Changes the order in the switch menu. |
| The eye | **Visible to users** or **Hidden from users**. A hidden view stays in the setup. |
| **View options** > **Rename** | Changes the name. A double click on the name does the same. |
| **View options** > **Set as default** | The view the widget opens with. |
| **View options** > **Duplicate** | Copies the view with all its settings. |
| **View options** > **Delete view** | Removes the view. The last view cannot be deleted. |
| **Users can switch** | Lets people change the view on the page. Appears when there is more than one view. |

More about views: [views in the designer](../designer/views.md).

## Shared by all views
| Tab | What it holds |
|---|---|
| **Views** | The list above. |
| **Data Source** | The table. Changing it resets filters and settings that use its fields. |
| **Filters** | Conditions that narrow the records in every view. People cannot switch them off. See [filters](../designer/filters.md). |
| **Title & frame** | Title, description, frame and background. See [widgets](../designer/widgets.md). |
| **Buttons** | Action buttons on the widget. See [buttons](../designer/buttons.md). |
| **Access** and **Visible** | Who sees the widget, and when. See [visibility](../designer/visibility.md). |

## Set for each view
The tabs of the current view stand under the name of that view. At the top of each of them you read **This view:** and the name. Tabs that a view does not use stay on the list in grey.

| View | Tabs |
|---|---|
| [Table](table.md) | **Columns**, **Grouping**, **Sort**, **User Filters**, **Display**, **Colours**, **Interactions**, **AI Extract** |
| [Cards](cards.md) | **Grouping**, **Levels**, **Sort**, **User Filters**, **Display**, **Colours**, **Interactions**, **AI Extract** |
| [Gallery](gallery.md) | **Grouping**, **Sort**, **User Filters**, **Display**, **Colours**, **Interactions** |
| [Calendar](calendar.md), [Kanban](kanban.md), [Tree](tree.md), [Matrix](matrix.md) | **Sort**, **User Filters**, **Display**, **Colours**, **Interactions** |
| [Timeline](timeline.md), [Scheduler](scheduler.md), [Route map](route-map.md) | **User Filters**, **Display**, **Colours**, **Interactions** |
| [Production tree](production-tree.md) | **User Filters**, **Display** |
| [Record detail](record-detail.md) | **Display** |

## On the page
People switch views with a small button with an arrow in the widget toolbar. It shows only when there is more than one visible view and **Users can switch** is on.

![Switching between the views of one widget](../../../screenshots/daily-data-widget-switch.png)

## Good to know
- Charts and pivot tables are separate widgets. See [chart](../widgets/chart.md) and [pivot](../widgets/pivot.md). On a record card they are views of [linked records](../record-card/linked.md).
- Access is set for the whole widget, not for a single view.
