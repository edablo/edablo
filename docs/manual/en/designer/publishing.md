<!-- covers:  -->
<!-- settings: components/InterfacePublishControls.jsx, components/ViewAsMenu.jsx -->
# Publishing

Every page exists twice: as a draft and as a live version. You change the draft. Users see the live version. **Publish** copies the whole draft to live.

![Publish window](../../../screenshots/screen-publish.png)

## What is in the draft

| Waits for a publish | Works at once for everybody |
|---|---|
| Pages, their tabs, sections and widgets | Records: new, changed and deleted |
| Menu: entries, order, roles, icons, thumb bar | Tables and fields, and how fields look in [Databases](../database/fields.md) |
| Logo, colours, font, corners | Users, roles and permissions |
| Record layouts, cards and forms | [Automations](../administration/automations.md) and integrations |

The draft is shared by all designers of your company. A publish sends everybody's changes, not only yours. Talk to the others before you publish when they are in the middle of something.

## Publish

1. Click **Publish** in the top bar (hint: **Publish interface & view version history**). You see the button in **Designer**. It has a strong colour when the draft has changes.
2. The window **Publish interface** opens. It says **You have unpublished changes**.
3. Open **What this publish changes** and read the list.
4. Add a title and a description, so that you can find this version later.
5. Click **Publish to all users**.

![Publish window with the list of changes and the version history](../../../screenshots/setup-publish-window.png)

| Part of the window | What it does |
|---|---|
| **What this publish changes** | Lists each changed item with its kind: **Page**, **Record layout**, **Form**, **Card** or **Navigation** (the menu and the look). The words **new** and **removed** mark items that did not exist before, or go away. "Affects pages" stands at a record layout, form or card and names the pages that show its table. "Saved again, no content change" means that nothing is different for users. |
| Yellow warning | Widgets without a table, for example "2 widgets have no data source". The warning names the page and the widget. Users would see an empty box. You can still publish. |
| Yellow warning with a lock | Tables that some roles cannot see although they can open the page, for example "1 table is closed to people who open these pages". Those people read **You have no access to this table**. The owner can click **Let Office, Driver see it** (with the names of your roles) or **Choose roles…**. Both work at once, before you publish. Other designers ask the owner. You can still publish. |
| **Left from deleted tables** | Record layouts, forms and cards of tables that somebody deleted. They are not published. They come back if you restore the table. **Remove** deletes them for good, from the draft and from live. The part is there only when something is left. |
| **Title** **(optional)** | A short name of the version, up to 120 characters. |
| **Description** **(optional)** | More details, up to 500 characters. |
| "Force refresh" | Reloads the panel of all users within about 2 seconds. Without it they see the message [A new version is available](../getting-started.md#when-a-new-version-is-ready), or get it the next time they open the panel. Use it when the old version causes mistakes. A reload can interrupt somebody who is typing. Off by default. |
| **Publish to all users** | Sends the draft to live. |
| **Cancel** | Closes the window and publishes nothing. |

If the window says "Your draft is live", there is nothing to publish.

If your last change could not be saved, the panel stops and says that nothing was published. Check your connection and publish again.

Pages that you chose to [delete on publish](pages-and-menu.md#delete-a-section-or-a-page) are deleted now. The panel tells you how many.

## Version history

The lower part of the window, **Version history**, keeps the 20 newest versions. The oldest one leaves the list when a new one arrives. The version that users see now has the mark LIVE.

Each row shows the title, the author, the time and what changed. **Details** shows the full list of changes. **Hide details** folds it.

### Return to an older version

![Restoring an older version](../../../screenshots/setup-version-restore.png)

1. Find the version and click **Restore**.
2. Choose the options:
   - "Also reset my draft to this version": your draft becomes the same as the old version. All changes that were not published are lost. Without this option the draft stays as it is. **It still holds the change you are taking back, so the next Publish makes that change live again.** Tick the option, or undo the change in the draft before you publish.
   - "Force refresh": as above.
3. Click **Confirm restore** to make the old version live.

Users see the old version. It appears in the list as a new version with the title "Rolled back to: ...". Newer versions stay in the list, so you can also go back to them.

A restore changes only pages, the menu, the look, record layouts and forms. It never changes records. To bring back records, see [Snapshots](../administration/snapshots.md).

## Preview as a role

With View-As you see your draft as a chosen role sees it. Use it before you publish. The owner and every designer can preview other roles. The server then really answers as the chosen roles.

1. In the top bar, click **View-As**. The menu **Preview draft as** opens.
2. Check one or more roles. A person with several roles sees everything that any of them allows. Or choose **Owner** **(everything)**, with the hint **Owner — see everything, including owner-only items**.
3. Click **Apply preview**. The number on the button is the number of checked roles.

![View-As menu with the role Mechanic checked](../../../screenshots/setup-view-as.png)

| Control | What it does |
|---|---|
| **Apply preview** | Starts the preview with the checked roles. |
| **Preview as user** | Opens a list of people, for the owner and every designer. Choose one to take over all their roles. A person without a role is grey, with the hint **No role yet, so there is nothing to preview**. **Back** returns to the roles. |
| **Viewing as** ... | The bar shows whose view you see. |
| **Exit** | Ends the preview and returns to **Designer**. |

Good to know about the preview:

- It is read-only for the design: you cannot move or set up widgets.
- It shows the draft. **Live** shows the published version.
- Rules from [Visible](visibility.md#visible) work, unlike in Designer.
- The server also answers as the chosen role. A list that is empty in the preview is empty for that role. See [Permissions](../administration/permissions.md#check-it-view-as).
- Rules such as "rows linked to me" still use your own account.
- The preview locks the design, not the records. A record that you change is really changed, with your name.

To see the page of that role on a small screen, open the [phone or tablet preview](device-preview.md) while the role is on.

## Draft safety

- The panel saves the draft by itself. The server keeps the last 20 saved copies of every page as a reserve. There is no screen to open them.
- For your own last steps, use the [undo list](../designer.md#undo-and-the-history-list).
- There is no button that throws the whole draft away. The version marked LIVE has no **Restore** button, so you cannot reset the draft to it. If you must drop big changes, restore the version below it with "Also reset my draft to this version". Users then see that older version too.

## Limits

- You publish everything or nothing. One page alone cannot be published.
- 20 versions are kept. Titles have at most 120 characters, descriptions 500.
- Only people with the design right can publish and restore.

## The beta build

A designer can try the newer test build of edablo on the same workspace. Right-click the **Designer** segment of the mode pill (or press and hold on a phone) and choose to enter the beta build; on the beta build the same place offers **Exit to live build**. The page reloads and you sign in again, because the beta build is a separate program.

The beta build works on your **real data**. Use it to reproduce a problem and to check that a fix works, not for large or destructive test edits. An orange **BETA** badge at the right of the top bar shows where you are; clicking it, or closing the tab, brings you back to the live build. The button is hidden on purpose, so that nobody drifts into routine beta use.
