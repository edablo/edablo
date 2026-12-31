<!-- covers:  -->
<!-- settings: components/RecordLayoutsPanel.jsx, components/RecordLayoutDesigner.jsx, components/RecordLayoutModal.jsx, components/recordDesigner/LinkedDisplayBar.jsx, components/recordDesigner/SectionInspector.jsx, components/recordDesigner/StatWidgetSetup.jsx, components/recordDesigner/StepperWidgetSetup.jsx, components/recordDesigner/TabConfigCard.jsx, components/recordDesigner/TabsConfig.jsx, components/recordDesigner/WidgetInspector.jsx, components/recordDesigner/constants.js, components/recordDesigner/navAvailability.js, components/recordDesigner/useDesignerHistory.js, components/widgetConfig/LinkedWidgetConfig.jsx -->
# Record layouts

A record layout is the design of a record card: the window that opens when people click a record. You choose the fields, their places, and what else is on the card, such as linked records, buttons or a signature.

A table can have several layouts. For example, the office sees a booking with prices, and the driver sees a short card with the address. The parts of a card are described one by one in [Record card](../record-card/overview.md). This chapter shows how to build it.

![The layout designer of the table Bookings with the settings of the field Customer open](../../../screenshots/setup-record-layout-designer.png)

## The list of layouts

Open the window **Record layouts and forms** in one of two ways:

- In the setup of a widget, on the **Interactions** tab, switch on the action that opens a record (in a table **Open record details**). Then click the icon with two sliders, **Manage layouts**.
- In **Workspace → Databases**, choose a table and switch from Records to Layouts or Forms.

![Three record layouts of the table Bookings: the default one, one used in two places, and one that is not used yet](../../../screenshots/setup-record-layouts-list.png)

The window has two tabs, Layouts and [Forms](forms.md). Every change is saved at once in the draft. People see it after you [publish](publishing.md).

| Control | What it does |
|---|---|
| Add layout | Type a name and click **Add**, or press **Enter**. **Cancel** or **Esc** stops. |
| Name | Click it to rename. **Enter** accepts. |
| Badge **used in** 2 | Counts the places that open this layout. Click it, **Where this is used**, to see the list of places. |
| Badge **default** | The layout is also used where no layout is named. The hint **Why there is no usage count** explains that such places cannot be counted. |
| Pointer icon | Chooses the layout for a click on a row. See below. |
| **Design** (pencil) | Opens the layout designer. |
| **Duplicate** | Makes a copy with the word "copy" after the name. Changes in the copy do not touch the original. |
| **Delete** | Asks with **Click again to delete** before it deletes. If the layout is in use, a question lists up to 8 places. After that these places open nothing. |

On the tab Forms, two more icons stand in each row: **Create a record with this form** opens the form at once, and **Public link** makes an address for people outside. See [Forms](forms.md).

If somebody else changed the same list at the same time, you see a message, and your change is not saved. Reload the page and repeat it.

### Which layout opens

A new table has one layout, **Default**, and it is empty. A record then opens with the text "No layout configured for this record yet." Design it first.

