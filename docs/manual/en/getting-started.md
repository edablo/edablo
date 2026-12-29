<!-- covers: screen:login, screen:section -->
<!-- settings: components/SettingsModal.jsx, components/ShortcutsModal.jsx, components/Sidebar.jsx, components/SidebarFooter.jsx -->
# Getting started

edablo is a panel for your company's own data. It shows tables, boards, calendars, charts and record forms on pages that you design. It runs in the web browser. To install it on your own server, see the [self-hosted guide](../../../selfhosted/README.md), or [without a terminal](own-server.md).

## Sign in

![Sign-in screen](../../screenshots/screen-login.png)

1. Open the address of your panel.
2. Type your email or username and your password.
3. Tick **Remember me (30 days)** to stay signed in on this computer.
4. Click **Sign in**.

If you forgot the password, click **Forgot password?**. A reset link is sent to the email address of the account. New users get an invitation link and choose their own password.

## Two-factor sign-in

Every user can protect their account with a 6-digit code from an authenticator app.

1. Click your name at the bottom of the menu, then **Settings**. In the tab **Account**, click **Set up 2FA**, type your current password and click **Continue**.
2. Scan the QR code with the app and type the code to confirm.
3. Store the 8 recovery codes in a safe place. The panel shows them only once.

If you lose your phone, sign in with a recovery code, or ask the owner to reset two-factor sign-in.

