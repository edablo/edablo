<!-- covers: screen:designer, screen:add_widget, screen:widget_setup, screen:publish -->
<!-- settings: components/UndoHistoryMenu.jsx, components/widgetConfig/TableSightNote.jsx -->
# Designer

In Designer mode you build pages: you add widgets, move them, and set them up. Your changes stay in a draft. Users see them only after you publish.

![Designer mode](../../screenshots/screen-designer.png)

## The parts of the designer

| Chapter | What you learn there |
|---|---|
| [Pages and menu](designer/pages-and-menu.md) | Add pages, tabs on a page, the menu, roles, kiosk screens |
| [Sections](designer/sections.md) | Split a page into parts that fold |
| [Widgets](designer/widgets.md) | Add, move, copy and set up widgets; every chapter of the setup window |
| [Views](designer/views.md) | Show the same records as a table, a board and a calendar in one widget |
| [Access and visibility](designer/visibility.md) | Who sees an item, and when it appears |
| [Preview on a phone or tablet](designer/device-preview.md) | See a page in the size of a phone or tablet before you publish |
| [Publishing](designer/publishing.md) | Draft and live, version history, preview as a role |
| [Templates](designer/templates.md) | Start from a ready-made page or app |
| [Appearance](designer/appearance.md) | Logo, colours, font, corners, light and dark |
| [Filters](designer/filters.md) and [user filters](designer/user-filters.md) | Fixed conditions, and filters that people operate |
| [Columns](designer/columns.md), [grouping and sorting](designer/grouping-sorting.md), [colours](designer/colors.md) | How rows look and in which order |
| [Interactions](designer/interactions.md), [buttons](designer/buttons.md), [badges](designer/badges.md) | What people can click |
| [Record layouts](designer/record-layouts.md) and [forms](designer/forms.md) | The screen of one record |
| [Print and export](designer/print-export.md), [AI Extract](designer/ai-extract.md) | PDF files, labels, data read from documents |

## Turn it on

People with the design right see the switch **Live | View-As | Designer** in the top bar. The owner can give this right under [Users](administration/users.md).

