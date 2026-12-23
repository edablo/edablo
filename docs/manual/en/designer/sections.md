<!-- covers:  -->
<!-- settings: components/SectionedCanvas.jsx, components/SectionNav.jsx, components/widgetConfig/SectionUserFiltersCfg.jsx, components/widgetConfig/SectionAlsoTablesCfg.jsx, components/widgetConfig/DisplayTabs.jsx -->
# Sections

A page is a stack of sections. Each section has a header and an area for widgets. Use sections to split a long page into parts that people can fold, jump to, and filter. Every page has at least one section.

![The page Bookings with three sections and the section bar; the section Overdue is collapsed](../../../screenshots/setup-sections-overview.png)

A section can also be limited to roles, hidden by a condition, and carry its own buttons, badges and PDF. The sections of a [record layout](record-layouts.md) work in a similar way.

## Add a section

- Click **Add section** at the bottom of the page. The hint reads **Add a new section**.
- To put it between two others, hover the gap between them and click **+**.
- Or drag a widget into the gap. A new section appears around it. See [Move widgets](widgets.md#move).

Everybody with the design right adds, moves and sets up sections.

A section without a title shows a dashed line in Designer, **Page section** with the words **— click to configure**. Hover it for the hint **Click to configure · right-click to reorder**. Users do not see that line. They see only the widgets.

## Set up a section

Click the header of the section, or the dashed line. The setup window opens with the name **Page section**.

![Title and frame of the section Overdue](../../../screenshots/setup-section-title.png)

### Title and look

Chapter **Title & frame**:

| Setting | What it does | Default |
|---|---|---|
| **Title** | The name in the header and in the section bar. Icon, size, position and hiding work as for a [widget](widgets.md#title--frame). | Empty |
| **Description** | One or more lines under the title. | Empty |
| **Default state** | **Expanded** shows the widgets when the page opens. **Collapsed** shows only the header. | Expanded |
| **Frame** | **None**, a thin line (**Border**), or a raised box (**Card**) around the whole section. | None |
| **Background** | A light colour behind the section. The crossed circle means **No background**. | No background |

The header appears when the section has a visible title or description, user filters, buttons or a PDF button. Without any of these, people see no header, so they cannot fold the section.

### Other chapters

| Chapter | What it does |
|---|---|
| **Access** | Which roles see the section. Widgets inside follow: if a role cannot see the section, it sees none of its widgets. **Hide from owner in Live** keeps the section out of the owner's own screen. See [Access and visibility](visibility.md#hide-an-item-from-the-owner). |
| **Visible** | Shows the section only when a number meets a condition. If not, the section can hide or fold. See [Access and visibility](visibility.md#a-section). |
| **Buttons** | Buttons in the header. See [Buttons](buttons.md). |
| **Badges** | Small counters in the header. People can read them while the section is folded. See [Badges](badges.md). |
| **User Filters** | Filters that people use for the whole section, see below. |
| **Interactions** | The PDF button of the section, see below. |

## Filters for the whole section

One set of tabs and drop-down lists in the header can filter many widgets at once. Example: a section Fleet has a counter, a chart and a gallery of the same table Equipment. A drop-down Yard in the header filters all three.

![Two filter tabs and the dropdown Yard in the header of the section Fleet](../../../screenshots/setup-section-user-filters.png)

1. Open the chapter **User Filters**.
2. Under **Filter source**, choose the **Table**.
3. Add tabs and drop-down lists. The options are the same as in [User filters](user-filters.md).

Good to know:

- The filter works on every widget in this section that reads the chosen table. Widgets with another table are not changed, with one exception: see the next part.
- To try it, use [View-As](publishing.md#preview-as-a-role) or **Live**. In Designer a click on the header opens the setup window, also a click on a drop-down list.
- It is added to the filters of each widget. It never shows records that a widget filters out.
- If you choose another table, the filters that you set up no longer fit. The window asks first. **Switch and clear** changes the table and removes the old tabs and lists. **Cancel** keeps everything.

### One drop-down list for several tables

A drop-down list on a link field can also filter widgets that read another table. Example: a section has a counter of Orders and a counter of Tasks. Both tables have a link to Projects. A drop-down Project in the header filters both counters.

The window shows this under **Other tables in this section**. For every other table that a widget in the section reads, you see one of these:

| What you see | What it means |
|---|---|
| A field is chosen, **Filtered by this field** | The table is filtered through this link field. If the table has only one link to the same table, the window chooses it for you. |
| **Pick a field** | The table has several links to the same table. Choose one. Until you choose, the table is not filtered. |
| **Not filtered — switched off here** | You chose **— not filtered —** for this table. |
| **No link to the same table — not filtered** | The table has no link field to the same table. It cannot be filtered. |

Rules:

- Only drop-down lists on a link field work for other tables. Tabs and drop-down lists on a date, a choice, a text, a number or a checkbox filter only the source table.
- When a person chooses a value and a widget is not filtered by it, the widget shows a small crossed filter icon in its corner. Point at the icon to read the reason. Without a chosen value there is no icon.
- A person can choose several records. The widgets then show the records of all of them.
- If a role cannot see the link field of the other table, the widget cannot be filtered for that role and shows an error while a value is chosen. Leave the field visible for the roles that use this section.

## PDF of a section

Chapter **Interactions**, group **PDF**. Switch the button on and people can save only this section as a PDF. Paper direction, colours, roles and file name are in [Print and export](print-export.md). Some older sections also have **Export** with **Include** and **Exclude**. **Exclude** leaves the section out of the PDF of the whole page.

## Order

You can change the order in three ways. A page needs at least 2 sections for this.

- Drag the header of a section. While you drag, all sections fold, so the page is short. The label at the pointer shows the title, or **Section** when there is no title. A click that moves only a little does not move the section.
- Drag a name in the section bar at the top of the page.
- Right-click the header and choose **Move section up**, **Move section down**, **Move section to top** or **Move section to bottom**. The first or last section has the impossible directions greyed.

## Copy or delete

- To copy the content of a section, select its widgets with **Ctrl**+click and click **Copy**. Then paste them in another section, on this page or another one. See [Select several widgets](widgets.md#select-several-widgets). The settings of the section itself are not copied.
- To copy a section with all its settings, duplicate the [page tab](pages-and-menu.md#tabs-on-a-page) or the page, and delete what you do not need.
- To delete a section, open its setup window and click the bin twice. All its widgets go with it. **Ctrl+Z** brings them back. The last section of a page cannot be deleted, so the bin is missing there.

## Use a page with sections

When a page has at least 2 sections with a title, a bar with their names stands at the top. A section without a title is not in the bar.

| Control | What it does |
|---|---|
| A name | Scrolls to the section and unfolds it. In Designer you can also drag it. |
| **Scroll tabs left**, **Scroll tabs right** | Arrows that appear when the names do not fit on the screen. |
| **Collapse all** | Folds every section. Good for a quick look at all badges. |
| **Expand all** | Unfolds every section. |
| Arrow in a section header | Folds or unfolds one section. |

What people fold is not remembered. When they reload the page, each section returns to its **Default state**.

## Limits

- A section is always as wide as the page. Two sections cannot stand side by side. Put widgets side by side inside one section instead.
- Sections cannot be nested.
- A folded section does not accept a widget that you drag. Unfold it first.
