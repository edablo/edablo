<!-- covers: widget:map -->
# Route map

Route map puts a pin on the map for each address in your table. It can also plan a driving run through the stops.

![Map with numbered delivery stops and a stop list](../../../screenshots/widget-map.png)

Map data © OpenStreetMap contributors.

## When to use it

- To plan a day of deliveries or site visits.
- To see where your records are.

## Widget or view?

This widget and the [route map view](../views/route-map.md) have the same settings and the same map. The view is one of several views in a [data widget](../views/data-widget.md), and people can switch from it to a table or a calendar of the same records. The widget shows only the map.

## Add it

1. Add **Route map** to the page (it may read **Route map (standalone)**). See [Designer](../designer.md).
2. Choose the **Table** under **Data Source**, for example Deliveries.
3. Under **Display**, choose the **Address field**.
4. Set the **Start** of the run.

![The setup of the Route map widget](../../../screenshots/setup-map-widget.png)

## Settings

| Tab | What you set there |
|---|---|
| **Data Source** | The **Table**. Changing it clears **Address field** and **Pin label**. |
| **Display** | **Address field**, **List rows with no address**, **Pin label**, **Map shows**, **Run**, **Base layer** and **Group pins from**. Each is explained in [route map view](../views/route-map.md#display-settings). |
| **Interactions** | **Open record from the list (icon on each stop)** and **Reorder stops (drag, Optimize list)**, both on at first. |
| **Filters** | Which records go on the map. See [filters](../designer/filters.md). |
| **User Filters** | Filters for people, for example the day of delivery. See [user filters](../designer/user-filters.md). |
| **Colours** | Rules that paint the pins and the stop list. See [colours](../designer/colors.md). |
| **Buttons** | Action buttons. See [buttons](../designer/buttons.md). |
| **Title & frame**, **Access**, **Visible** | As in other widgets. See [widgets](../designer/widgets.md). |

What people can do on the map is in [route map: on the page](../views/route-map.md#on-the-page).

## Good to know

- One route can have up to 150 stops.
- Without a **Manual order field**, only a designer can reorder stops.
- Addresses without coordinates appear under "Not on the map". **Locate** finds them. You confirm before anything is saved.
- To open the record of a stop, choose a record layout in the setup.
