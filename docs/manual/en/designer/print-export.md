<!-- covers:  -->
<!-- settings: components/PdfSettingsBlock.jsx, components/PdfNameField.jsx -->
# Print and export

There are three ways to take data out of a page:

| Way | You get | Where you switch it on |
|---|---|---|
| Export | A CSV or Excel file with the rows of a table | **Export (CSV / XLSX)** under [Interactions](interactions.md#import-export-and-print) |
| PDF | A page that looks like your screen, for printing, sending or archiving | Settings in this chapter |
| Labels | A sheet of QR codes or barcodes to stick on machines | **PDF or labels** in this chapter |

![PDF settings of the table Fleet](../../../screenshots/setup-print-pdf.png)

## What can be printed

| What | Where the settings are |
|---|---|
| A whole page | Settings of the page. See [Pages and menu](pages-and-menu.md). |
| A section of a page | Setup window of the section. |
| One widget | **Interactions** tab, switch **Export PDF**. |
| A record card | Open a record in Designer and right-click the toolbar at the top of the card. |
| One section of a record card | **Interactions** tab of that section in the [layout designer](record-layouts.md). |
| The list behind a number | Switch **Print / PDF of this list**. See [Interactions](interactions.md). |

Each place has one switch, Export PDF. It is on for a page tab and for the list behind a number, and off everywhere else. When it is on, people see a printer icon. A click opens a preview. From there they print or download.

## Settings

| Setting | What it does | Where | Default |
|---|---|---|---|
| **Orientation** | **Auto** takes portrait, and landscape for wide tables. **Portrait** and **Landscape** force the page direction. | All | **Auto** |
| **Colours** | Prints colours, chips and row colours. Switch it off to save ink. | All | On |
| Button visible to | Which roles see the button. The hint is **Who sees the export button**. The owner always sees it, and the server refuses everybody else. A section limited this way is also left out when these people print the whole page. | All | All roles |
| File name | The name of the file. See below. | All | Empty |
| **Record header** | **Section only** prints just the section. **With header** adds the header of the record above it. | Section of a record card | **Section only** |
| **Print button** | **PDF** opens the preview with one click. **PDF or labels** opens a small menu: the table, or a sheet of labels. | Widget | **PDF** |

## Leaving a section out

The section setting **Export** has two values, **Include** and **Exclude**. **Exclude** keeps the section out of the PDF of the page and out of the PDF of the record card. A widget in this section prints alone only if its own switch **Export PDF** is on. The list behind a number follows its own switch, **Print / PDF of this list**.

A section that is hidden by a condition does not print at all.

## Limits of one document

A very large print is cut, and the document says so. You see a line such as "+ 500 more rows" under the widget, or "Only the first 200 of 250 columns are printed" at the end. Use a filter to print the rest.

| What | At most |
|---|---|
| Columns of one table | 200 |
| Cards on one board | 2000, and 400 in one column |
| Rows of a tree | 2000 |
| Stops of a route | 200 |

If one widget cannot be drawn, its place says "Not printed", and the rest of the document prints as usual. A picture inside a text that is too large, or that cannot be read, is replaced by a short note.

## File names

The box for the name accepts normal text and placeholders. A placeholder is replaced with a real value at the moment of the print.

1. Click into the box and type the fixed part, for example "Booking ".
2. Click the plus, **Insert a value**, and choose a placeholder. You can search the menu.
3. Read the preview below the box. It shows the name for the record on your screen.

The menu has three groups.

**Names**

| Placeholder | What is inserted |
|---|---|
| **Record name** | The name of the open record. |
| **Section name** | The title of the section that is printed. |
| **View name** | The name of the view or of the page tab. |
| **Widget name** | The title of the widget. |

**Date & time**

| Placeholder | What is inserted | Example |
|---|---|---|
| **Date stamp** | The day of the print. | 2026-07-31 |
| **Date + time stamp** | The day and the time of the print. | 2026-07-31 16-09 |
| **Year**, **Month**, **Day** | One part of today, as a number. | 2026, 07, 31 |
| **Month, short name** | The month as a short word. | Jul |
| **Hour**, **Minute**, **Second** | One part of the time, with two digits. | 16, 09, 45 |

**Record fields**

Every field of the record. For a date field you also choose the part: **full** for the whole date, **year**, **month** or **day** for only that number. You can rename a field later; the placeholder still works.

Rules for the name:

- If the box is empty, the name of the view, section, record or widget is used, with the date and the time after it.
- If a value is empty, it is left out together with the separator next to it.
- Spaces and characters that are not allowed in file names become `_`. The name has at most 80 characters. The ending .pdf is added for you.
- A widget offers only the names of the view and of the widget, and no record fields, because it shows many records.
- The same name stands in the title bar when somebody opens the PDF.

## What a PDF contains

- **All matching rows.** A table prints every row that fits the filters, not only the ones on the screen.
- **The view as people see it.** Their filters, search, sorting, grouping and folded groups are used. A calendar prints the month that is open.
- **Only what the person may see.** Hidden fields, widgets and rows are missing in their PDF too.
- **Widgets that are set to be included.** On the **Title & frame** tab of a widget, **Include in PDF export** decides if it is part of the page PDF. See [Widgets](widgets.md).
- **The date and time in the header** are those of the person who prints, in their time zone.
- Buttons are never printed. History is printed as a short note.

### How special widgets look on paper

| On the screen | In the PDF |
|---|---|
| Table with a hierarchy | Printed in tree order, with the level shown as an indent. Branches that you closed stay closed. |
| Calendar with special days | The shaded days, with their labels |
| Route map | The map, and the stops in driving order, with the colours of the pins and a legend |
| Timer | Every single stretch of today with the total of the clock |
| Calculator, multi-step form | The values that you typed |
| Scheduler, matrix, alert board | The board as it is on your screen |
| Production tree | What is open on the screen, with the same counts. The tree becomes an indented list. |
| Master detail | The selected record, not the list |
| Multiple select on a record card | Follows its display. A list prints all options with the selected ones ticked. Chips print all options with the selected ones in colour. |

A linked table in a section that nobody opened prints its hierarchy fully open.

Limits of one PDF:

- At most 400 cards and 80 photos. If there are more, a note at the end says so.
- A widget that was not open on the screen can be missing, for example a map without a planned route. The PDF then has a note with the reason.
- Print from the page in the panel, with all widgets on the screen. The print function of the browser (Ctrl+P) prints only what the browser has loaded, so a long table is cut.

## A sheet of labels

You can print a code for every record of a view, for example a QR code for each machine. A phone or the [scanner](../widgets/scanner.md) can then find the record.

![Menu of the print button: the table, or a sheet of labels](../../../screenshots/daily-print-labels.png)

1. Set **Print button** to **PDF or labels**.
2. Fill in the sheet. The settings are the start for everybody.

| Setting | What it does | Default |
|---|---|---|
| **Encode** | The field with the text of the code. The list starts with **Choose a column…**, and people cannot print before one is chosen. The field does not have to be visible in the table. | Not set |
| **Symbology** | The kind of code: **QR code**, **Code 128** or **EAN-13**. They are explained in [Columns](columns.md#codes-qr-and-barcodes). | **QR code** |
| Across | How many labels stand next to each other, from 1 to 12. | 3 |
| Width (mm) | The width of one label, from 10 to 210. | 70 |
| Height (mm) | The height of one label, from 10 to 297. | 37 |
| **Print the value under the code** | Writes the text below the code, so that people can read it. | On |

The default size fits the usual A4 sheet with 24 labels.

- People can change these values in the menu before they print. This counts only for that print.
- If the size does not fit on the paper, the server takes the nearest size that fits.
- One sheet can have at most 500 labels. With more rows nothing is printed, and a message tells you the number. Use a filter to make the list shorter.
- If a value cannot be written as a code, its label says so.

## Export to CSV and Excel

The export button stands in the toolbar of tables and pivots. In a pivot it is on from the start. In a new table you switch it on under **Interactions**. In a page from a template it can already be on. People choose CSV or Excel (XLSX).

- The file has the columns, filters, sorting and search of the screen, and every matching row.
- Excel files keep groups, colours of options and number formats.
- A table with a hierarchy has an extra column **Level** in both files. In Excel the rows are indented too.
- The roles of the switch are checked by the server.
- Set the file name under **Export (CSV / XLSX)**. It accepts the placeholders for the view, the widget, the date and the time. If it is empty, the name is the name of the table and the date.
