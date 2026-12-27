<!-- covers:  -->
<!-- settings: components/WidgetPickerPanel.jsx, components/WidgetConfigPanel.jsx, components/SetupWindow.jsx, components/MultiSelectToolbar.jsx, components/widgetConfig/navConfig.jsx, components/widgetConfig/ConfigNavRail.jsx, components/widgetConfig/CommonFields.jsx, components/widgetConfig/DisplayTabs.jsx, components/widgetConfig/HeightModeControl.jsx, components/widgetConfig/RowHeightControl.jsx, components/widgetConfig/viewDisplayCfgs/GridAppearanceCfg.jsx, components/widgetConfig/viewDisplayCfgs/GridChromeCfg.jsx, widgets/registry.js, widgets/presets.js -->
# Widgets

Widgets are the blocks of a page: tables, boards, charts, counters, texts and tools. This chapter shows how to add, move, copy and set them up. It also explains the settings that all widgets share. Settings of one type are in the chapter of that type.

![Designer mode](../../../screenshots/screen-designer.png)

## Add a widget

Everybody with the design right adds widgets: the owner and every designer.

1. In **Designer**, hover the gap above, between or below widgets, until a **+** appears. Click it.
2. The **Add widget** window opens. Type in **Search widgets**, or look through the list.
3. Click a widget. It appears at the place of the **+**, and its setup window opens.
4. Choose the table under **Data Source**. Until then users would read "Select a data source".
5. In a table, open **Columns** and switch on the columns. A new table widget shows none and says "No columns selected".

![Add widget window](../../../screenshots/screen-add-widget.png)

| Part of the window | What it does |
|---|---|
| Small **i** | Hover it to read what the widget does. |
| Star | **Add to favourites** puts the widget in the group **Favourites** at the top. **Remove from favourites** takes it out. Drag favourites to change their order. The list is yours only, on every device. |
| **Clipboard** | Appears when you copied widgets. Click **Paste** to add them here. |
| **(standalone)** after a name | A widget of its own. The entry with the same name and no such word is a [view](views.md) of a data widget. |

### The widgets

Table, Cards, Calendar, Kanban, Timeline, Gallery, Tree, Scheduler, Matrix, Route map, Production tree and Record detail are views of the [data widget](../views/data-widget.md). You can switch between them later. The other entries are separate widgets:

| Widget | What it is for | Size when added (columns × rows) |
|---|---|---|
| **Stat Tile** | [One number](../widgets/stat.md): a count, a sum or an average, for example open rentals | 6 × 8 |
| **Table** | [Rows and columns](../views/table.md) that people can edit | 24 × 16 |
| **Text** | A [heading or a description](../widgets/text.md) that does not change | 4 × 4 |
| **Image** | A [picture or a logo](../widgets/image.md) | 6 × 8 |
| **Chart** | [Bars, lines, a pie](../widgets/chart.md) and other chart types | 12 × 20 |
| **Progress bar** | A [chart that shows](../charts/progress.md) how many of how many are done. | 12 × 12 |
| **Pivot** | A [summary table](../widgets/pivot.md), for example months by category | 12 × 20 |
| **Route map** | [Pins from an address field](../widgets/map.md) and a planned drive | 24 × 32 |
| **Scanner** | Finds or adds a record by [barcode or QR code](../widgets/scanner.md) | 12 × 20 |
| **Timer** | [Start and Stop](../widgets/timer.md) write a row with the working time | 8 × 24 |
| **Calculator** | [Formulas with numbers](../widgets/calculator.md) that the reader types. Nothing is saved. | 8 × 22 |
| **Multi-step form** | A [form split into steps](../widgets/wizard.md) that creates a record | 14 × 24 |
| **Scheduler** | [Resources as rows](../widgets/scheduler.md), time across | 24 × 24 |
| **Tree** | [Records linked to themselves](../widgets/tree.md), such as categories | 10 × 20 |
| **Matrix** | A [board with two axes](../widgets/matrix.md) | 24 × 22 |
| **Activity** | [What happened](../widgets/activity.md) in a table lately | 8 × 12 |
| **Alert board** | [Rules with limits](../widgets/alerts.md) that light up | 10 × 16 |
| **Master detail** | A [list on the left](../widgets/master-detail.md), the chosen record on the right | 24 × 28 |
| **Section Header** | The title bar of a [section](sections.md). Every section has one, so you do not add it by hand. | Full width |

