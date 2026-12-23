<!-- covers: widget:scanner -->
<!-- settings: widgets/Scanner/Config.jsx, widgets/Scanner/ScanHitCard.jsx, widgets/Scanner/index.jsx -->
# Scanner

The Scanner finds a record by its code. You can use the camera, a USB scanner or type the code.

![Scanner with a code box and a camera button](../../../screenshots/widget-scanner.png)

## When to use it

- To look up equipment, parts or orders by a barcode or QR code.
- To add a new row quickly when a code is not found.

## Add it

1. Add **Scanner** to the page. See [Designer](../designer.md).
2. Choose the **Table** and the **Code field**, for example Equipment and its inventory number.
3. On the **Interactions** tab, choose the record layout that opens.

## Settings

![The table and the code field of a scanner](../../../screenshots/setup-scanner-data.png)

| Setting | What it does | Default |
|---|---|---|
| **Data Source** > **Table** | The table to search. | **— select —** |
| **Data Source** > **Code field** | The field with the code. The code must match exactly. Text, number, e-mail, web address, phone, formula, autonumber and UUID fields work. | **— select —** |
| **Display** > **Record label** | The field that names a found record. | primary field |
| **Display** > **Fields shown on a hit** | Fields that a found record shows on the card, for example the price and the stock. Drag to change the order. You can give each field its own label. | none |
| **Filters** | Limits which records a code can find. See [filters](../designer/filters.md). | all records |

**Interactions**

![What happens when a code is found or not found, with the list of roles that may add a row](../../../screenshots/setup-scanner-interactions.png)

| Setting | What it does | Default |
|---|---|---|
| **Hit actions** > **Open record from a hit** | Allows opening a found record, with roles and the record layout. | on |
| **On a hit** > **When one record matches** | **Show the record with an Open button** waits for your click. **Open the record straight away** is faster when you scan many items. | **Show the record with an Open button** |
| **Offer to add a row when nothing matches** | Shows a button that creates a record with this code. | on |
| **Roles that can add the missing row** | Limits that button to the roles you tick. | everybody who may add rows |
| **Start the camera when the page opens** | Starts reading without a click. The browser asks for permission the first time. | off |

**Title & frame**, **Access** and **Visible** work as in other widgets. See [widgets](../designer/widgets.md).

## On the page

![A found mini excavator and the list of recent scans](../../../screenshots/daily-scanner-hit.png)

- Type or scan a code into the box and press Enter. A USB scanner types the code and presses Enter by itself.
- **Scan with camera** has the hint **Start the camera and read codes**. **Stop camera** (hint: **Stop the camera**) turns it off. On a phone, the camera on the back is used first.
- A small label shows **Which decoder is reading the picture**.
- A found record is shown as a card with **Open record**. **Dismiss** closes the card.
- The card also shows the fields chosen in **Fields shown on a hit**. Values look the same as in a table.
- If nothing matches, you see "No record carries this code." and the button **Add a row with this code**. After that, the card reads "Added:" and the code. You can undo it: in the undo history the step starts with **Added row for code**.
- **Recent scans** lists the last 20 codes. The list is empty again after you reload the page.

## Good to know

- If several records have the same code, they are listed, up to 50. Each one shows its own fields.
- The camera ignores the same code for 2.5 seconds, so one label is not read twice.
- The new row holds only the code. Required fields and role rules still apply.
- Opening a record needs a record layout. Without one, matching records are only listed.
- "Camera access was refused." means that the browser blocks the camera. Allow it in the settings of the browser.
- If the code field is a number field, a code with letters cannot be found.
