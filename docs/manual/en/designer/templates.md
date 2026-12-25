<!-- covers:  -->
<!-- settings: components/StartScreen.jsx, components/templates/TemplateGalleryBody.jsx, components/templates/TemplateDetail.jsx, components/templates/TemplateUsePanel.jsx, components/templates/TemplateMappingForm.jsx, components/templates/SampleDataBanner.jsx -->
# Templates

A template is a ready-made page, or a whole app with tables and pages. It saves you the first hour of work. After you use it, everything belongs to you, and you can change it like your own work.

![Template gallery](../../../screenshots/setup-templates.png)

## Open the templates

- On the start screen of an empty panel, click **Browse templates**.
- Later, click the pencil **Edit sidebar**, then **From template**.

## Find a template

The window **Templates** shows a card for each one.

| Control | What it does |
|---|---|
| All, Apps, Pages | Apps bring tables and several pages. Pages bring one page for tables that you already have. |
| Category | **All categories**, Food & catering, Orders & production, Service, Warehouse, Team, Sales, Rental, Property, Appointments & clinics, Other. |
| Preview on a card | Opens the details. |
| **Close** | Closes the window. |

The details show:

- What you get, in a few sentences.
- **Tables**: the names of the tables.
- **Pages**: the pages that it adds to the menu.
- **What it needs from your workspace**: for example a table with a date field.
- A live preview with sample data. Nothing in it is saved to your panel.

**Back to all templates** returns to the list.

Some templates are whole small apps. The template for a practice or clinic brings 13 pages in four menu sections: the day plan by hour, the calendar, booking, confirmations, requests, patients, check-ups, rooms, supplies, the team, invoices and figures. Its sample data has pictures. Nothing in it sends an e-mail: reminders are a list that the front desk works through.

The template **Retreats and courses** is for somebody who runs retreats, courses or camps. It brings 14 pages: today, retreats, places, a comparison of places, registrations with a waiting list, rooms, payments, the programme, who does what, pick-ups, tasks, a page for teachers, a page for the kitchen, and figures. It also brings four roles. A teacher sees the programme, a driver sees the own trips with the phone numbers of the passengers, and the kitchen sees how many people eat what, without names.

It brings five automations, switched off: a new registration gets its day and price, a registration for a full retreat goes to the waiting list, a confirmed one gets its expected deposit and balance, a guest who needs a pick-up is added to the pick-ups, and a new retreat gets its first tasks. None of them sends an e-mail. The status **Full** of a retreat is set by hand.

- **Payments are an overview, not bookkeeping.** They show who has paid and what is still open. They do not replace invoices or your accounts.
- There is no field for health data. If you need to know something about a guest's health, ask them in person.
- The form *Sign up* is ready for guests. To put it on the internet, the owner makes a public link for it after publishing.
- The places, people and pictures are made up. Replace them before you show the pages to guests.

![Details of a template for warehouse stock](../../../screenshots/setup-template-detail.png)

## Use it

1. In the details, find the part "Use this template".
2. Choose where the data comes from. A template of the kind Pages has no such choice: it always uses your own tables.
3. Follow the steps below.

### Create new tables

Choose **Create new tables** when you have no such tables yet. Your existing tables stay as they are. If a name is taken, the new table gets a number, for example "Customers 2".

| Setting | What it does |
|---|---|
| **Add sample data** | Adds a few example records, so that the pages are not empty. You can remove them later with one click. |
| **Add the roles of this template** | Only when the template brings roles, such as Reception or Practice manager. Adds them to **Workspace → Roles** with their pages, tables and row rules. Nobody gets a role until you give it to a person in **Workspace → Users**. Your own roles do not change and see nothing of the new tables. Without it, the new tables and pages are visible to owners and designers only. |
| **Create it** | Starts. A bar shows what is being made and how far it is. A large template takes a few minutes. You may close the window or the tab: the work goes on, and the bar is there again when you open **Templates**. |

Some templates also bring **automations, switched off**; the window lists them by name. Nothing runs until you open **Workspace → Automations**, read an automation and switch it on. No automation of a template sends a message.