- **Live** shows the published panel as users see it. Everyone starts here.
- **View-As** previews your draft as a chosen role. The owner and every designer can do this. See [Publishing](designer/publishing.md#preview-as-a-role).
- **Designer** lets you edit the draft.

The choice stays until you close the browser tab or sign out. The next time you start in **Live** again.

### Who may do what

A person with the design right builds like the owner. The owner keeps only the things that decide who may do what, and the company itself.

| Action | Owner with the design right | Other people with the design right |
|---|---|---|
| Set up widgets, move and resize them, duplicate, delete | Yes | Yes |
| Page tabs, page settings, menu, logo and colours, publish | Yes | Yes |
| Add a widget, paste a widget | Yes | Yes |
| Add a section, move sections, move a widget to another section | Yes | Yes |
| Tables and fields, automations, notification rules | Yes | Yes |
| Preview as another role | Yes | Yes |
| See all data, also hidden fields and rows outside row rules | Yes | Yes |
| See the e-mail addresses of colleagues in the history, in comments and in person fields | Yes | Yes |
| The list of users, their roles and the design right, role names | Yes | No |
| Table access, row rules, who may see, edit or add on a field | Yes | No |
| Tokens, API keys, two-factor rule, image domains, AI settings, plan | Yes | No |

**A designer sees all data of the company**, like the owner: salaries, prices, margins. Give the design right only to people you trust with all of it. In **View-As** a designer sees what the chosen role sees. Everybody else sees the names of colleagues, not their addresses.

## Your first page

A page shows records from a table, so you need a table first. If you have none, start with [Build your first app](getting-started.md#build-your-first-app).

1. Switch to **Designer**.
2. Click the pencil **Edit sidebar** at the bottom of the menu. Click **Add section**, then **Add subsection**, and give both a name. A subsection is a page.
3. Close the window. Click the new page in the menu. It already has one empty section, the box with the text "Page section — click to configure".
4. Hover over the empty area below that box and click **+**. Pick **Table**.
5. In the setup window, open **Data Source** and choose a table, for example Equipment. The widget now says "No columns selected".
6. Open **Columns** and click **Show all**, or click the eye of each column that you want. See [Columns](designer/columns.md).
7. To let people add records here, open **Interactions** and switch on **Add row**. See [Interactions](designer/interactions.md#row-operations).
8. Close the window. Click **Publish** in the top bar, then **Publish to all users**.

A new table is closed for your team. Open it, or they read **You have no access to this table** in place of the widget: see [Who can see a table](database/tables.md#who-can-see-a-table). To check, choose a role under **View-As**.

### A table that your team cannot see

You see every table in Designer, so a closed one looks normal to you. The setup window tells you: in **Data Source**, a yellow note names who sees the table and which roles can open this page without seeing it.

- The owner clicks **Who can see this table** in the note and chooses the roles. It works at once.
- Other designers read the note and ask the owner.
- If the table is closed on purpose, limit the widget or the page to the same roles under [Visibility](designer/visibility.md). The note then goes away.

The window **Publish** shows the same for all pages that you are about to publish.

## Add a widget

![Add widget window](../../screenshots/screen-add-widget.png)

Hover over the gap between rows of widgets and click **+**. The **Add widget** window opens. Click a widget to add it. The setup window opens by itself. All details are in [Widgets](designer/widgets.md#add-a-widget).

## Set up a widget

![Widget setup window](../../screenshots/screen-widget-setup.png)

Right-click a widget and choose **Settings**. If it shows records, for example a table or a board, right-click its toolbar, the empty strip at its top. A double-click also works for simple widgets such as a text, a stat tile or a chart. Changes save by themselves. The [setup window](designer/widgets.md#the-setup-window) has one chapter for each kind of setting.

## Publish

![Publish window](../../screenshots/screen-publish.png)

1. Click **Publish** in the top bar.
2. Read **What this publish changes**.
3. Add a short note if you want, and click **Publish to all users**.

Users then see the new version. See [Publishing](designer/publishing.md) for the version history and for restoring an older version.

## Edit the menu

In Designer, click the pencil under the sidebar menu. You can add, rename, reorder and hide sections and pages, pick icons and colours, and limit them to roles. See [Pages and menu](designer/pages-and-menu.md).

## Tools in the top bar

These icons appear only in **Designer**.

| Icon | What it does | Default |
|---|---|---|
| Lock | Stops sections and widgets from being moved or resized. The page shows "Layout locked". Useful on a touch screen. Setup windows still work. | Off |
| Dashed square | Shows layout guides: an outline around every widget and section, and every place where you can insert something. | Off |
| Two arrows pointing inward | Appears while a record window that you can resize is open. It returns the window to its saved width. A second click sets the automatic width, 75% of the screen. | |

The lock and the guides are remembered in this browser.

## Undo and the history list

Every change in Designer can be taken back: moving, adding, deleting, and each setting. Changes to records are in the same list.

![Undo history with three steps](../../screenshots/setup-undo-history.png)

- **Undo**: press **Ctrl+Z**, or click the left arrow in the top bar.
- **Redo**: press **Ctrl+Shift+Z** or **Ctrl+Y**, or click the right arrow. On a Mac use **Cmd**.
- **Undo history**: the small arrow next to them opens a list of your steps, such as "Appearance — Invoices by status" or "Deleted Invoices per month". **Current state** marks where you are. Click a step to go back to just before it. Steps that you took back are still in the list; click one to bring it back.

Good to know:

- The list holds up to 200 steps. It lives in this browser tab. When you reload the page, it is empty.
- The shortcuts do nothing while you type in a field.
- If you take back some steps and then change something new, the steps that you took back are gone.
- To return to an older state after a reload, use the [version history](designer/publishing.md#version-history).

## Two people on the same page

The panel saves your page about half a second after a change. If somebody else changed the same page after you opened it, your save is refused, so nobody loses work without knowing. The message offers a reload. Reload the page and repeat your last change.

## Limits

- Designing is a desktop task. On a phone, people see one column, in the order from top to bottom.
- A page design cannot be edited in **Live** or **View-As**, also not by the owner.
