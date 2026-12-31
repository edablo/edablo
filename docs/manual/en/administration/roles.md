<!-- covers: screen:roles -->
<!-- settings: pages/RolesPage.jsx, components/RowScopePanel.jsx, components/RoleSightPanel.jsx -->
# Roles

A role is a named group of people, such as Driver or Office. Pages, widgets, buttons, fields, rows and tables can be opened for chosen roles. Open **Workspace → Roles**. Only the **owner** can open this screen. It cannot be given to a role or to a designer.

How all rules work together is in [Permissions](permissions.md). This chapter describes the screen.

![Roles screen](../../../screenshots/screen-roles.png)

The screen has three parts: the list **Roles**, **Row visibility** and **What a role sees**.

## The list of roles

1. Click **Add a role** and type a name, at most 32 characters.
2. Drag the handle (**Drag to reorder**) to change the order. Every list of roles in the panel uses this order.
3. Click **Save changes**. Nothing is stored before that. **Reset** returns to the saved list.

| Item | What it does |
|---|---|
| Name | Click and type to rename. All rules that use the role stay, because they point to the role and not to its name. |
| Number at the right | How many people hold the role. Hover it for their names. Click **Manage in Users** to see them in [Users](users.md). **No users yet — open Users** stands there when nobody has it. |
| Cross (**Deactivate role**) | Takes the role out of the lists. If people still hold it, the panel warns you. Confirm with **Deactivate** or leave with **Cancel**. People keep the role until you change their account, and it works again when you add it back. |

You can have up to 20 roles. The role owner is always there. It cannot be renamed into an ordinary role, limited or removed.

![List of roles with the people who hold the role Driver](../../../screenshots/admin-roles-list.png)

## Row visibility

Here you limit which **rows** of a table a role sees. Example: a driver sees only own deliveries.

![A row rule for drivers: only deliveries linked to the signed-in person](../../../screenshots/admin-roles-row-visibility.png)

### First: the People table

Rules such as "rows linked to me" must know which row of your data is the signed-in person.

1. Under People table choose the table with your people, for example Employees.
2. Choose its e-mail column at **Pick the e-mail column**.
3. The address there must be the same as the one the person signs in with.

From then on only the owner and a designer can write in that column, because it says which login belongs to which person. A change by anybody else is not saved, also in a form and in an import. A change counts at once.

While it says **Not set — link rules refused**, rules through a link to a person cannot be saved. Rules on other fields work.

### Add a rule

1. Choose the table at **Pick a table** and click **Restrict a table**.
2. Click the role, for example Driver. A chip for each role shows whether it has a rule. **no conditions — sees every row** means no limit.
3. Build the condition under Visible rows. It works like any [filter](../designer/filters.md), with "and", "or" and groups.
4. To say "the signed-in person", press the person button next to the value. It writes `{{currentUser}}`. It works in a text field that holds the e-mail (with the operator "is"), in a user field, and in a link to the People table.
5. Click **Save**. The rule works at once, without publishing.

The bin removes the rule. The role then sees every row again.

| Example | Condition on the table |
|---|---|
| Driver sees own deliveries | Deliveries: Driver (link to Employees) contains the current user |
| Dispatcher sees the deliveries of the others | Deliveries: Driver (link to Employees) has none of the current user |
| Mechanic sees open orders | Service orders: Status is not Done |
| Office sees active customers | Customers: Status is Active |

### What to know

- The owner is never limited.
- A person with two roles sees the rows of both. A role without a rule opens all rows.
- If the panel cannot find the person in the People table, the rule shows no rows. This holds for "has none of" the current user too.
- "Has none of" the current user means the rows of everybody else, and the rows where nobody is linked. "Is exactly" and "has only" mean the rows where the person is alone; a row shared with somebody else is not shown.
- The rule is used everywhere: tables, search, tiles, charts, exports, PDF, record pickers, history and AI. It is also used for [personal tokens](api-access.md#personal-tokens), but **not** for [data tokens](api-access.md#data-tokens), automations and webhooks.
- A link to a record that the rule hides stays in its cell and reads **No access**.
- Joined texts, counts and totals in a record take in all linked records, also those that a row rule hides. If a role must not know them, hide that field from the role.
- A login with a rule can hold 60 live-update streams at once. A window beyond that shows changes with the ordinary refresh.
- If you delete a field that a rule uses, repair the rule. Until then the role sees no rows.
- The same when a rule says "is none of" (or "is not") an option and that option is renamed or deleted: pick the option again in the rule.

## What a role sees

This part shows, table by table, what a role or a person can read. It also has one switch that makes the lists on pages the limit for the data.

![What the role Driver can read, table by table](../../../screenshots/admin-roles-sight.png)

### Look

1. Choose **By role** and tick one or more roles. Several roles mean one person who holds all of them. Or choose **By account** and **Pick an account**.
2. Click **Show what they see** and wait for the result.
3. Open a table in the result to see which page or record card gives the rows.
4. **Only tables they do not see in full** shortens the list.

| Result | Meaning |
|---|---|
| **Whole table** | A list on a page shows this table without a filter |
| **Rows from lists** | Only the rows that the lists on the pages show |
| **Rows from record cards** | The table is on no page. The role sees only rows that a record card shows. |
| **Closed** | The table is on no list and no record card. A link picker still offers its rows by name. |
| **Hidden for this role** | [Table access](../database/tables.md#who-can-see-a-table) hides the whole table. On a page the role reads **You have no access to this table** |
| **No access** | No page, no record card and no link leads to this table |

A number such as 12 of 500 says how many rows are left. The panel also names tiles and charts whose numbers become smaller.

### The switch

The rule in one sentence: people see everywhere what they see in their own lists, on pages and on record cards.

| State | What people can read |
|---|---|
| Off (the default) | The tables their pages lead to. Filters of widgets only arrange the screen. Row rules still count. |
| On | Only rows that a list on one of their pages or a record card shows. Search, exports and links show the same rows and no more. |

Click **Switch on**, read the question and confirm. **Switch off** returns to the first state at once. **Cancel** changes nothing.

- The lists of all pages are added together. If one list shows Deliveries without a filter, the role sees all deliveries.
- Tiles, charts, pivots and forms are not lists. They open nothing. They count what the lists leave.
- A picker in a link field still offers names of records, so that people can choose a customer.
- The AI assistant and personal tokens always follow the strict rule, also while the switch is off.
- The owner is never limited.

**Before you switch it on** look at two or three real accounts with **By account**. A table that shows **Closed** but is needed at work must first be put on a page.

## Where you use roles

[Permissions](permissions.md#what-you-can-limit-for-a-role) lists every place where you can choose roles: tables, rows, fields, stages, pages, widgets, actions and buttons.

A button can do more for a role than the role may do by hand, for example set a locked field to one value. See [Who may press may do all that the button does](../designer/buttons.md#who-may-press-may-do-all-that-the-button-does).