When the roles cannot be added, the choice is grey and says why:

- **Only the owner of the workspace can add roles.** You are a designer. Add the template without its roles, or ask the owner.
- **The template needs** … **unused roles**: a workspace has 20 roles. Only roles that are switched off, have no name and are used nowhere count as unused.

### Use my own tables

Choose **Use my own tables** when the data is already in edablo. Then the template adds only one page, and it shows your records.

![Matching a template with your own tables](../../../screenshots/setup-template-mapping.png)

1. If the template has more than one page, choose one under **Which page?** and click **Continue**.
2. For each table of the template, choose yours in the list **- pick a table -**.
3. For each field, choose yours in the list **- pick a field -**. Until you choose the table, the list says **pick the table first**. Only fields of a fitting type are offered.
4. Click **Create page**. The button says **Applying…** while it works.

Some templates show each person their own work, for example a page with "my tasks". They ask for a field with the responsible person. Two kinds of fields work, because they point at a real person:

- a field of the type **Collaborators**,
- a link to your [People table](../administration/roles.md#first-the-people-table). Choose that table under **Workspace → Roles** first.

A name typed as text is not accepted, because two people can have the same name.

If the panel says that your table has no matching field, choose another table. Or add the field in [Databases](../database/fields.md) and start again.

If you have no tables at all, the window offers a template that brings its own. Click the button that begins with **Start from "** and the name of that template.

### After it is ready

The new pages are in the draft of your menu. If the menu has sections, look in the first one. Open them, change what you want, and [publish](publishing.md). New tables exist at once, but only the owner and the designers see them at first. Open them for your roles as described in [Close a whole table](../administration/permissions.md#close-a-whole-table).

If something fails, the panel removes what it created. The same happens when the server was restarted in the middle: the next time you open **Templates**, the rest is removed first. If it cannot remove a part, it shows you the list, so that you can delete it by hand. Only one template can be added at a time.

## Remove sample data

As long as the example records are there, a bar in the **Templates** window and on the start screen shows how many there are.

1. Click **Remove sample data**.
2. Confirm the question. The button says **Removing…** while it works.

Only the example records are deleted. Your own records, the tables and the pages stay.

![Bar that removes the sample data](../../../screenshots/setup-sample-data.png)

## Move the dates of the sample data

The example records lie around the day you added the template. A few weeks later the calendar looks empty and everything seems overdue. Then the same bar has a second button.

1. Click **Move dates to this week**. The panel moves the example records by whole weeks.
2. While it works, the button says **Moving the dates…** and counts the records. Then a message says by how many weeks the dates were moved.

The dates move by whole weeks, so a Tuesday stays a Tuesday, and the hours stay the same. Monthly figures move by whole months. Records you added yourself do not change. The button is only there when the dates are at least one week old.

## The start screen

A new panel without pages shows a start screen: "**Let's set up** Northfield Rentals". Only designers and the owner see it. Other people read that there are no pages yet.

![Start screen of an empty panel](../../../screenshots/setup-start-screen.png)

| Tile | What it opens |
|---|---|
| **Add your data** | [Databases](../database/overview.md), where you create tables or [import a file](../database/import.md) |
| **Browse templates** | This gallery |
| **Invite your team** | [Users](../administration/users.md). For other people the tile is grey, because only the owner can invite. |
| **Describe what you need** | The AI assistant. Describe your work in your own words, and it builds a first version that you can change. The tile is grey when [AI](../administration/ai.md) is off. The owner can turn it on. |

The button **Open Designer** starts the Designer mode. If you are already in it, the button is **Add a page**.

A list shows your first four steps. Each one gets a check mark by itself:

- **A table with your data**: you created or imported a table.
- **A page in the menu**: the start screen disappears when you have one.
- **Someone invited**: your panel has another user.
- **Published, so your team can see it**: you published for the first time.

An owner without the design right cannot build pages. The screen says where to switch it on: **Workspace → Users**.

## Good to know

- You need the design right to use templates.
- A template is a starting point. Later changes of the template do not change your pages.
- You can use the same template again. You then get a second set.
