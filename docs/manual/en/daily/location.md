<!-- covers:  -->
<!-- settings: components/LocationEditor.jsx, components/MapPicker.jsx -->
# Location and maps

A location field holds an address and a pin on the map, for example the place of a delivery. The route planner and the map need the pin. The driver reads the address.

A text field becomes a location with one switch. See [Location: a text field with a map](../database/field-display.md#location-a-text-field-with-a-map).

## What a cell shows

| Icon | Meaning |
|---|---|
| Pin | The place has a point on the map. |
| Text | There is only an address. The place does not appear on maps and routes. |

## Set a place

![Location window with the address search and the map](../../../screenshots/daily-location-window.png)

1. Click the cell. The window **Location** opens.
2. Type at least 3 letters of the address. Up to 5 suggestions appear. Click one, or press **Enter** for the first one.
3. Check the pin. Drag it, or click the map, to put it at the gate or the right entrance.
4. Check the text in **Address (shown to the driver)**.
5. Click **Save**. The hint is **Save to the field**. If nothing is different, it says **Nothing changed**.

**Cancel** or **Close** leaves the place as it was. If you typed an address, the panel asks first: **Keep editing** returns to the window, **Discard** throws the text away.

## All parts of the window

| Part | What it does |
|---|---|
| Search box | Finds an address. The addresses come from OpenStreetMap, with the names of countries in the language of your panel. |
| **Coordinates (lat, lng)** | You can paste coordinates into the search box, for example 52.2297, 21.0122. A line appears with **Put pin here**. |
| Mark "street" on a suggestion | **Building not on the map, pin on the street**. Move the pin to the right place yourself. |
| Map | **Click the map or drag the pin** to set the place. Where the pin cannot be dragged, the hint is **Click the map to move the pin**. |
| Map, Satellite, Satellite + labels | Change the picture of the map. The panel remembers your choice. The satellite picture appears only if your server has a key for it. When the pictures of the day are used up, you see the normal map until midnight. |
| **My location** | **Put the pin where this device is**. The browser asks for permission. Useful on a phone, when you stand at the place. |
| **Address (shown to the driver)** | The text that people read. You can add a flat or a gate, for example "Main St 24/10, City". The pin does not move when you change it. |
| **Use** | If the map has another address for this pin, you see it here. Click to take it over. |
| **Remove pin** | Removes the point and keeps the address. The place then does not appear on routes. |
| **Open in Google Maps** | Opens the place in a new tab, for example to drive there. |
| **Delete location** | Empties the field. The button changes to **Click again to delete**. |
| Corner, **Drag to resize the panel** | Changes the size of the window. |

## Good to know

- If you type a house or flat number that the map does not know, your number stays in the address, and the pin goes to the best point that was found.
- A place without a pin is fine for a letter, but not for a [route](../views/route-map.md) or a [map](../widgets/map.md).
- If you may only read the field, the window opens without the editing buttons.
- The text that you search for is sent to the address service that your server uses.
