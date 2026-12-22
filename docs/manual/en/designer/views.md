<!-- covers:  -->
<!-- settings: components/widgetConfig/ViewTabsBar.jsx, components/widgetConfig/RawViewConfig.jsx, widgets/viewTypes.js, widgets/ViewRouter.jsx -->
# Views

A view is one way to look at records. One data widget can hold many views of the same table. For example, the widget Bookings has a table for the office, a short list and a calendar for planning. People switch between them without leaving the page.

![The widget Bookings with its views in the open view switcher](../../../screenshots/setup-views-overview.png)

A change of a record in one view appears in all of them, because the records are the same.

Three things in edablo have the name view. Check which one you need:

| Where | What it is | Where to set it up |
|---|---|---|
| In a data widget on a page | Ways to show one table | This chapter |
| At the top of a page | [Page tabs](pages-and-menu.md#tabs-on-a-page): each has its own sections and widgets | Right-click on the tab |
| In **Workspace → Databases** | Saved settings of a table for the owner and other people who work on the data itself | [Below](#views-in-the-databases-screen) |

## The types

| Type | Shows records as | Good for |
|---|---|---|
| **Table** | [Rows and columns](../views/table.md) | Editing, long lists, totals |
| **Cards** | [A list of cards](../views/cards.md) | Phones, records with a picture |
| **Calendar** | [Items on days](../views/calendar.md) | Deliveries, visits |
| **Kanban** | [Columns by status](../views/kanban.md) | Work that moves through steps |
| **Timeline** | [Bars between two dates](../views/timeline.md) | Rentals, projects |
| **Gallery** | [Large pictures](../views/gallery.md) | Machines, products |
| **Tree** | [Levels that open](../views/tree.md) | Categories and subcategories |
| **Scheduler** | [Bars in a row for each person or machine](../views/scheduler.md) | Planning who does what |
| **Matrix** | [A board with two axes](../views/matrix.md) | Status by yard |
| **Route map** | [Pins and a planned drive](../views/route-map.md) | Deliveries of a day |
| **Production tree** | [Parts inside parts](../views/production-tree.md) | Assemblies with progress |
| **Record detail** | [One record as a full card](../views/record-detail.md) | A page about one record |

The [record card](../record-card/overview.md) offers three more types for a linked table: **Master detail**, **Pivot** and **Chart**. On a page these three are separate [widgets](widgets.md#the-widgets). A type with the word **soon** is not ready yet, and you cannot choose it.

## Add a view

1. In **Designer**, right-click the toolbar of the data widget and choose **Settings**.
2. Open the chapter **Views** and click **Add view**.
3. Pick a type. The new view has the name of its type and no settings of its own. The table, the fixed filters and the buttons are already there, because all views share them.
4. Double-click the name to change it.
5. Set up the view in the chapters of the second group, for example **Columns** or **Display**.
6. Switch **Users can switch** on. It is off in a new widget, so without this step users see only one view.

![Chapter Views of the widget Bookings with the menu of one view open](../../../screenshots/setup-views-tab.png)

## Manage views

Click a row to edit that view. The widget on the page shows the view that you edit.

| Control | What it does |
|---|---|
| **Drag to reorder** (dotted handle) | Changes the order in the list and in the switcher. |
| Name | Double-click to rename. **Enter** accepts, **Esc** cancels. An empty name shows as **Untitled**. |
| Star | Marks the view that users see first. |
| Open eye, **Visible to users** | Users can choose this view. Click to hide it. |
| Crossed eye, **Hidden from users** | Only designers see the view. Good for a view that is not finished. |
| **View options** (three dots) | Opens the menu below. |

| Menu **View options** | What it does |
|---|---|
| **Rename** | Type a new name in place. |
| **Set as default** | Users see this view first. The current one shows **Default view** instead. |
| **Duplicate** | Copies the view with all its settings. Change only what must be different. |
| **Delete view** | Click twice. The records stay. You cannot delete the last view. If you delete the default view, the first one in the list becomes the default. |

## Let users switch

| Setting | What it does | Default |
|---|---|---|
| **Users can switch** | On: an icon with a small arrow, "Switch view", appears in the toolbar of the widget. Off: people see only the default view. The setting appears when the widget has at least 2 views. | Off in a new widget |

The switcher needs at least 2 visible views.

### Which view a person sees

1. The view they chose last in this widget. It is remembered in this browser, for each widget separately.
2. If they never chose one, or it was deleted or hidden: the default view.
3. If the default view is hidden: the first visible one.

When switching is off, everybody sees the default view.

## Who sees which view

The views of one widget do not have their own roles. **Access** works for the whole widget. You have these options:

- **Different views for different roles.** Duplicate the widget. Leave one view in each copy, and give each copy its own roles under **Access**. Or make two [page tabs](pages-and-menu.md#tabs-on-a-page), because each tab has its own roles.
- **A view only for designers.** Hide it with the eye.
- **A view with fewer records.** A view cannot have its own fixed filter. Use [user filters](user-filters.md), which are set for each view, or a second widget.

Hiding a view does not protect its data. To keep a field or a table from a role, use [Permissions](../administration/permissions.md).

## Shared settings and settings of one view

| Shared by all views | Separate for each view |
|---|---|
| **Data Source**: the table | **Columns** |
| **Filters**: fixed conditions | **Sort**, **Grouping**, **Levels** |
| **Title & frame** | **Colours** |
| **Buttons** | **Display**: height, fields on a card, date field |
| **Access** | **User Filters** |
| **Visible** | **Interactions**: what people can click, drag and add |
| | **AI Extract** |

Two examples:

- You add a filter "Status is not Cancelled". It works in the table, the calendar and the board at once.
- You hide the column Deposit in the table view. The card of the board does not change.

If you choose another table under **Data Source**, the settings that use fields are cleared in every view.

Not every type has every chapter. See [Which chapters each widget has](widgets.md#which-chapters-each-widget-has).

## When a view needs attention

A yellow triangle in the corner of a widget means that a setting uses a field or an option that no longer exists. Only designers see it. Hover it to read "Configuration needs attention" and the list. The first word of each line tells you where to look:

| Word | Open this chapter |
|---|---|
| **Filter** | **Filters**, or **User Filters** of the view |
| **Sort** | The chapter **Sort** of the view |
| **Group** | The chapter **Grouping** of the view |
| **Stack by** | **Display** of the board: the field that makes the columns |
| **Calendar** | **Display** of the calendar: the date fields |
| **Chart** or **Summary** | **Metrics** or **Display**: the field that is counted or added |

Pick another field, or clear the setting. The triangle goes away.

## Views in the Databases screen

The table editor in **Workspace → Databases** has views too. They belong to the table, not to a page, and owners and designers see the tabs and the toolbar for them in **Databases**. They use the same row of names and the same menu **View options**. All of them are tables.

The toolbar above the table has one icon for each setting. A change is saved to the view that is open.

![Row height of a view in the Databases screen](../../../screenshots/db-view-settings.png)

| Icon | What it does |
|---|---|
| **Columns** | Shows, hides and orders the [columns](columns.md). |
| **Filter** | Limits the rows in this view to records that match. Conditions work as in [Filters](filters.md). |
| **Grouping** | Puts rows with the same value [together](grouping-sorting.md). |
| **Sort** | Sets the order of rows. |
| **Colours** | Colours rows or cells by [rules](colors.md). |
| **Row height** | How many lines a row shows: **Extra short** 1 line, **Short** 2, **Medium** 3, **Tall** 4, **Extra tall** 6. The default is **Extra short**. |

These views do not change your pages. For the rest of that screen, see [Tables](../database/tables.md).

## Good to know

- A new data widget starts with one view of the type that you picked.
- Views do not slow the page down. The panel loads only the view that is open.
- A type that is still being tested is shown only on the beta channel. Elsewhere, people see another visible view instead.
