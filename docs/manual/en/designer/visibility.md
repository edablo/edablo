<!-- covers:  -->
<!-- settings: components/widgetConfig/SectionVisibleWhenCfg.jsx, components/widgetConfig/SectionStatWhenCfg.jsx, components/widgetConfig/ViewVisibleWhenCfg.jsx, components/widgetConfig/WidgetVisibleWhenCfg.jsx -->
# Access and visibility

Two chapters of the setup window decide if a person sees an item.

| Chapter | Question it answers | Is it protection? |
|---|---|---|
| **Access** | Who may see it? It depends on the role. | Yes. The server does not send the item to other roles. |
| **Visible** | Is it useful now? It depends on the data. | No. It only keeps the page tidy. |

Examples: Invoices are only for Office: use **Access**. The section Overdue is only needed when something is overdue: use **Visible**. You can use both on one item. Then both must allow it.

## Access

![Access of the widget Invoices, with only the role Office checked](../../../screenshots/setup-access.png)

1. Open the setup window and the chapter **Access**.
2. Open the role menu. Uncheck a role to take the item away from it.

The [role menu](../common-controls.md#choose-roles) is the same everywhere. The default is **All roles**. If you uncheck all, only the owner sees the item.

You can limit every level of a page. Each level can only make the group smaller:

1. A [section of the menu](pages-and-menu.md#roles-of-a-section-and-of-its-pages)
2. A page
3. A [tab of the page](pages-and-menu.md#settings-of-a-tab)
4. A [section](sections.md)
5. A widget
6. A button, a filter or an action in a widget

Example: the page Invoices is for Office only. A widget on it has **All roles**. Mechanic still does not see the widget, because it cannot open the page.

### Hide an item from the owner

The owner always has access, so the role menu cannot take the owner away. If an item is there for somebody else and only gets in your way, turn on **Hide from owner in Live** in the same chapter. You find it for a section and for a widget, on a page and in a record layout.

- In **Live** the owner no longer sees the item. All other roles see it as before.
- It works only for an owner who can also open Designer. An owner without Designer still sees the item, because they could not bring it back.
- With several owners it counts for each of them who can open Designer. The switch belongs to the item, not to one person.
- In **Designer** the item stays, with a small crossed-out eye in its corner. Turn the switch off to bring it back.
- With **View-As** you see what the chosen role sees, so the item is there.
- It is only for a tidy screen. It protects nothing, and the item still goes to a PDF. To leave it out of the PDF too, turn off **Include in PDF export**.
- If only the owner sees the item, the switch is grey. Otherwise nobody would see it.

What people see when they have no access:

- The menu entry, tab, section or widget is simply not there. There is no grey box.
- If they open the address of a page, they read "This page is not available for your role."

**Access** hides an item of a page. To protect a table or a field everywhere, also in search and in exports, use [Permissions](../administration/permissions.md).

## Visible

The chapter has two states:

| Choice | What it does |
|---|---|
| **Always** | The item is always there. This is the default. |
| **Conditional** | The item appears only when your rule is true. |

You can set it for a section, a widget and a page tab. [Buttons and badges](buttons.md) have their own conditions. Master detail has no chapter **Visible**. Put it in a section of its own and set the rule there.

### Ask a number

On a page, a rule always asks about a number from a table. Example: show the section Overdue when the number of overdue bookings is more than 0.

![The section Overdue shows only when more than 0 bookings are overdue](../../../screenshots/setup-visible-when.png)

1. Open the chapter **Visible** and choose **Conditional**.
2. Choose the table, for example Bookings.
3. Choose what to calculate. Without a change, the rule counts the records. A sum or an average works as in a [stat tile](../widgets/stat.md).
4. Under **Filter**, add conditions, for example To is before today and Status is Out. See [Filters](filters.md).
5. Under "Show the section when the number", choose the comparison and type a number.

| Comparison | True when the number |
|---|---|
| **is more than** | is larger than yours. This is the default, with 0. |
| **is at least** | is the same or larger |
| **is less than** | is smaller than yours |
| **is at most** | is the same or smaller |
| **is** | is exactly the same |
| **is not** | is any other number |
| **is anything but zero** | is not 0. You type no number. |
| **is zero or nothing** | is 0, or there is no result. You type no number. |

The panel checks the number when the page opens, after data changes, and every 20 seconds.

### A section

The chapter has the title **When this section appears**. A section has one more setting, **When it does not match**:

| Choice | What it does |
|---|---|
| **Hide** | The section disappears with everything in it. This is the default. |
| **Collapse** | The section stays folded. People see that it exists and can open it. |

### A widget

Choose **Always** or **Conditional**, then set the number as above. The other widgets move up to fill the empty place.

### A page tab

The chapter has the title **When this tab appears**. Only **A table** can be chosen under "Ask about". **This record** is grey, because a page tab does not belong to a record. If the rules hide all tabs of a page, the first tab stays, so that the page is never empty.

### On a record card

In a [record layout](record-layouts.md) the panel knows which record is open. So a rule can ask about the record itself.

![The section Billing of a booking card shows only when the Status is Returned](../../../screenshots/setup-visible-when-record.png)

| "Ask about" | What the rule checks |
|---|---|
| **This record** | Fields of the open record. Example: show the section Billing when Status is Returned. |
| **A table** | A number, as on a page. |

With **A table**, the setting **Count** has two choices:

| Choice | What it counts |
|---|---|
| **A whole table** | All records of any table that match your filter. |
| **Linked to this record** | Only records linked to the open one. Choose the link field under **Through which link**. Example: show the section Service on a machine when its number of open service jobs is more than 0. |

A widget on a record card asks only about the record. To use a number there, set the rule on its section.

## Test your rules

- In **Designer** you always see every item, so that you can edit it.
- To check the result, use [View-As](publishing.md#preview-as-a-role) with the role, or **Live** after you publish.

## Good to know

- Do not use **Visible** to hide secrets. A hidden widget can appear at any moment, and its data is not protected. Use **Access** and [Permissions](../administration/permissions.md).
- While the number is loading, the place stays empty for at most 1.5 seconds. If there is still no answer, the item appears.
- If a later check fails, for example without internet, the last known answer stays.
- A rule that is not finished, for example without a table, shows the item.
- A hidden section also leaves the bar with section names at the top of the page.