Your company may require it for some people: you then see the setup screen right after signing in (see [Users](administration/users.md#require-two-factor-sign-in)).

## Find your way around

![A page with sections](../../screenshots/page-nf-reports.png)

- **Sidebar (left).** It lists sections and their pages. Click a section to open its first page. You see only what your role allows. The arrow **Collapse menu** shrinks it to icons, and **Expand menu** opens it again. Designers also see the pencil **Edit sidebar** there, which opens the [menu setup](designer/pages-and-menu.md).
- **Top bar.** It shows where you are, **Undo** and **Redo**, search, notifications and the [theme](designer/appearance.md#light-and-dark-for-each-person). Designers also have the switch **Live | View-As | Designer** and **Publish**.
- **Pages.** A page holds widgets. They can be grouped into sections that you can fold. Some pages also have tabs at the top; each tab has its own widgets.
- **Records.** Click a row or card to open the record. The address of the page changes, so you can share a link to it.
- **Search.** Press **Ctrl+K** (**Cmd+K** on a Mac) and type at least 2 characters.
- **Undo.** **Ctrl+Z** takes back your last change. The history is cleared when you reload the page.

Changes made by other people appear on your screen on their own. See [When other people change something](#when-other-people-change-something).

### Go back from a record

An open record is part of the address of the page. So the **Back** button of the browser closes the record, and **Forward** opens it again.

## The guided tour

An owner sees a short tour at the first visit. Small boxes explain the menu, the switch **Live | View-As | Designer**, adding a widget, templates and help. **Next** goes on, **Done** ends this part, and **Skip** ends the whole tour.

- A box appears only when the thing it explains is on the screen. So a part of the tour can come later, for example when you switch to **Designer** for the first time.
- The panel remembers in your account that you saw it. It does not start again on another computer.
- To see it again, click the question mark **Help** in the top bar and choose **Show getting started guide**.

## When other people change something

You do not need to reload the page. Tables, open records, comments, number tiles and charts update by themselves.

When somebody else changes a value that you see, the cell lights up for a moment. Hover it to read who did it, for example "Changed by Anna": it stays as long as the pointer is on the cell. In an open record the initials of the person appear next to the field. Your own changes do not light up.

When two people save the same value one after the other, the last one wins. If somebody saves a few seconds after you, your screen shows the new value after about five seconds.

## When the connection is lost

| What you see | What it means | What to do |
|---|---|---|
| **Reconnecting…** | The panel has lost the server for a moment, for example during an update. | Wait. It usually takes a few seconds, and the message goes away by itself. |
| **Connection lost** | The server has not answered for about 25 seconds. Changes made now are not saved. | The panel keeps trying. **Retry now** tries at once. Check your internet connection. |
| **Scheduled maintenance** or **Database service is restarting** | You can look at the data, but nothing can be saved for a few minutes. | Wait with your changes until the message is gone. |

## When a new version is ready

A message at the bottom says **A new version is available**. It appears after an update of edablo and after somebody published new pages.

- **Refresh** loads the new version. Finish what you are typing first.
- The clock (**Remind me in 5 minutes**) hides the message for five minutes.
- If the person who published chose to force the refresh, the screen says "Updating to the latest version" and the page reloads by itself.

## Keyboard shortcuts

Press **?** to open the list **Keyboard shortcuts**. It does not open while you type in a field. **Close** or **Esc** hides it.

| Keys | What they do |
|---|---|
| **Ctrl+K** | Search, and jump to a page or a record |
| **?** | Show this list |
| **Ctrl+Z** | Undo the last change |
| **Ctrl+Shift+Z** | Redo (**Shift** is the key with the arrow up) |
| **Ctrl+F** | Find in the table that you use |
| **Esc** | Close the window or menu on top |
| Arrow up, arrow down | Move through the search results |
| **Enter** | Open the selected result |

On a Mac, use **Cmd** instead of **Ctrl**.

## Settings

Click your name at the bottom of the menu, **Account & settings**. The menu has three entries: **Settings**, **Recent operations** (your last changes of many records at once) and **Log out**.

![Settings window, tab Account](../../screenshots/admin-settings-window.png)

The window has three tabs.

- **Account**: your photo, password, two-factor sign-in and **Sign out everywhere**. Name, email and role are managed by the owner. See [Your account](administration/account.md).
- **Language**: the language of menus, buttons and messages.
- **About**: the version of edablo.

### Language

Choose English, German, Spanish, Italian or Polish. The language is yours only. It does not translate your data, or the names of pages, fields and buttons that your company typed. Screens for designers and administrators are in English.

### About

![Settings window, tab About](../../screenshots/admin-settings-about.png)

| Item | What it shows |
|---|---|
| App version, Version, Build date | Which version you use. Give these when you report a problem. |
| Commit | The exact build. The icon **Copy commit ID** copies it. |
| Status | "Up to date" or "New version available". On a self-hosted panel the owner also reads here that a newer release of edablo is out, and how to update. |
| **Refresh now** | Appears when a newer version is ready, and loads it. Otherwise you get it the next time you open the panel. |
| Source code, Licence (AGPL-3.0) | Links to the code of edablo and its licence. |
| Installation | Only for the owner of a self-hosted panel: one company or many. See [Companies](administration/companies.md). |

## On a phone

The panel switches to one column, and the sidebar opens from the menu button. **Close menu** hides it. Your company can also put up to 4 pages in a [bar at the bottom](designer/pages-and-menu.md#phone-thumb-bar). For the wide layout, tick **Desktop site** in your browser. Designing is a desktop task.

## Build your first app

For the owner of a new panel. Do the steps in this order, because each one needs the one before it. The example is a small rental company.

1. **Switch to Designer** in the top bar. You need the [design right](designer.md#turn-it-on). In **Live** the owner of such a panel does not see the group **Workspace** in the menu.
2. **Make the tables.** Open **Workspace → Databases** and add **Equipment**, **Customers** and **Rentals**. See [Tables](database/tables.md#add-a-table).
3. **Add the fields**, for example a daily price in **Equipment** and two dates in **Rentals**. See [Fields](database/fields.md#add-a-field).
4. **Link the tables.** In **Rentals**, add one link to **Equipment** and one to **Customers**. See [Link tables together](database/overview.md#link-tables-together).
5. **Type two or three records**, so that you see something on your page.
6. **Open the tables for your team.** A new table is closed. See [Who can see a table](database/tables.md#who-can-see-a-table).
7. **Make a page** with a table on it, and switch its columns on. See [Your first page](designer.md#your-first-page).
8. **Publish.** Until then only designers see the page. See [Publishing](designer/publishing.md).

To save the first hour, start from a [template](designer/templates.md): it brings the tables and the pages.

## Next steps

- [Plan your tables](database/overview.md#plan-your-tables)
- [Design your first page](designer.md#your-first-page)
- [Invite your team](administration/users.md)
- [Data widget and views](views/data-widget.md)
