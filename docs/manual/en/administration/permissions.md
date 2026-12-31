<!-- covers:  -->
<!-- settings: config/systemSections.js -->
# Permissions

This chapter explains who sees what and who may do what in edablo. It covers the screens, the data, exports, the API and automations. Read it before you invite people who should not see everything.

In the examples a fictional company, Northfield Rentals, has the roles Office, Yard, Mechanic and Driver.

![Table access, the table Invoices open for the owner and Office only](../../../screenshots/admin-permissions-overview.png)

## The five kinds of people

| Who | What it means | Who gives it |
|---|---|---|
| **Owner** | Sees all data and all screens of the workspace. Row rules, field rules and table access never limit the owner. | Another owner, in [Users](users.md) |
| **Designer** | Builds like the owner: pages, sections, widgets, tables, fields, automations, and publishes them. Sees all data, like the owner: row rules, field rules and table access do not limit a designer. Cannot change users, roles, table access, row rules, who may see or edit a field, tokens or security settings. | The owner, in [Users](users.md) |
| **Developer** | Includes everything a designer may do. It has extra tools only on the platform of the makers of edablo. In a self-hosted installation it gives nothing more than **Designer**. | The owner, in [Users](users.md) |
| A role, for example Driver | A named group of people. You have up to 20. | The owner, in [Roles](roles.md) |
| A visitor with a public link | No account. Sees one form and nothing else. | The person who makes the link |

**Designer** and **Developer** are not roles. They are switches on one account, next to the roles. A person can be Driver and Designer at the same time.

An owner does not get **Designer** automatically. An owner who wants to build pages switches it on for their own account in **Workspace → Users**.

## A person with several roles

Roles add up. A person with two roles sees everything that either role sees.

- A widget for Office is shown to a person who is Driver and Office.
- A field hidden from Driver but visible to Office is visible to that person.
- Row rules are joined with "or". If Driver sees only own deliveries and Mechanic has no rule for Deliveries, a person with both roles sees **all** deliveries. A role without a rule opens the table.

