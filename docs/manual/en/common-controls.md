<!-- covers:  -->
<!-- settings: *, components/widgetConfig/PanelPrimitives.jsx, components/widgetConfig/StaleFieldNote.jsx -->
# Common controls

Some buttons and pickers look and work the same in every window of edablo. This chapter describes them once. Other chapters only name them.

![Setup window with the role menu open](../../screenshots/setup-common-controls.png)

## Buttons and icons

| Control | What it does |
|---|---|
| **Save** | Writes what you changed. Many windows have no **Save** button: they save by themselves after each change. |
| **Cancel** | Closes the window or the question and keeps everything as it was. |
| **Close** | Closes the window. In windows that save by themselves, your changes stay. |
| **Done** | Finishes the current step and returns to the window below. |
| **Back** | Returns to the previous step or list. |
| **Edit** | Opens the item so that you can change it. |
| **Delete** | Removes the item for good, or moves it to the trash when the window says so. The first click only arms the button, or opens a question. |
| **Remove** | Takes the item out of this list or setting. The thing it pointed at usually stays. |
| **Duplicate** | Makes a second item with the same settings, next to the first one. |
| **Copy** | Puts the item on the clipboard. You paste it somewhere else. |
| **Copied** | Replaces the word **Copy** for a moment, so that you know it worked. |
| **Clear** | Empties a field or removes a choice. |
| **Reset** | Returns a setting to the value it had before anyone changed it. |
| **Refresh** | Reads the data again from the server. |
| **Retry** | Tries a failed action one more time. |
| **Show** and **Hide** | Make an item visible or invisible without deleting it. They often look like an open eye and a crossed eye. |
| **Expand** and **Collapse** | Open and fold a part of a list, a tree or a panel. They look like small arrows. |
| **Search** | Narrows a list while you type. Capital letters do not matter. |
| **Drag to reorder** | The dotted handle at the start of a row. Hold it and move the row up or down. |

## Click twice to delete

Small delete icons ask you to confirm with a second click.

1. Click the bin. It turns red.
2. Click it again within about 3 seconds to delete.
3. Move the pointer away, wait, or press **Esc** to keep the item.

Bigger deletes open a question in the middle of the screen instead.

## Closing windows and menus

- Press **Esc** to close the window or menu on top.
- Click outside a menu, a picker or a window to close it.
- If several windows are open, only the top one closes.

## Pick one, pick many

| Control | How it works |
|---|---|
| Drop-down list | The text **— select —** means that nothing is chosen yet. Long lists have a search box at the top. If a setting may stay empty, the box and the first entry say what that means, for example **(none)** or **(primary field)**. Choose that entry, or **Clear selection**, to clear the setting. |
| Row of buttons | Two to five choices side by side. The chosen one has the main colour of your panel. |
| Switch | On or off. The change works at once. |
| Number field | Type a number. If it is outside the allowed range, the panel changes it to the nearest allowed number. |
| Text field | Press **Enter** or click outside to accept the text. |
| Name in a list | Double-click to rename. **Enter** accepts, **Esc** returns the old name. |
| Icon button next to a name | Opens the [icon picker](designer/pages-and-menu.md#icons). The bin next to it removes the icon. |
| Small **i** | Hover it, or tap it, to read a longer explanation of the setting. |

A greyed control does nothing in this situation. Hover it: a hint often says why.

## Choose roles

Pages, menu entries, widgets, buttons and filters use the same role menu. The button shows the current choice and a count, for example 3/5. The owner is always part of the count.

| Choice | Who has access | Good to know |
|---|---|---|
| **All roles** | Everybody. This is the default. | Roles that you create later are included as well. |
| **Owner only** | Only the owner. | Uncheck every role to get the same result. |
| A check mark next to a role | Only the checked roles, and the owner. | Roles that you create later are not included until you check them. |

- The owner has a lock in the list. You cannot take access away from the owner.
- The button reads "All except ..." when one or two roles are left out.
- If you check every role, the choice becomes **All roles** again.

Some lists have a filter that looks similar, with the hint **Filter by role**. It only narrows the list that you look at. It shows people who have at least one of the checked roles. It does not change any access.

To create and rename roles, see [Roles](administration/roles.md).

## A setting that points at a missing field

Settings remember the field they use. If somebody deletes the field, or you choose another table, the setting shows a yellow note: "Previously set to ..., which is no longer available on this table." When the name of the field is no longer known, the note says **a field** instead of the name.

- Pick another field to repair the setting.
- Click **Clear stale field** to remove the old choice.

## When something does not save

The panel shows a message when a change was refused. Read it: it says who changed the item first, or which value is wrong. Your typed text stays on the screen when that is possible, so you can copy it and try again.