1. A widget opens the layout that you set on its **Interactions** tab. See [Open a record](interactions.md#open-a-record).
2. Places without a widget (the database area, the search, some links) open the layout with the pointer icon.
3. If there is none, nothing opens.

Each table has at most one layout with the pointer. The hint reads **Open this layout when a row is clicked**, and for the chosen one **Rows open this layout when clicked — click to turn row click off**.

## The designer

Click **Design**. The designer opens from the right with the title **Design layout**, the name of the layout and often the name of the table. There is also a shorter way: in Designer mode, open any record. The open card is the designer.

- The card shows a real record: the one that you opened, or the first of the table.
- Changes are saved by themselves. **Close** ends the work.
- **Resize**: drag the left edge to make the window wider. This changes only your view of the designer.

### Place the parts

1. Move the pointer to the middle of a gap: below the section header, or between two parts. A line with **+** appears. Click it. The header at the top has its own button with the text **Header — click + to add a field or widget**. It takes only fields and text.
2. Choose a field of the table, or a widget: text, buttons, stat, stages, tabs, history, comments or signature. You can also create a new field. The settings of the new part open at once.
3. Drag it to its place. Drag an edge to change the size. The card has 24 columns. A new field is 12 columns wide, which is half of the card.

| To do this | Do that |
|---|---|
| Open the settings | Click the part. |
| Select several parts | Hold **Ctrl** and click them. You can then copy, duplicate or delete them together. |
| Copy to another place | Right-click and choose copy, or click the icon in the setup window. The hint is **Copy to clipboard (paste from any + menu)**, then **Copied — paste from any + menu**, so open a **+** menu to paste it. It also works in another layout. |
| Copy only the look | Right-click and choose **Copy format**. Then right-click another part of the same kind and choose **Paste format**. The size is copied as well. With several parts selected, all of them change. |
| Change the field itself | Right-click and choose **Edit field…**. This changes the field everywhere. |
| Undo | **Ctrl+Z**. Redo with **Ctrl+Shift+Z** or **Ctrl+Y**. The designer remembers 50 steps. A step without a name of its own is called **Edit** in the history. |

A part can have a small mark: its field was deleted, its condition is broken, or it appears only sometimes.

### Sections of a card

Click **Add section** below the last one. A section without a title shows a dashed line in Designer, with the word **Section**. Click it and type a title. A new text has the title **Heading**, which you change in the same way. A layout needs at least one section. When two or more sections have a title, a bar with their names appears at the top of the card. Click a name to jump there.

Click the header of a section to open **Record section settings**. On a form the window is called **Form section settings** and has fewer tabs.

| Tab | What you set |
|---|---|
| Title & frame | Title, icon, description, frame, background. |
| Access | Which roles see the section. It counts for everything in it. The server does not send the rest. |
| Visible | Shows the section only for some records, for example only when Status is Returned. Not on forms. |
| Buttons | Buttons in the header. See [Buttons](buttons.md). |
| Badges | Numbers in the header. See [Badges](badges.md). |
| Interactions | The PDF of this section. See [Print and export](print-export.md). |
| **Delete section** | The bin at the top. Deletes the section with its parts after a question. |

### Views of a card

A long card can have several tabs, called views. One layout, one record, and each view shows its own sections. The header at the top of the card stays above all views.

In Designer the bar with the views is above the sections. A card starts with one view, and readers see no bar until there are two views with something in them.

| To do this | Do that |
|---|---|
| Add a view | Click **Add view** at the end of the bar. The new view has one empty section. |
| Rename, duplicate or delete a view | Right-click its tab. A duplicate is independent: changing one view does not change the other. Deleting a view deletes its sections with their parts. **Ctrl+Z** brings them back. |
| Change the order | Drag the tab. |
| Hide a view from readers | Right-click its tab and choose **Hide view**. **Show view** brings it back. At least one view must stay visible. |
| Move a section to another view | Open **Record section settings**, tab **Title & frame**, and choose another tab in **View** (the hint says **The view (tab) this section is on**). A tab without a name is listed as **Unnamed view**. The only section of a view cannot be moved. |

Hiding a view is not a protection. It only tidies the card. To keep a section from a role, use **Access** of that section. When a role may see none of the sections of a view, the view is not shown to it, and the server does not send its name.

A view stays in the bar also when conditions hide all its sections. It then shows "This layout is empty."

Going to the next record keeps the open view. A button or a link that opens a card at a section opens the view with that section. The PDF of a record prints the view that is open. In Designer, and where no view is chosen, it prints all views that are not hidden, one after another.

## Settings of each part

Click a part to open its **settings**. The window has only the tabs that fit the part.

Two tabs are on most parts:

| Tab | What it does | Is it a protection? |
|---|---|---|
| Access | Only the chosen roles get this part. | Yes. The server checks it. |
| Visible | The part appears only when the record matches a condition. The choice is Always or Conditional. | No. It only tidies the card. |

Both must allow the part. In Designer everything is visible. If a role may not see the field itself, the place stays empty.

### Field

Choose the field under Data Source. Set the size, alignment and height of the value, and if it can be edited on this card. Files and links have extra settings. All of them are in [Field](../record-card/field.md).

### Stages

Shows a status as a path with steps. Details are in [Stages](../record-card/stages.md).

| Setting | What it does | Default |
|---|---|---|
| **Stage path** | The group with the field. **Stage field** is the single select whose options become the steps, in their order. | **— none —**, so nothing is shown |
| **No buttons without rules** | While the field has no rules, the path stands without the grey buttons under it. | off; on in the ready templates |
| **Who may move it** | The list of allowed moves: which role, from which step, to which step. The rules belong to the field, so they count everywhere. Only the owner can change them. An empty list means that there are no limits for moves. | Empty |
| **Record who and when (optional)** | Two fields that are filled at each move. **Moved by** takes the person, and **Moved at** takes the time. | **— none —** |

### Signature

A field to sign with a finger or the mouse. The result is saved as a picture. Details are in [Signature](../record-card/signature.md).

| Setting | What it does | Default |
|---|---|---|
| **Attachment field** | The file field that stores the signature. | Not set |
| **A new signature** | What happens with the old one: the new one **replaces the previous one**, or **is added next to the previous ones**. | **replaces the previous one** |
| **Pen width (px)** | How thick the line is, from 1 to 8. | 2.2 |
| **Viewers may sign** | Off: people see the saved signature, but not the pad. | On |
| **Roles that can sign here** | Which roles get the pad. The right to edit the field counts as well. | All roles |

### Stat

A number about the linked records, for example the sum of all payments. Details are in [Stat](../record-card/stat.md).

| Setting | What it does | Default |
|---|---|---|
| **Linked field** | The link that leads to the records. The number counts only records of this card. | Not set |
| **Aggregates** | Shows the table that is calculated. It follows from the linked field and cannot be changed. | |
| Type, field, format | The same as in the [stat tile](../widgets/stat.md). | Count |
| **Tile filter** | Counts only the linked records that match. | All linked records |
| **Frame and export** | The group with the frame of the tile, and the switch that includes it in the PDF. | |

### Tabs

Shows several linked lists in one place, one behind the other. Details are in [Tabs](../record-card/tabs.md). Click **Add tab** for each list.

| Setting | What it does | Default |
|---|---|---|
| **Tab** | The number in the title of the settings of one tab. Drag to change the order. | |
| **Linked field** | The link whose records the tab shows. The list starts with **- select linked field -**, so choose one. | Not set |
| **Tab label** | The text on the tab. | Name of the field |
| **Display** | **List** shows one line for each record. **Table** shows columns. | **List** |
| **Visible fields** | The columns of the table. Only for **Table**. | All fields |
| **Attachments panel** | Shows the files of the linked records next to the list. | Off |
| **Attachment field** | The file field for this panel. The list starts with **- select attachment field -**, so choose one. | Not set |
| **Mode** | **Thumbnails** shows small pictures. **List** shows the names. | **Thumbnails** |
| **Position** | The side of the panel: **Right** or **Left** of the list. | **Right** |
| **Remove tab** | The bin. Deletes the tab. The records stay. | |

### Text, buttons, history and comments

- [Text](../record-card/text.md) can contain values of the record. Its **Height** is **Auto**, which grows with the text, or **Fixed**, which keeps the size that you drew. The start is **Auto**.
- [Buttons](../record-card/buttons.md) holds a row of [buttons](buttons.md).
- [History](../record-card/history.md) shows who changed what. [Comments](../record-card/comments.md) lets people talk about the record.

### Linked records

A linked field can be shown as a simple list in the field, or as a whole view: a table, a board, a calendar. Details are in [Linked records](../record-card/linked.md). Field pickers in the designer start with **- select field -** or **- select linked field -**, until you choose.

**Where the records come from.** On the Data Source tab:

- **Linked field**: the link field. Links to several tables are in the group **Links**, so that you find them in the list. If you choose another field that leads to the same table, all settings stay. With another table, they are emptied.
- **Lookup field**: a lookup that brings records from a table further away. These records can only be read.

**Views.** The bar Views holds the ways to show the records:

| Control | What it does | Default |
|---|---|---|
| **List**, with the mark **base** | The simple field with small chips. The hint says it: **Base mode — the plain field control (inline chips). Always available; cannot be deleted.** This means that you can always go back to it. | Chosen |
| Add a view | Adds a table, cards, calendar, kanban, gallery, timeline, pivot, chart, tree, scheduler, matrix, route map, record detail, master detail or production tree. The view that you choose becomes the one that people see first. | |
| **Users can switch** | People get small tabs to change between the views. It appears when there is more than one. | Off |
| **This view** | The title above the settings of the chosen view. A view without a name is called **Untitled**. | |

Each view has its own tabs, such as [Columns](columns.md), [Grouping and Sort](grouping-sorting.md), [User Filters](user-filters.md), [Colours](colors.md) and [Interactions](interactions.md). The tab Filters counts for all people and cannot be changed by them.

**What people can do.** On the **Interactions** tab, the group **Linked record** has:

| Setting | What it does | Default |
|---|---|---|
| **Link** | Connect an existing record. With role button. | On |
| **Unlink** | Take a record off this card. The record itself is not deleted. With role button. | On |
| **Picker filter** | Click **Set filter** to limit which records can be picked. The hint is **Narrow which records can be picked HERE (ANDed with the field's global picker filter)**: the filter of the field counts too. | All records |

The server checks these rules.

**How records are picked.** On the **Display** tab:

| Setting | What it does | Default |
|---|---|---|
| Link picker | The look of the search window: **List** or **Cards**, with a photo and several fields. | **List** |
| **AI suggest** | Looks for similar records when the search finds nothing. Owners and designers can switch it on. | Off |
| **+ New record** | Who may create a record from the search window. It can only be stricter than the field. See [Columns](columns.md#who-may-add-a-record). | As in the field |
| **Picker card** | The design of the cards. **From view** uses the card of a view that you already made. **Custom** lets you arrange it here. | **From view**, if there is a view with cards |

**Master detail.** This view shows a list at the left and one full record at the right. Choose the **Record layout (right pane)** for the right side. Without a layout that side stays empty. The gear **Manage layouts** opens the list of layouts of that table. The list is 300 pixels wide at first and can have 200 to 800.

## The open card

![Booking card opened from a customer card, with arrows, path, copy link, print and close at the top](../../../screenshots/card-toolbar.png)

| Control | What it does |
|---|---|
| **Previous record**, **Next record** | Go to the neighbour in the list that you came from. The numbers show the place, for example 3/12. |
| **Copy link to this record** | Copies an address that opens this card. If you came through other cards, they are part of the address. The other person must have access. |
| **Print or save this record as PDF** | Opens the PDF preview. Off until the designer switches it on. |
| **Restore default width** | Returns to the width that the designer chose. |
| Left edge | In Designer: **Drag to set the default width for everyone**, so all people get this width. For others: **Resize (your own width, kept until you restore the default)**, only if you allow it. Each person has their own width for each record layout, on their own device. It stays for the next record, after closing and after a reload. **Restore default width** ends it. |
| Path at the top | When you open a linked record from a card, the path shows where you are. Click a step to go back. **Esc** goes back one step. |
| **Close** | Closes the card. When several cards are open, the button is **Close all open records**, and it closes every one of them. |

A card opens at 75% of the width of the screen. The smallest width is 640 pixels. A click outside also closes it.

### Settings of the toolbar

In Designer, right-click the toolbar of an open card.

| Setting | What it does | Default |
|---|---|---|
| Users can resize width | People can drag the left edge for themselves. | Off |
| Export PDF | Shows the print button, with all its settings. See [Print and export](print-export.md). | Off |

## Good to know

- One layout counts for all roles. Use Access and Visible to show different things, or make several layouts and open them from different widgets.
- The same field can stand on a card more than once.
- A card shows the newest data. If somebody changes the record while it is open, you see it.
- On a phone the card fills the whole screen and has one column.
