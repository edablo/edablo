<!-- covers: view:route -->
<!-- settings: widgets/RouteMap/Config.jsx, widgets/RouteMap/RouteToolbar.jsx, widgets/RouteMap/StopList.jsx, widgets/RouteMap/index.jsx, widgets/RouteMap/routePrintState.js, widgets/RouteMap/useLocateStop.jsx -->
# Route map
A route map shows records as pins on a map and plans a driving route through them. People can change the order of stops and open the route in a navigation app.

![A delivery route with numbered stops](../../../screenshots/view-route.png)

Map data © OpenStreetMap contributors.

## When to use it
- Deliveries, service visits or pickups with addresses.
- You want a driving order, distance and time.
- You only want to see where your customers are.

## Add it
1. In **Add widget**, pick **Route map**. See [the designer](../designer.md). The tile **Route map (standalone)** is a different widget: see [map widget](../widgets/map.md).
2. Choose the table under **Data Source**, for example Deliveries.
3. On the **Display** tab, set **Address field**.
4. Set the **Start** of the run, for example your depot. A window opens: search for the address, pick a result or click the map, then press **Save**.
5. Make the widget taller, so that the map and the list of stops fit.

## Display settings
![The address and run settings of a route map](../../../screenshots/setup-route-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Table** | The table with the stops. In a data widget it is on the **Data Source** tab. Changing it clears **Address field** and **Pin label**. | not set |
| **Address field** | Where each record is. A location field stores the coordinates, so its pins appear at once. A text field also works and is marked "(text only)". Required. | **— select —** |
| **List rows with no address** | Counts records with an empty address and lists them under the map. Turn it off if a missing address is normal. | on |
| **Pin label** | The name of the stop on the map and in the list. | primary field |
| **Map shows** | **Pins and a driving route** joins the stops with a line. **Pins only** shows just the pins, without a start, an order or distances. | **Pins and a driving route** |

**Run** holds the settings of the driving route. They are not used with **Pins only**:

| Setting | What it does | Default |
|---|---|---|
| **Start** | The place where the run begins. You choose it in a window with a search box and a map. | not set |
| **End** | **Back to the start (round trip)**, **Another address** (type it below) or **Open — the run ends at the last stop**. | **Back to the start (round trip)** |
| **Opens in** | The order the map opens with: **Fast (shortest time)** or **Short (shortest distance)**. | **Fast (shortest time)** |
| **Manual order field** | A number field that stores your own order. With it, the map opens in **Manual**, and the order is visible in tables too. | **— none (designer keeps it with the page) —** |

The map itself:

| Setting | What it does | Default |
|---|---|---|
| **Base layer** | What is under the pins: a street map, satellite pictures or both. People can switch in the corner of the map. If the server has no satellite pictures, the setting is grey. | street map |
| **Pins** > **Group pins from** | Above this number of stops, pins that are close together become one bubble with a number. 0 means never. | 40 |

![A map with pins only, seven of them grouped in one bubble](../../../screenshots/setup-route-pins.png)

## Other tabs
- **Filters** choose which records go on the route, for example the deliveries of one day. See [filters](../designer/filters.md).
- **Interactions**: **Open record from the list (icon on each stop)** (on) and **Reorder stops (drag, Optimize list)** (on), each with roles. See [interactions](../designer/interactions.md).
- [Colours](../designer/colors.md) paint the pins and the stops in the list, with a legend.
- [User filters](../designer/user-filters.md) and [buttons](../designer/buttons.md) work as in other views.

## On the page
![The route toolbar and the stop list](../../../screenshots/daily-route-toolbar.png)

**Route mode** has three buttons: **Fast**, **Short** and **Manual**. Fast and Short calculate an order and save nothing.

- **Optimize list** has the hint "**Put the best order into your manual order, then adjust it by hand**". Choose by driving time or by distance.
- In **Manual**, drag a stop in the list: **Drag to change the order of the run**.
- Click a stop: **Click to show on the map**. The icon next to it is **Open the record**.
- The total of the run is **Road distance and driving time (OSRM)**. If the route service does not answer, or has no roads within 5 km of a stop or of the start, the map draws straight lines and says so.
- **Open in navigation** and **Open the whole run in Google Maps** send the stops to a navigation app. A long run is split into parts, because Google Maps takes at most 9 stops between the start and the end of one link. The links follow the mode that you see.
- Each part of the way shows its distance and its driving time. The driving time needs road data for the area; with straight lines there is only a distance.
- Every mode keeps its own run. If you look at **Fast** and go back to **Manual**, your order is still there.
- The first point is marked **Start**.

If the records changed after the order was saved, the map tells you how many stops are new and how many are gone:

| Button | What it does |
|---|---|
| **Fit new stops in** | Keeps your order and adds only the new stops, each at the place where it costs the least time. The hint reads **Keep the saved order and slot the new stops into their cheapest positions**. |
| **Start over, optimized** | Calculates a new order for all stops. The hint reads **Throw the saved order away and solve the run from scratch**. |

A note can also say **This run was saved with the widget and reopened as it was**. Then the order comes from the designer, not from a field.

### Stops that are not on the map
- The section `Not on the map (`n`)` lists addresses that have no coordinates. **Locate** looks one up. You see the result and confirm it. In a location field the coordinates are saved. You can undo it: the step starts with **Located** in the undo history in the top bar. With a text field the pin stays only until you reload the page.
- The section `No address (`n`)` lists records with an empty address. Use **Open the record to fill the address in**.

## Good to know
- One route can have up to 150 stops. With more, narrow the records with a filter.
- Without a manual order field, only a designer can reorder stops. That order is saved with the page and is the same for everybody.
- With a manual order field, the order is a normal number in each record. [Automations](../automations/overview.md) can read it.
- A stop opens its record only if a record layout is chosen on the **Interactions** tab.