## The grid

The page has 24 columns. A row of the grid is 14 pixels high. Widgets always move up until they touch the one above, so no empty space stays between rows.

### Move

- Drag a widget by its top edge. The pointer becomes a hand there.
- Drag a table, a board or another widget with a toolbar by that toolbar.
- Drop it on another section to move it there. Or drop it in the gap between two sections. A new section appears around it.
- Press **Esc** while you drag to cancel.

### Resize

- Counters, charts, texts, pictures and tools: drag the bottom edge, the left or right edge, or a lower corner.
- Data widgets are as wide as the section. If their **Widget height** is **Fixed**, drag the bottom edge. Gallery and Route map also change their width.
- Every type has a smallest size. For example, a stat tile needs 3 columns and 5 rows, a chart 6 columns and 12 rows, a scheduler 12 columns and 14 rows.

To stop unwanted moves on a touch screen, use the lock in the [top bar](../designer.md#tools-in-the-top-bar).

## Copy, duplicate and delete

Right-click a widget for this menu. On a table, right-click the toolbar, because a right-click on the rows opens the menu of the row.

![Right-click menu of the stat tile Out on hire](../../../screenshots/setup-widget-menu.png)

| Menu item | What it does |
|---|---|
| **Settings** | Opens the setup window. A double-click does the same, but not in widgets that show records (except a gallery), because there a click works with the record. |
| **Copy to clipboard** | Copies the widget with all its settings and its size. |
| **Duplicate** | Adds the same widget directly below. |
| **Copy formatting** | Remembers only the look: size, title style, frame, background, and the look of its type. |
| **Paste formatting** | Gives this widget the remembered look. It works only between widgets of the same type. If several widgets are selected, all of the same type change. |
| **Delete** | Click twice. **Ctrl+Z** brings the widget back. |

### Copy to another page

1. Right-click the widget and choose **Copy to clipboard**.
2. Open the other page in Designer, or stay on this one.
3. Click a **+** between widgets. Under **Clipboard**, click the line that starts with "Paste".

The copy is independent. A later change in one does not change the other. The clipboard stays in this browser until you copy something else, so you can paste many times.

### Select several widgets

1. Hold **Ctrl** (**Cmd** on a Mac) and click the widgets one after another.
2. From 2 widgets on, a bar appears with the number of selected widgets.

| Button | What it does |
|---|---|
| **Copy** | Puts all of them on the clipboard. The button says **Copied** for a moment. |
| **Duplicate** | Adds a copy of each. The copies are selected. |
| **Delete** | Opens the question "Delete 3 **widgets?**". The keys Delete and Backspace open the same question. **Cancel** keeps them. |
| **Deselect all** | Ends the selection. |

Drag one selected widget to move the whole group, also to another section. The selection works inside one section. If you click a widget in another section, the selection starts again there. Master detail cannot be selected this way.

![Three selected stat tiles and the selection bar](../../../screenshots/setup-multi-select.png)

## The setup window

Right-click a widget and choose **Settings**. If the widget shows records, for example a table or a board, right-click its toolbar, the empty strip at its top. Simple widgets, such as a text or a chart, also open with a double-click. The window has chapters on the left and the settings of the chosen chapter on the right. The first time it floats over the page. You can dock it to an edge; docked it is at least 540 pixels wide at first, and you can drag its edge to change that. Every change saves at once, and you see it on the page behind the window.

![Widget setup window](../../../screenshots/screen-widget-setup.png)

### Window buttons

| Control | What it does |
|---|---|
| **Copy widget to clipboard (paste on another page)** | Copies the widget, as in the right-click menu. |
| **Duplicate** | Adds a copy below and closes the window. |
| **Delete widget** (bin) | Click twice. Deletes the widget and closes the window. |
| **Dock left**, **Dock right** | Fixes the window to the left or right edge of the screen, from the top bar down. The window covers that part of the page; drag its inner edge to make it narrower or wider. |
| **Undock (float)** | The same button again. The window floats over the page. |
| **Collapse to icon rail** | Leaves only a narrow strip with the chapter icons. Click an icon to open the window at that chapter. |
| **Close** | Closes the window. **Esc** or a click outside does the same. A collapsed window stays open when you click outside. |
| **Resize** | Drag any corner, or the inner edge of a docked window. The smallest size is 300 × 320 pixels. |

On a phone the window fills the screen below the top bar, and the chapters start as icons. There is nothing to dock or drag there.

Drag the window by its header. Drag the header of a docked window and it comes loose and floats under the pointer, so you can put it anywhere. Its place, its side and its size are remembered in this browser.

![The setup window docked to the right edge](../../../screenshots/setup-docked-right.png)

Only one setup window is open at a time. The header shows the type of the widget and its title, if it has one. For the header of a section, the type is **Page section**.

The arrow in the chapter list, **Collapse**, shrinks the names to icons. **Expand** shows them again.

### Chapters

![Chapter list of the setup window of a data widget](../../../screenshots/setup-chapters.png)

The list has two groups. **Shared** holds the settings of the whole widget. The second group, **View**, holds the settings of the view that you edit. In a data widget it has the name of the view type, for example Table.

A grey chapter is not available for this type. Hover a chapter to read what it is for.

| Chapter | What it holds | Details |
|---|---|---|
| **Views** | The views of a data widget: add, rename, order, hide, default | [Views](views.md) |
| **Data Source** | The table that feeds the widget. For some types also their main fields. | Chapter of the widget type |
| **Filters** | Conditions that are always applied. Readers cannot see or change them. | [Filters](filters.md) |
| **Title & frame** | Title, description, frame, PDF export | [Below](#title--frame) |
| **Access** | Which roles see the widget. The server enforces it. **Hide from owner in Live** only tidies the owner's own screen. | [Access and visibility](visibility.md) |
| **Visible** | A condition that shows or hides the widget | [Access and visibility](visibility.md) |
| **Buttons** | Buttons in the toolbar and for selected rows | [Buttons](buttons.md) |
| **Badges** | Small counters in a section header | [Badges](badges.md) |
| **Columns** | Which fields a table shows, in which order | [Columns](columns.md) |
| **Metrics** | The numbers in a chart or a pivot | [Chart](../widgets/chart.md), [Pivot](../widgets/pivot.md) |
| **Grouping** | Groups of rows, or the axis of a chart | [Grouping and sorting](grouping-sorting.md) |
| **Levels** | Cards that open into the cards of a linked table | [Cards](../views/cards.md) |
| **Sort** | The order of the records | [Grouping and sorting](grouping-sorting.md) |
| **Colours** | Colours that depend on values | [Colours](colors.md) |
| **Display** | The look of this type: height, fields on a card, date field | Chapter of the type, and [below](#height-rows-and-lines) |
| **User Filters** | Tabs and lists with which readers filter | [User filters](user-filters.md) |
| **Interactions** | What people may click, drag, add and export | [Interactions](interactions.md) |
| **AI Extract** | Reads documents and fills in fields | [AI Extract](ai-extract.md) |

### Which chapters each widget has

**Title & frame** and **Access** exist everywhere, so the tables leave them out. In the first table, every type also has **Visible**, except Master detail.

| Widget | Data Source | Filters | Display | User Filters | Interactions | Buttons | Colours | Others |
|---|---|---|---|---|---|---|---|---|
| Stat Tile | yes | yes | yes | | yes | | yes | |
| Text | | | | | | yes | | |
| Image | yes | | yes | | yes | | | |
| Chart | yes | yes | yes | yes | yes | | | Metrics, Grouping, Sort |
| Progress bar | yes | yes | yes | yes | yes | | | Metrics |
| Pivot | yes | yes | yes | yes | yes | | | Metrics, Grouping |
| Route map | yes | yes | yes | yes | yes | yes | yes | |
| Scanner | yes | yes | yes | | yes | | | |
| Timer | yes | yes | yes | yes | yes | yes | yes | |
| Calculator | yes | | | | | | | |
| Multi-step form | yes | | | | | | | |
| Scheduler | yes | yes | yes | yes | yes | yes | yes | |
| Tree, Matrix | yes | yes | yes | yes | yes | yes | yes | Sort |
| Activity | yes | | | | yes | | | |
| Alert board | yes | | yes | | | | | |
| Master detail | yes | yes | yes | yes | yes | yes | yes | Grouping, Sort |
| Section | | | | yes | yes | yes | | Badges |
| Page tab | | | | | | | | |

A data widget always has **Views**, **Data Source**, **Filters**, **Buttons** and **Visible**. The rest depends on the view:

| View | Columns | Grouping | Levels | Sort | User Filters | Display | Colours | Interactions | AI Extract |
|---|---|---|---|---|---|---|---|---|---|
| Table | yes | yes | | yes | yes | yes | yes | yes | yes |
| Cards | | yes | yes | yes | yes | yes | yes | yes | yes |
| Gallery | | yes | | yes | yes | yes | yes | yes | |
| Calendar, Kanban | | | | yes | yes | yes | yes | yes | |
| Tree, Matrix | | | | yes | yes | yes | yes | yes | |
| Timeline, Scheduler, Route map | | | | | yes | yes | yes | yes | |
| Production tree | | | | | yes | yes | | | |
| Record detail | | | | | | yes | | | |

### Warnings

- A red dot on a chapter means that a setting in it is broken. Usually somebody deleted a field. Hover the chapter to read which setting it is. The dot also appears on **Interactions** when **Open record** is on, but no record layout is chosen.
- A yellow triangle on the widget itself lists broken fields of a [view](views.md#when-a-view-needs-attention). Only designers see it.
- A missing field in a single setting shows a [yellow note](../common-controls.md#a-setting-that-points-at-a-missing-field).

### Change the table

If you choose another table under **Data Source**, all settings that use fields of the old table are cleared: filters, columns, sort, grouping and colours. Press **Ctrl+Z** if it was a mistake.

### A list that opens from another widget

A click on a stat tile or a chart can open the records behind the number as a list. Right-click that list and choose **Settings** to set it up. In it, **Data Source** is fixed, and the filters of the first widget are shown with a lock. Under **Narrow further** you can add conditions. They can only make the list shorter.

The list opens at two thirds of the width of the screen. In Designer, drag its left edge to set the default width for everyone. Other people can drag the edge only if you allow it: in Designer, right-click the bar at the top of the open list and switch on **Users can resize width**. It is off by default. Each person then has their own width for each tile or chart, on their own device. It stays after closing and after a reload. **Restore default width** ends it.

## Title & frame

![Title and frame settings of the stat tile Out on hire](../../../screenshots/setup-title-frame.png)

### Title and description

| Setting | What it does | Default |
|---|---|---|
| **Title** | The heading of the widget. It can have more than one line. | Empty |
| Icon next to it | A picture in front of the title. **Remove icon** deletes it. | None |
| `S` `M` `L` `XL` | The size of the title. A stat tile also has `XS`. | S |
| Left, Centre, Right | The position of the title. | Left |
| Open eye: **Visible** | Shows the title. | On, except for Cards, Kanban and Gallery, where the title is hidden |
| **i**: Tooltip | Hides the title and shows a small **i** instead. The text appears on hover. | |
| Crossed eye: Hidden | Shows nothing. | |
| **Top** or **Side** | Puts the name above the value or next to it. Only for fields on a record card. | Top |
| **Description** | A text under the title. You can use bold, italic and links. It has its own icon and its own eye buttons. | Empty |

The title is also the name of the widget in lists, for example in the undo history and in the publish window. Give a title to every widget, even if you hide it.

### Field values in a text

On a [record card](record-layouts.md), a title or description can contain values of the record. Example: "Booked for {{Customer}} until {{To}}".

| Control | What it does |
|---|---|
| **Insert field…** | Adds a field at the cursor as a token. |
| **Add function…** | Adds a function to the last token that shows a value, never to `{{if}}`, `{{else}}` or `{{end}}`. Until there is such a token, it is grey, with the hint **Insert a field first — a function applies to the last token**. |
| **How tokens work** (question mark) | Opens the list of functions and examples. |
| "Preview:" | Shows the text for the record that you see. |

Functions stand after a vertical bar, for example `{{Equipment | unique | sort | join(", ")}}`:

| Function | Result |
|---|---|
| `unique` | Removes repeated values |
| `sort` | Sorts from A to Z, or by number. `sort(desc)` reverses the order. |
| `join(", ")` | Joins the values with the text in quotes |
| `lines` | One value per line |
| `count` | The number of values |
| `first`, `last` | Only the first or only the last value |
| `upper`, `lower` | CAPITAL or small letters |
| `default(—)` | Text for an empty field |
| `replace("from", "to")` | Changes a text in every value |

Conditions show a text only for some records: `{{if Deposit}} Deposit paid {{else}} No deposit {{end}}`. Other forms are `{{if not Deposit}}`, `{{if Status = "Out"}}` and `{{if Status != "Out"}}`. The panel warns about a field that it does not know. Numbers and dates look as set in the [display of the field](../database/field-display.md).

### Frame and export

Group **Frame and export**:

| Setting | What it does | Default |
|---|---|---|
| **Frame** | **None**: no frame. **Border**: a thin line. **Card**: a raised box with a shadow. | None; **Border** for a new stat tile |
| **Background** | A light colour behind the widget. The crossed circle means **No background**. Only for data widgets, stat tiles, texts and images. | No background |
| **Include in PDF export** | Off means that the widget is missing from the PDF of the page. The screen does not change. | On |

Master detail has no frame. A calculator also has a group **Height** here, with the choices from the next part.

## Height, rows and lines

These settings are in the chapter **Display**. The group at the top is called "This view:" with the name of the view, or **Appearance** for a single widget.

![Display settings of the table Fleet](../../../screenshots/setup-display-table.png)

### Widget height

| Choice | What it does |
|---|---|
| **Auto** | The widget grows with its content, at most to the height of the screen. |
| **Fixed** | You set the largest height: drag the bottom edge. Shorter content makes the widget smaller. Longer content scrolls inside. |
| **Fill** | The widget fills the page to the bottom of the screen, from edge to edge, and scrolls inside. Offered only when the widget is the only one in the last section of the page. |

Setting: **Widget height**. Data widgets, trees, pivots and calculators have it. If you add a second widget to the section, **Fill** changes back to **Auto**, and a message tells you.

### Row height

**Row height** sets how many lines of text a row shows at most. Longer text ends with three dots.

| Choice | Lines |
|---|---|
| **XS** | 1 line, the most rows on the screen. The default of a table. |
| S | 2 lines |
| M | 3 lines. The default of a tree with cards. |
| L | 4 lines |
| **XL** | 6 lines, for long notes |

### Lines and fixed columns of a table

The group **Grid** sets the lines and the fixed columns:

| Setting | What it does | Default |
|---|---|---|
| **Row numbers** | The first narrow column with the number of the row. | Off in a new table |
| **Horizontal lines** | Lines between rows. | On |
| **Vertical lines** | Lines between columns. | Off in a new table |
| **Freeze columns** (screen readers say **Frozen columns**) | How many columns stay in place when you scroll to the side, from 0 to 6. With 0, only the first column stays, and only on a narrow screen. | 0 |

You can also freeze columns from the header of a column in the table.

## Numbers and pictures

These settings belong to single types, but look the same wherever they appear.

### Thousands and decimals

A stat tile and a pivot offer these formats. Without a choice they use the format of the field.

| Choice | Example |
|---|---|
| **No formatting** | 1000000.00, without a separator between thousands |
| **Space, comma (1 000 000,00)** | A space between thousands, a comma before decimals |
| **Space, period (1 000 000.00)** | A space between thousands, a period before decimals |
| **Comma, period (1,000,000.00)** | A comma between thousands, a period before decimals |
| **Period, comma (1.000.000,00)** | A period between thousands, a comma before decimals |

A stat tile also has **Value size** (`XS` to `XL`, default M) and **Align** for the number (default Centre). Its rules for colours are under **Colour conditions**, see [Stat tile](../widgets/stat.md).

### Source of a picture

The [Image](../widgets/image.md) widget has these settings under **Data Source**:

| Setting | What it does |
|---|---|
| **Source** | **Upload** takes a file from your computer. **Link** shows a picture from a web address. |
| Upload area | Click it, or drop a picture file on it. |
| **Image URL** | The web address of the picture, for **Link**. A preview appears below. |
| **Copy into edablo** | Copies the linked picture into your panel. It then stays visible even if the other website removes it. While it works, the button says **Copying…**. |
| **Remove image** | Deletes the picture from the widget. |
| **Alt text** | A short description for people who use a screen reader. It also appears when the picture does not load. |

## Good to know

- The setup window of a widget uses the rights of a designer. A widget for another role is still visible to you in Designer. To check the result, use [View-As](publishing.md#preview-as-a-role).
- On a phone, widgets stand in one column, from top to bottom and from left to right. Put the most important one first.
- Very old pages can contain a table of an early type, with the setting **Load (records)**: how many records it loads, 200 by default. You cannot add this type any more.
