<!-- covers:  -->
<!-- settings: components/SidebarSetupModal.jsx, components/SidebarSetupHeader.jsx, components/SidebarSetupSection.jsx, components/SidebarNav.jsx, components/SidebarNavMenu.jsx, components/Sidebar.jsx, components/UnlinkedPagesPanel.jsx, components/DanglingEntriesPanel.jsx, components/ViewTabs.jsx, components/PageSettingsPanel.jsx, components/widgetConfig/DisplayTabs.jsx -->
# Pages and menu

The menu on the left has two levels: sections, and pages inside them. In the setup windows a page is called a subsection. A page can also have tabs at the top. This chapter covers the menu, page tabs and the settings of a whole page.

You need the [design right](../designer.md#turn-it-on) and the **Designer** mode. All changes go to the draft. Your team sees them after you [publish](publishing.md).

## Open the menu setup

Click the pencil **Edit sidebar** at the bottom of the menu. The **Sidebar Setup** window opens.

![Sidebar Setup window with the pages of the section Rental](../../../screenshots/setup-sidebar.png)

The window has no **Save** button. It saves when you close it with the X, with **Esc**, or with a click outside. While it is open, the real menu behind it already shows your changes. A message confirms the save: "Saved to draft. Publish to show it in Live and to your team."

If another person changed the menu while you had the window open, your save is refused. Reload the page and make the change again.

The upper part of the window holds the logo, colours, font and corners. See [Appearance](appearance.md).

## Sections and pages

### Add

1. Click **Add section** at the bottom of the list. Type a name.
2. Open the section with the arrow and click **Add subsection**. Type the name of the page.
3. Close the window and click the page in the menu. It is empty and ready for [widgets](widgets.md).

To start from a ready-made page, click **From template** in the window. See [Templates](templates.md).

### Controls of a section row

| Control | What it does | Default |
|---|---|---|
| **Reorder** (dotted handle) | Drag to change the order of sections. A line shows where the section will land. | |
| **Expand** / **Collapse** | Opens or folds the list of its pages in this window. It does not change the menu. | Folded |
| Icon | Opens the [icon picker](#icons). | No icon |
| Name | Click and type. **Enter** accepts. | "New section" |
| Roles | [Which roles](../common-controls.md#choose-roles) see the section. | All roles |
| **Visible - hide** / **Hidden - show** (eye) | Hides the section from the menu for everybody. | Visible |
| **Duplicate section** | Copies the section with all its pages and everything on them. The copy has "copy" at the end of its name. | |
| **Delete section** | Click twice. The second click, **Click again to delete**, must come within 2.5 seconds. | |
| **Add subsection** | Adds a page at the end of the section. | |

### Controls of a page row

| Control | What it does | Default |
|---|---|---|
| **Reorder** (dotted handle) | Drag to change the order, or drop the page into another section. | |
| Icon and name | As for a section. | "New subsection" |
| Roles | Which roles see the page. | All roles |
| **Put on the phone thumb bar** / **On the thumb bar - remove** (phone icon) | Shows the page in the bar at the bottom of a phone screen. See [Phone thumb bar](#phone-thumb-bar). | Off |
| **Visible - hide** / **Hidden - show** (eye) | Hides the page from the menu. | Visible |
| **Duplicate** | Copies the page with its tabs, sections and widgets. | |
| **Delete subsection** | Click twice to delete the page entry. See [below](#delete-a-section-or-a-page). | |

### Roles of a section and of its pages

Both choices count. A person sees a page only when their role may see the section **and** the page. If a section is open only to Office, a page inside it is never visible to Mechanic, also when the page is set to **All roles**. The server checks this, so a person cannot open the page by typing its address. They see "This page is not available for your role."

### Icons

Click the icon button to choose a picture for a section, a page, a title or a button. Type in **Search icons…** to find one. The bin next to the button removes the icon.

### Delete a section or a page

When you delete an entry that has a page, the panel asks: "Also delete 1 page when you publish?"

- **Delete on publish**: the pages go away with your next publish. Until then your team still sees them. The panel keeps a copy of each page. If you put the page back in the menu before you publish, it is kept.
- **Keep pages**: only the menu entry goes away. The page waits in [Pages not in the menu](#pages-not-in-the-menu).

## Change the menu without the window

In **Designer** you can also work directly on the menu.

- Hover an entry. A dotted handle appears. **Drag to reorder** moves a section. **Drag to move** moves a page, also to another section.
- Right-click an entry for this menu:

| Menu item | What it does |
|---|---|
| **Rename** | Type a new name in place. |
| **Add subsection** | Adds a page to the section. Sections only. |
| **Duplicate** | Copies the entry and its pages. |
| **Move up**, **Move down**, **Move to top**, **Move to bottom** | Change the position of a section. |
| **Move to section** | Opens a list of the other sections. Pick one to move the page there. Pages only. |
| **Hide** / **Show** | Takes the entry out of the menu, or brings it back. |
| **Delete** | Click twice. **Ctrl+Z** restores it. |
| **Open in Setup** | Opens **Sidebar Setup**. Sections only. |

![Right-click menu of the page Service in the menu, with the list of sections unfolded](../../../screenshots/setup-sidebar-menu.png)

A hidden entry stays in your menu in Designer, faded, with the hint "Hidden — visible to you in Designer, gone in Live". Each of these changes is one step in the [undo list](../designer.md#undo-and-the-history-list).

## What users see

- A click on a section opens its first page.
- **Collapse menu** shrinks the menu to icons. **Expand menu** opens it again. When the menu is narrow, hover a section to see its pages.
- On a phone the menu is behind the menu button. **Close menu** hides it again.
- The owner and designers also see the group **Workspace** with Databases, Users and other tools. People with the design right see it only in **Designer** mode, not in **Live**. You cannot edit or remove this group. People without these rights do not see it.

## Phone thumb bar

The thumb bar is a row of up to 4 pages at the bottom of a phone screen, close to the thumb. Use it for pages that people open many times a day, such as Today's deliveries.

1. Open **Sidebar Setup** and unfold the section.
2. Click the phone icon in the row of the page. The counter at the top of the window, **Entries on the phone thumb bar**, shows for example 2/4.
3. Give each of these pages an icon and a short name.

The order is the order of the menu. When 4 pages are chosen, remove one before you add another. If no page is chosen, the bar does not appear. People see only the pages that their role allows.

![Phone screen with four pages in the thumb bar](../../../screenshots/daily-phone-thumb-bar.png)

## Pages not in the menu

A page stays in the panel when you remove its menu entry and choose **Keep pages**. The list **Pages not in the menu ·** at the bottom of **Sidebar Setup** shows these pages with their number. It appears only when there is at least one.

For each page you see its size, how many fields it uses, its tables, and when it was last edited. "draft ≠ live" means that the page has changes that were never published.

- **Open** shows the page in a new browser tab. Only people who can design can open it this way.
- **Delete** (**Delete permanently**) removes the page from the draft and from live. The button changes to **Click again**, with the hint **Click again to delete permanently**. The panel keeps a copy on the server, but there is no button to restore it. If you may need the page, keep it.

## Menu entries with no page

The list **Menu entries with no page ·** shows the opposite case: the menu has an entry, but its page does not exist. Users who click it read "This page no longer exists." Remove the entry, or open it in Designer and build the page again.

## Tabs on a page

One page can have several tabs. Each tab has its own sections and widgets. Use tabs when one subject needs several screens, for example a page Fleet with the tabs Available, Rented and In service.

Page tabs are called views in the menus. Do not confuse them with the [views of a widget](views.md). A page tab changes the whole page. A widget view changes one widget.

![The page Fleet with three tabs and the right-click menu of the tab Rented](../../../screenshots/setup-page-tabs.png)

1. In **Designer**, click **Add view** in the row at the top of the page.
2. Double-click the new tab and type a name. **Enter** accepts.
3. Drag tabs to change their order.

Right-click a tab (on a touch screen, hold it) for the other actions. The hint reads **Right-click for view options**.

| Menu item | What it does |
|---|---|
| **Rename** | Type a new name in place. |
| **Settings** | Opens the settings of the tab, see below. |
| **Duplicate** | Copies the tab with everything on it. The copy has "(copy)" in its name and stands last. |
| **Hide view** / **Show view** | Hides the tab from users. In Designer it stays, crossed out. |
| **Delete view** | Click twice. It deletes the tab with all its widgets. The last tab cannot be deleted. |

Users see the row of tabs only when they can see at least 2 tabs. The address of the page contains the tab, so a copied link opens the same tab.

### Settings of a tab

![Settings of the page tab Rented](../../../screenshots/setup-page-tab-settings.png)

The window has three chapters: **Title & frame**, **Access** and **Visible**.

| Setting | What it does | Default |
|---|---|---|
| **Label** | The name on the tab, with an icon in front. **Remove icon** (the bin) takes the icon away. | "View 1", "New view" |
| **Copy link** (under **Page actions**) | Shows a button at the top right that copies the address of this tab. | On |
| PDF button (under **Page actions**) | Lets people save the tab as a PDF. Paper direction, colours, roles and the file name are explained in [Print and export](print-export.md). | On |
| **Access** | Which roles see the tab: "Who can see this view". Other roles do not see the tab at all. | All roles |
| **Visible** | Shows the tab only when a number meets a condition. See [Access and visibility](visibility.md#a-page-tab). | Always |

Page actions belong to the tab. If you do not want a PDF button, switch it off in each tab.

## Page settings

Click the gear at the right end of the row at the top of the page. The window **page settings** holds the settings of the whole page, for all its tabs.

![Settings of the page Production with kiosk mode on](../../../screenshots/setup-page-settings-kiosk.png)

### Kiosk / TV

**Kiosk / TV** turns a page into a screen for a wall: a TV in the workshop or a tablet at the gate.

| Setting | What it does | Default |
|---|---|---|
| **Kiosk mode** | Hides the menu, the top bar and the phone thumb bar for everybody who opens this page. The page reloads by itself. | Off |
| **Reload every (s)** | Seconds between two reloads, from 15 to 3600. Another number is changed to the nearest allowed one. | 120 |
| **Apply interval** | Saves the number from **Reload every (s)**. Without this click the old number stays. | |
| **Keep the screen awake** | Asks the browser not to switch the screen off. Some browsers do not support it. Then set the sleep time of the device itself. | On |

How a kiosk page behaves:

- People can still work on it: open records, type and save.
- While a form has unsaved changes, the page does not reload. A line at the top says "Auto-refresh paused - this page has unsaved changes."
- If a save fails, a message stays on the screen with **Retry**. The page does not reload until somebody handles it.
- A page in a background browser tab does not reload.

Set it up last. Kiosk mode also hides the menu and the top bar for you in Designer, and the **Publish** button with them.

1. Finish the page and switch **Kiosk mode** on.
2. Open another page: type its address, or use the **Back** button of the browser.
3. Click **Publish** there.
4. On the TV, sign in as a user with only the roles that the screen needs, and open the address of the page.

To switch it off, open the page in Designer. The gear is still there.

## Limits

- The thumb bar holds at most 4 pages.
- Tabs and menu names are the same for all languages. The [interface language](../getting-started.md#language) does not translate them.
- Roles and hiding work on whole sections, pages and tabs. To limit a single widget, see [Access and visibility](visibility.md).
