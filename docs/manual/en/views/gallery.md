<!-- covers: view:gallery -->
<!-- settings: components/widgetConfig/viewDisplayCfgs/GalleryDisplayCfg.jsx, widgets/Gallery/index.jsx -->
# Gallery
A gallery shows records as picture cards in a grid. Each card has a photo and a few lines of text under it.

![A gallery of machines with photos](../../../screenshots/view-gallery.png)

## When to use it
- The picture helps people find the right record.
- Catalogues of machines, products or places.

## Add it
1. In **Add widget**, pick **Gallery**. See [the designer](../designer.md).
2. Choose the table under **Data Source**.
3. On the **Display** tab, pick the photo and the lines.

## Display settings
![The Display tab of a gallery with two lines of text](../../../screenshots/setup-gallery-display.png)

| Setting | What it does | Default |
|---|---|---|
| **Card size** | The height of the photo: **S** is 64 px, **M** 128 px, **L** 256 px. The cards get wider too, and the number of columns adjusts by itself. | **M** |
| **Widget height** | **Auto** grows with the content. **Fixed** scrolls inside the height you drag. **Fill** stretches to the bottom of the screen, where the page allows it. | **Auto** |
| **Photo (top of card)** | The attachment field with the picture, also one looked up from a linked table. | **(auto: first attachment)** |
| **Picture** | **Whole picture** shows all of it; a picture of another shape leaves empty strips. **Fill the area** leaves no strips and crops the edges. Printing follows the same choice. | **Whole picture** |
| **Add line** | Adds one line of text under the photo. | no lines |

Each **Line** has its own settings:

| Setting | What it does | Default |
|---|---|---|
| **Main** / **Small** | Text size: **Main** is the title style, **Small** is a quiet line. | first line **Main**, next **Small** |
| **Always** / **On hover** | Whether the line is always visible or appears when the mouse is over the card. | **Always** |
| **+ add field** | Puts a field on the line. One line can hold several fields. Drag them to change the order. | empty |
| **Show as** (number fields) | **Value**, **Bar** or **Bar + value**. | **Value** |
| **Remove line** | Deletes the line from the card. | |

If no lines are set, the card shows the primary field. If every line is set to **On hover**, only the photos are visible until you point at a card.

## Other tabs
- **Grouping**: pictures under headers, for example machines by category. See [grouping and sorting](../designer/grouping-sorting.md).
- **Sort**, [user filters](../designer/user-filters.md) and [colours](../designer/colors.md) work as in other views.
- **Interactions**: **Open record on card click** (on) and [quick actions](cards.md#quick-actions). See [interactions](../designer/interactions.md).
- The shared tabs are described in [data widget](data-widget.md).

## On the page
With grouping, **Expand all** and **Collapse all** open and fold all groups. A click on a group header folds that group. Your browser remembers which groups are folded.

## Good to know
- A record without a picture shows an empty box with a picture icon.
- If the table has no attachment field, the cards show text only.
- On a touch screen, hover lines appear only when the record is opened.
- **Fill the area** suits places, rooms and landscapes. Keep **Whole picture** where the edges matter, for example documents, tall products or faces.
- If several files are attached to a record, the card shows the first one.