Give people few roles. One extra role can open more than you expect. Check the result with [What a role sees](roles.md#what-a-role-sees), choose **By account**.

An empty list of roles in a setting means "everyone". It never means "nobody".

## Who can open the Workspace screens

The group **Workspace** in the menu holds the administration. You cannot give these screens to an ordinary role. They need the owner, or the switch **Designer**.

| Screen | Owner | Designer | Other roles | What it is for |
|---|---|---|---|---|
| **Databases** | Yes | Yes | No | Tables, fields and raw rows: [Databases](databases.md) |
| **Snapshots** | Yes | Yes | No | Read-only copies of the data: [Snapshots](snapshots.md) |
| **My copy** | Yes | No | No | Download everything as one encrypted file: [My copy](my-copy.md) |
| **Recovery** (on your own server only when it is [switched on](snapshots.md#recovery)) | Yes | No | No | Bring back data from a backup: [Recovery](snapshots.md#recovery) |
| **Automations** | Yes | Yes | No | [Automations](automations.md) |
| **Webhooks** | Yes | Yes | No | Messages to other programs: [Webhooks](webhooks.md) |
| **API access** | Yes | No | No | Tokens and keys: [API access](api-access.md) |
| **Users** | Yes | No | No | Accounts: [Users](users.md) |
| **Roles** | Yes | No | No | Roles, row rules: [Roles](roles.md) |
| **AI** | Yes | No | No | AI switches and budgets: [AI](ai.md) |
| **AI proposals** | Yes | Yes | No | Review what AI prepared: [AI](ai.md#ai-proposals) |
| **Usage** (where there are plans) | Yes | No | No | Plan and limits: [Usage](usage.md) |
| **Integrations** (self-hosted only) | Yes | No | No | Outside services: [Integrations](integrations.md) |
| **All customers** in the group **Customers** | Operator only | No | No | The companies of an installation: [One company or many](companies.md) |

The menu shows the group **Workspace** like this:

- A designer sees it in Designer mode. In Live mode it is hidden, so that the designer sees what users see.
- An owner without **Designer** always sees it. **Databases** then stands at the end of the list.
- It is hidden while you preview a role with **View-As**.

**Be careful with Designer.** A designer sees all data of the company, like the owner, also hidden fields and rows outside row rules. A designer can open **Databases**, take and browse **Snapshots**, build **Automations** that write to any table, and send rows out with **Webhooks**. Automations and webhooks do not follow roles (see below). Give **Designer** only to people you trust with the data of the whole company.

## What you can limit for a role

| What | Where you set it | Works after | What the role gets |
|---|---|---|---|
| A whole table | **Databases**, shield button above the list of tables | At once | The table is gone everywhere |
| Rows | **Roles → Row visibility** | At once | Only the rows that match |
| A field: hidden | Field window: [Field rules](../database/field-rules.md) | At once | The value and the name are gone |
| A field: read-only | Field window: [Field rules](../database/field-rules.md) | At once | The value is shown and cannot be changed |
| Stages of a status | Field window: [Field rules](../database/field-rules.md) | At once | Only the allowed moves |
| Section or page in the menu | Designer mode, menu editor: [Pages and menu](../designer/pages-and-menu.md) | Publishing | No menu entry, no page |
| Page tab (view) or section of a page | Designer mode, tab **Access**: [Access and visibility](../designer/visibility.md) | Publishing | It is not there |
| Widget | Widget setup, chapter **Access**: [Access and visibility](../designer/visibility.md) | Publishing | It is not there and gives no data |
| Column in one widget | Widget setup: [Columns](../designer/columns.md) | Publishing | The column is missing in this widget only |
| Add, edit, duplicate, delete, import, export, link | Widget setup | Publishing | No button, and the action is refused |
| A button | [Button editor](../designer/buttons.md) | Publishing | No button, and pressing it is refused |

Adding, duplicating, importing and deleting work through a widget only where the action is switched on in that widget, and only for the roles chosen there. When it is switched off, nobody can do it there, except the owner and a designer. The server checks this at every request, not only the page. People can always undo what they have just added, unless the widget lists roles for **Delete** and theirs is not one of them.

Rules that work at once need no publishing. Rules that belong to pages are part of the draft. They work for users after you publish: see [Publishing](../designer/publishing.md).

### Close a whole table

1. Open **Workspace → Databases** as the owner.
2. Click the shield above the list of tables. The window **Table access** opens. For one table you can also use its menu "⋯", entry **Who can see this table**.
3. Click the table and choose **Only these roles**. To keep the table for owners, choose **Only the owner**.
4. Tick the roles that may see it. Owner is always ticked. Click **Save**.

The window lists all tables, so you see at a glance which ones are limited:

![Table access with three limited tables and the roles that see them](../../../screenshots/admin-permissions-tables.png)

A role that is not ticked loses the table in lists, search, tiles, charts, exports, comments, history and answers of AI. A link field that points to it shows **No access**. A widget on a page says **You have no access to this table**, without the name of the table. A lookup, rollup or formula that reads from it is hidden too.

A new table and a duplicated table are visible to owners and designers only, until you open them. The panel asks the owner when the table is made, and warns the designer in the [setup of a widget](../designer.md#a-table-that-your-team-cannot-see) and before a [publish](../designer/publishing.md#publish).

An assistant connected with the owner's token can propose the same change. You check it and click once: see [Who sees a table](ai.md#who-sees-a-table).

### Close fields

Both lists are in the window of the field: right-click the header of the column in **Databases** and choose **Edit field**.

![The field Replacement value, hidden from the role Driver](../../../screenshots/admin-permissions-field-hidden.png)

A field with a list of roles in **Visible to roles** is removed for everybody else. The server does not send the value, and it does not send the name of the column either. This goes further than the field itself:

- A formula, lookup, rollup or count that uses a hidden field is hidden too, unless you gave that field its own list of roles.
- The role cannot filter, sort or search by the field. A condition that the designer saved in a widget still works and may use the field: the role sees the result, for example a count. The role cannot change that condition or add its own on that field.
- The field is empty in the history for that role.
- If you turn a formula into an ordinary field, the new field no longer follows the fields that the formula read: set **Visible to roles** on it yourself.

**Example.** Equipment has the field Replacement value, hidden from Driver. You add a formula Insurance that reads it. Drivers do not see Insurance either. If drivers should see Insurance, open that field and add Driver to its own list.

A field with a list in **Editable by roles** stays visible to the others. A change by anybody else is refused, also from a form, a bulk edit, a paste or the API.

For a link field this list is the lock too: the roles for **Link** and **Unlink** in a widget decide about the controls of that widget, not about every change of the field.

There is one way through, and you make it yourself: a [button](../designer/buttons.md#who-may-press-may-do-all-that-the-button-does). Whoever may press it may do what it does. So a role can be allowed to set Status to Picked with a button, and still not change Status by hand. The button editor tells you when a button does this.

![The field Hour meter, read-only for the roles Mechanic and Driver](../../../screenshots/admin-permissions-field-readonly.png)

The first field of a table (its name) can be hidden as well. Then linked records show no name to that role, so do it only when you mean it.

### Close rows

Row rules stand in **Workspace → Roles → Row visibility**. One rule belongs to one table and one role. The steps are in [Roles](roles.md#row-visibility).

![A row rule: drivers see only their own deliveries](../../../screenshots/admin-roles-row-visibility.png)

- No rule: the role sees every row.
- A rule: the role sees the rows that match. A change of any other row is answered with "Row not found".
- A rule that cannot be worked out shows **no** rows. This happens when a person has no row in the People table. edablo never opens data by mistake in this case.
- A link to a row the role does not see reads **No access**, and so does a lookup of any column of that row, such as a name, a phone or a price. A formula that joins such values into one text, and a total, still count the row. Do not use one for data the role must not see.
- A person can link a record only to records they see. This holds in a table, on the record card, in a form, in an import, in a bulk edit and in a copy. A link that is already there stays when the record is saved.

The server adds the rule to tables, search, tiles, charts, pivots, exports, PDF, record pickers, the history and AI.

### Close pages and widgets

Pages and widgets are limited in Designer mode. Both work for users after [publishing](../designer/publishing.md).

A page: open the menu editor, window **Sidebar Setup**. Click the roles next to a section or a page and choose who may open it. See [Pages and menu](../designer/pages-and-menu.md).

![Sidebar Setup, the page Invoices closed for the roles Mechanic and Driver](../../../screenshots/admin-permissions-page.png)

A widget: open its setup, chapter **Access**, and choose the roles at **Who can see this widget**. See [Visibility](../designer/visibility.md).

![Widget setup, chapter Access: a chart closed for the roles Mechanic and Driver](../../../screenshots/admin-permissions-widget.png)

### Only what is on the pages

Besides the rules above, a person can read only tables that the person's pages lead to:

1. tables shown by a widget on a page in the person's menu,
2. tables shown on a record card the person can open,
3. tables one link away, through a visible link field.

A table that no page shows gives nothing, even if nobody closed it. A page that is not in the menu does not count either. If you want to test a new page as a role, put it in the menu first. Adding a widget with the table Invoices to a page of Driver opens Invoices for Driver.

A filter on a widget is **not** a lock by itself. A driver who sees the table widget "My deliveries" may still find other deliveries through search. To turn the filters of lists into a lock, use a row rule, or switch on [What a role sees](roles.md#what-a-role-sees).

## What the server checks and what the screen only hides

| Rule | Checked by the server | Only on the screen |
|---|---|---|
| Table access, row rules, hidden fields, read-only fields | Yes | |
| Page, section, page tab, widget for chosen roles | Yes | |
| Add, edit, duplicate, delete, bulk edit, import, export, link and unlink in a widget | Yes | |
| Buttons and their roles | Yes | |
| **Show when** on a record card, by a field of the record, for a button that sets values, opens a form or deletes | Yes | |
| Columns of a widget hidden from a role | Yes, in this widget | |
| Filter of a widget | | Yes, unless **What a role sees** is switched on |
| Picker filter of a link field, set in the field | Yes | |
| Picker filter of a widget | | Yes, it shortens the list on screen |
| Field set to read-only in one place of a record card | | Yes. Use **Editable by roles** on the field for a real lock |
| A column hidden by the user | | Yes, it is a matter of comfort |
| Menu entries you hide without choosing roles | | Yes |

When you must protect data, use table access, hidden fields and row rules. Use pages and widgets to make work simple.

## Check it: View-As

The owner or a designer can look at the panel as a role.

1. Choose **View-As** in the switch at the top.
2. Tick one or more roles. Several roles together show one person who holds all of them.
3. Click **Apply preview**. The switch now reads "Viewing as Driver · Exit". Click it to return.
4. Walk through the pages. Open a record. Use the search.

The server really answers as that role, so an empty table is really empty for them. While you preview, **Workspace** is hidden and AI proposals cannot be applied. To see the page of one person, choose **Preview as user…** in the same menu: the preview takes over all roles of this person. Rules such as "rows linked to me" still use your own account, in both cases. What one person can really read, table by table, is in **What a role sees → By account**.

![The menu View-As on the page Team, the role Driver ticked](../../../screenshots/admin-permissions-view-as.png)

![The same page as the role Driver, with fewer entries in the menu](../../../screenshots/admin-permissions-view-as-driver.png)

The part **What a role sees** in [Roles](roles.md#what-a-role-sees) answers the same question as a list, table by table:

![What the role Driver can read, table by table](../../../screenshots/admin-roles-sight.png)

You can also ask your own assistant. With the designer connector and the owner's token, ask "Why does the Driver not see the table Repairs?". It reads the same rules and names the reason, for example "the table is open only to Office" or "the page is not published yet". It knows the roles and how many people have each, not who they are. See [Connect your AI](../connect-your-ai.md#tools-of-the-designer-connector).

## Exports, PDF, search and live updates

| Feature | Which rules apply |
|---|---|
| Export to CSV or Excel | Same rows and fields as the widget. The role needs the right **Export** in that widget. |
| PDF of a page, widget or record | The server reads the rows again with the role of the person who prints. For the PDF of a single widget the role needs the right **Export** there. |
| Search in the top bar | Only tables the person can reach, at most 5 hits per table. Row rules and hidden fields apply. |
| Tiles, charts, pivots | Count only the rows the person may see. Two people can see two different totals. |
| AI fill | Works only on a record the person may see. A prompt written by the person cannot read a field hidden from them. A prompt saved by the owner in the field settings can read any field it names. |
| History of a record | Hidden fields are left out. No history for rows outside the rule. |
| Comments | Everybody who can see the record can read and write its comments. No comments for rows outside the rule. You edit only your own. You delete your own, the owner deletes any. |
| Live updates | The screen gets a signal "these rows changed", and only for rows the person may see. A change to a row outside the rule sends nothing. The screen then reads the data again with the rules of the person. |
| AI assistant | Reads only what the person may open, always limited to the rows of the person's lists. See [AI assistant](ai-assistant.md). |

A file that somebody exported or printed has left edablo. No rule reaches it any more.

## API and tokens

There are four kinds of keys. They differ in one thing that matters most: **whether your roles apply**.

| | Personal token | Data token | Automation key | Public form link |
|---|---|---|---|---|
| Looks like | `edpat_...` | A long text without a fixed start | `edablok_...` | A web address |
| Acts as | One person | A service with its own name | The owner who made it | A visitor |
| Do roles, hidden fields and row rules apply | **Yes** | **No** | It cannot read data | Not needed: shows only the chosen fields |
| Can do | Read and write records. With the kind **designer** also prepare tables and pages | Read, create, update, delete, as ticked | Only create public form links | Fill in one form |
| Who makes it | The person who runs the server. | The owner | The owner | See [Public form links](#public-form-links) |
| Where | On the server: [API access](api-access.md#personal-tokens) | **Workspace → API access** | **Workspace → API access** | Form designer or the row menu |
| Who can revoke it | The owner | The owner | The owner | **Revoke** in the window where links are made |
| Expiry | None, or a date set when it was made | None | None | From a designed form: 7, 30, 90 or 365 days, 30 by default. From the row menu: 1, 3, 7 or 30 days, 1 by default. A link made by an automation key: 24 hours by default, 1 hour to 365 days |

### Personal token: the person's role

A personal token acts as one person. Before each request the server looks at the roles of that person. Closed tables, hidden fields, read-only fields and row rules work exactly like in the panel, and changes stand in the history under the person's name.

- If you take a role away, the token loses it within 30 seconds.
- If you deactivate the account, the token stops.
- Two-factor sign-in is not asked for tokens.
- For rows the token always follows the strict rule "only rows the person's lists show", even when **What a role sees** is switched off. A token can therefore return fewer rows than the person finds in the panel.

A token of the kind **data** works with records: list tables and fields, read rows, add, change and delete rows, link, upload files, search an address, read the history, and read and write comments on the records its person can open. See [Comments with a token](api-access.md#comments-with-a-token).

A token of the kind **designer** can also read the structure and the pages, create tables and fields, and prepare pages as [AI proposals](ai.md#ai-proposals). The account must be designer or owner at that moment. No personal token can publish, manage users or roles, make tokens or start a recovery.

**Good habit.** Make a separate account for each program, for example "Stock sync", with a role made only for it. Open for this role exactly the tables it needs. Then make the token for that account, not for the owner. A token of the owner sees everything.

### Data token: no roles

**A data token is not limited by roles.** It is checked by the database below edablo, which does not know your roles. It returns every column, also those you hid, and every row, also those outside a row rule. You can limit only two things: the tables, and the four actions **Read**, **Create**, **Update** and **Delete**.

Use a data token only for a trusted program that needs whole tables, such as a report or a backup of one table. In all other cases use a personal token of an account with a narrow role.

### Worked example

The table Deliveries has 500 rows. The role Driver has this setup:

- row rule: only deliveries where Driver is the signed-in person (12 rows for Anna),
- the field Price is hidden from Driver,
- the field Address is read-only for Driver,
- the table Invoices is closed for Driver,
- deleting is switched off for Driver in the table widget.

| Anna, role Driver | In the panel | Personal token of Anna | Data token (Read and Update, all tables) |
|---|---|---|---|
| Rows in Deliveries | 12 | 12 | 500 |
| Price | Not there, not even the name | Not there | **Visible** |
| Address | Visible, cannot be changed | Visible, a change is refused | **Can be changed** |
| Invoices | Not there | Refused | **All rows** |
| A delivery of another driver | Not found | Not found | **Visible and can be changed** |
| Delete a delivery | No button | Refused, because no page of the role offers **Delete** | Refused, because **Delete** is not ticked |
| Who stands in the history | Anna | Anna | The name of the token |

Note on deleting: a personal token of an ordinary role can add, delete, import and bulk edit rows only in a table where a widget or a button that the person can open offers it. When **Delete** is off everywhere for the role, the token cannot delete either. Tokens of owners and designers are not limited this way. If a program must only read, also make the fields read-only for its role with **Editable by roles**.

### Automation keys

A key from **Automation keys (public form links)** can do one thing: create links to public forms for one or more rows. It cannot read a table. Your workflow sends it to edablo and mails the link to a customer. See [API access](api-access.md#automation-keys).

### Public form links

A public form needs no account. Roles do not apply to it, because there is no person. What the visitor sees is decided when the link is made:

- the fields the visitor fills in,
- the fields shown only for reading,
- nothing else from the table.

So choose these fields with care, and prefer links that expire and work once. A form can also require signing in. An unknown, used, expired or revoked link always shows the same text: "This link is not active." See [Forms](../designer/forms.md).

The row menu of a table widget shows **Public link** only where the designer switched it on, and only to the roles chosen there.

The person who makes a link cannot give away more than their own role has:

- the link can be made only for a table and a record this person can see,
- a field shown for reading must be visible to this person,
- a field the visitor fills in must be editable for this person,
- the list of links shows only links this person could make,
- a link is revoked by the person who made it, by the owner or by a designer.

A link that adds records asks again at every submission. It works on a table with [**Who can see this table**](#close-a-whole-table) set, as long as the person who made the link may see the table and the fields of the form. If they lose that access, the link stops saving records. Visitors themselves never get access to the table.

The owner and a designer are not limited. A link made by an automation key is not limited by a role either.

## Automations and webhooks have no role

An **automation** runs on its own. It is not a person and has no role. It can read and write every table of the workspace, and it does not know hidden fields or row rules. So:

- think about what an automation copies: if it writes a hidden price into a field that everybody sees, everybody sees the price;
- an e-mail sent by an automation can contain anything the author put into it;
- changes are recorded under the name of the automation.

A **webhook** sends the whole row, with all fields, also hidden ones, to the address you enter. Use it only for receivers that may see all of it.

A **webhook button** is different. It sends the values of the record on the screen of the person who pressed it, together with the login and the role of that person. Only roles allowed to use the button can press it.

## Checklist for a new role

1. Create the role in [Roles](roles.md).
2. In **Databases**, close tables the role must never see.
3. Hide fields such as cost, salary and bank account.
4. Add row rules where the role may see only a part.
5. Give the role its pages in Designer mode and publish.
6. Look with **View-As**, then with **What a role sees**.
7. Invite the first person.
