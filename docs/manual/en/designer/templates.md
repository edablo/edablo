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

On a phone or a small tablet the details are one page that you scroll. Three buttons stay at the top: the arrow or **Back to all templates** returns to the list, **Live preview** jumps to the preview, and **Use this template** jumps to the choices and the button that creates it.

Some templates are whole small apps. The template for a practice or clinic brings 13 pages in four menu sections: the day plan by hour, the calendar, booking, confirmations, requests, patients, check-ups, rooms, supplies, the team, invoices and figures. Its sample data has pictures. Nothing in it sends an e-mail: reminders are a list that the front desk works through.

Its role **Practitioner** is for dentists and hygienists. They see the patients they treat (**Treated by**) and the patients they have a visit with, also a past or a cancelled one. The records of all other patients stay hidden from them: in lists, links, search and exports. The calendar shows the visits of the whole practice, and the title of a visit has the name of the patient in it. The template finds the person by the e-mail in the table **Team**, so write there the address the person signs in with.

A template can bring its own colour for the side menu. It is used only in an empty workspace. If you have already chosen a colour or have menu sections of your own, your menu keeps its look.

The template **Retreats and courses** is for somebody who runs retreats, courses or camps. It brings 14 pages: today, retreats, places, a comparison of places, registrations with a waiting list, rooms, payments, the programme, who does what, pick-ups, tasks, a page for teachers, a page for the kitchen, and figures. It also brings four roles. A teacher sees the programme, a driver sees the own trips with the phone numbers of the passengers, and the kitchen sees how many people eat what, without names.

It brings seven automations, switched off: a new registration gets its day, one without a price gets the price of the retreat, a registration for a full retreat goes to the waiting list, a confirmed one gets its expected deposit and balance (one automation for a registration that is confirmed later, one for a registration entered as confirmed), a guest who needs a pick-up is added to the pick-ups, and a new retreat gets its first tasks. None of them sends an e-mail. The status **Full** of a retreat is set by hand.

- **A cancelled registration owes nothing.** Its expected payments change to *Not needed* and do not count as late. An expected refund stays, and is late after its due date.
- **Comes again** counts confirmed registrations only. Somebody who cancelled or stayed on the waiting list before is a new guest.
- **Payments are an overview, not bookkeeping.** They show who has paid and what is still open. They do not replace invoices or your accounts.
- There is no field for health data. If you need to know something about a guest's health, ask them in person.
- The form *Sign up* is ready for guests. To put it on the internet, the owner makes a public link for it after publishing.

The template **Property management** is for somebody who looks after flats, shops, offices and garages for their owners. Its sample data is a made-up firm with 45 units in six buildings and twelve months of rent. It brings 14 pages: today, repairs, hand-overs, tasks, buildings, units, inspections, contractors, free units and enquiries, viewings, leases, rent, figures, and a page for owners.

It brings four roles. The manager and the office see everything they need for letting and rent. A caretaker sees repairs and hand-overs, but no rents and no leases. The owner of a building sees only the own buildings and their figures: for this, enter the owner's e-mail address in the table *People* and choose the person as the owner of the building.

It brings six automations, switched off. A new lease gets the expected rent of twelve months, a notice gets the tasks for moving out, a new repair report gets its day, a finished repair gets the day it was done, a finished inspection plans the next one in a year, and rent past its due date is marked as late. None of them sends an e-mail.

- **From an enquiry to a lease.** On an enquiry press **Add as tenant**: name, phone and e-mail are filled in. **New lease** on the card of a unit starts with its name, rent and service charge. A unit that is let offers neither **New lease** nor **Add enquiry**.
- **A unit changes its status with a button or a form.** The form *New lease* sets it to *Let*, and the button *Notice given* on a lease sets it to *Notice given*.
- The twelve rents begin with the month in which the lease starts. Each is for the 1st and due on the 3rd.
- **Paid today** on a rent writes the whole amount as paid. For a part payment, type the amount into *Paid* instead.
- **Rent is an overview, not bookkeeping.**
- The form *Report a repair* is ready for tenants. To put it on the internet, the owner makes a public link for it after publishing.
- The places, people and pictures are made up. Replace them before you show the pages to guests.

The template **Kitchen with daily deliveries** is for a kitchen that cooks every day and brings the food to its customers. It brings 13 pages: today, the kitchen tomorrow, the shopping list, the menu, dishes, ingredients, orders, customers, payments, events, packing, the rounds of today, and figures. An order has a menu line, a number of portions, a first day and a last day. The kitchen sees how many portions of each dish it cooks tomorrow, without names and prices.

- **Shopping list.** Every dish has a recipe: its ingredients and the amount for one portion. The page **Shopping list** multiplies it by the portions of tomorrow and the two days after, over all orders and confirmed events, takes off what is in stock, and shows what to buy and from which supplier. When you change the portions of an order or a dish on the menu, the list changes at once. Print it, or tick what has arrived and press **Delivered**: the amount goes into the stock.
- **The stock is what you counted.** Cooking does not lower it by itself. Count the shelf and type the number on the page **Ingredients**. A recipe is in grams for what you buy by the kilo, in millilitres for what you buy by the litre, otherwise in pieces.
- **Change a running order from tomorrow.** Open the order and press **Change from tomorrow**. The old order ends today and keeps its portions, price and value; a new one goes on from tomorrow with the new numbers. Do not extend the old one afterwards. Days to skip stay with the old order: enter them again on the new one. If you change the portions in the table instead, the whole order changes, the past too: use that only to correct a mistake.
- **Extend many orders at once.** On the page **Orders**, the tab **Ends within a week** opens first. Tick the orders that go on and press **Extend by 1 week**, **2 weeks** or **4 weeks**. Each order gets its own new last day, and it leaves the tab when that day is more than a week away.
- **An order that was already over** goes on from today when you extend it with a button. The days in between are written to *Days not ordered* and are not charged. If you change the last day by hand, type that number yourself.
- **Skip a day.** Press **Skip a day** on the card of an order. That day is not cooked, not packed and not charged. A day on which the order has no delivery anyway changes nothing. Enter each day once.
- **Money is counted per customer.** The balance is what was paid, minus what was delivered up to today. A payment can cover a whole order, a part of it, or be on account. The balance does not replace your bookkeeping.
- **Rounds.** Each customer has a round, a stop number and a driver. The packing list is in the order of the stops. A driver sees the own stops with address, phone and note, and presses **Delivered**.
- **What an order leaves out is a choice of the customer**, such as no onions. It is not a record of allergies, and the template makes no promise about health. *Contains* on a dish is a note for your own work: check it against your recipes and the rules of your country.
- It brings four roles (Manager, Office, Kitchen, Driver) and three automations, switched off: a new order takes the price of its menu line, a confirmed event is done the day after, and the kitchen diary gets a new entry every evening. None of them sends an e-mail.
- The people, addresses, prices and pictures are made up. Replace them with your own.

The template **Service and repairs** is for a firm that looks after devices at its customers: heating, cooling, ventilation, lifts, coffee machines. Its sample data is a made-up firm of eight people with 100 customers and 185 devices. It brings 13 pages: my day, today, tickets, the plan of the week, visits, devices, service dates, service reports, parts for visits, stock and purchases, customers, team, and figures.

- **The technician starts with My day.** It shows the own visits of today with address and place, a work timer, the own calendar by the hour and the parts to take along. It is made for a phone.
- **A visit is one card.** It has the checklist, the work done, photos before and after, the parts used, and a field where the customer signs on the phone. **Finished** closes the visit and its ticket, and sets the device to **Works**. **A part is missing** closes the visit and leaves the ticket waiting for the part.
- **The report is a PDF.** Press the print button on the card of a visit. The PDF has the work, the photos, the parts and the signature.
- **Each device keeps its history:** all tickets, visits and parts, the last service and the next one.
- It brings three roles (Office, Technician, Stores) and five automations, switched off. None of them sends an e-mail.
- The money of a visit is an overview for you: hours and parts. It is not an invoice.
- The people, addresses, prices and pictures are made up. Replace them with your own.

The template **Warehouse and trade** is for a firm that buys goods, keeps them on shelves and sells them. Its sample data is a made-up wholesaler of garden goods with eight people, 34 articles and 47 storage places. It brings 16 pages: my day, today, customer orders, picking list, scan, articles, stock by place, stock movements, barcode labels, what to order, deliveries, suppliers, customers, team, stock value, and figures.

- **Nobody types the stock.** Every delivery, issue, move, return and count is a line in **Stock movements**, and the stock of an article and of a place is counted from these lines.
- **Picking is one press.** **Picked** on a line takes the goods out of the stock. **Sent** on an order does it for all its lines, and **Everything arrived** on a delivery puts its lines into the stock.
- **Scan** finds an article or a place by its barcode. **Barcode labels** shows all codes, and its print button makes a sheet of labels.
- **To be ordered** lists the articles that are below their minimum and that nobody has ordered yet. **Order more** on an article puts it on the shopping list.
- It brings three roles: Manager, Office and Warehouse. Only the manager sees the stock value. The warehouse sees no prices.
- It brings four automations, switched off. None of them sends an e-mail.
- The people, firms, addresses, prices, barcodes and pictures are made up. Replace them with your own.

The template **Construction and installation** is for a building firm. Its sample data is a made-up firm of ten people in four crews, with a year of bathrooms, kitchens, roofs, extensions and shops. It brings 17 pages: my sites, today, crew calendar, sites, schedule, site diary, photos, defects, changes, materials to order, materials, suppliers, customers, team, payments, money by site, and figures.

- **One card for a site.** Stages, photos, defects, materials, the diary, the handover list, the signature of the customer and the money are on the card of the site. Its print button makes a handover report.
- **Crew calendar** shows one line for each crew. Drag a stage to another day or to another crew. A stage without a crew is listed below the calendar.
- **Materials to order** shows what has to be ordered today, so that it is there when the stage begins. **Ordered** and **It is here** move it on.
- **Changes** lists extra wishes. When you press **Customer agrees**, the price of the site grows by that amount.
- **Hours come from the diary.** The cost of a site is its hours and the material that was delivered. It is an overview, not bookkeeping.
- It brings three roles: Manager, Office and Crew. The office does not see cost and profit. A crew sees no prices.
- It brings four automations, switched off. None of them sends an e-mail.
- There is no map. Every site has its address.
- The people, firms, addresses, prices and pictures are made up. Replace them with your own.

The template **Agency and projects** is for an agency or a studio that sells hours. Its sample data is a made-up design studio of nine people, with a year of websites, brands, packaging, photos and films. It brings 17 pages: my day, today, week plan, meetings, projects, schedule, tasks, drafts, extra wishes, hours, budget and hours, enquiries, clients, team, invoices, money by project, and figures.

- **My day** is the first page. Everybody sees their own tasks and meetings there. The work timer writes the hours on the task.
- **Budget and hours** compares the hours sold with the hours spent, for each project. A project over its budget turns red.
- **Drafts** keeps every version of a draft. **Approved** and **Change it** write down what the client said.
- **Extra wishes** lists what the client asks for on top. When you press **Client agrees**, the hours and the price of the project grow.
- **Week plan** shows one line for each person, with the planned hours against the working week. Drag a task to another day or to another person.
- **Invoices** is a list to keep track of what was invoiced and paid. It does not issue invoices.
- It brings three roles: Manager, Project lead and Studio. A project lead does not see cost and profit. The studio sees no prices.
- It brings four automations, switched off. None of them sends an e-mail.
- The people, firms, addresses, prices and pictures are made up. Replace them with your own.

The template **Production workshop** is for a workshop that makes things to order, such as furniture. Its sample data is a made-up firm of 14 people that makes chairs, stools, benches and tables. It brings 14 pages: today, my jobs, production orders, the plan of the week, what can start, products and parts, parts for an order, import of a parts list, materials and purchases, quality, machines, team, customers, and figures.

- **Products have levels.** A product has assemblies, and an assembly has parts. Each part says what it needs: material, pieces and operations.
- **Import a parts list.** The page **Import a parts list** has a file to try it with. The new product appears with its levels, because the column *Belongs to* names another row of the same file. See [Rows that belong to each other](../database/import.md#rows-that-belong-to-each-other).
- **What can I start?** shows the parts that can be worked on now, for each operation, and what the others wait for. A part whose material has not arrived holds up everything it belongs to. Tick a finished operation on the card of the part. Under the parts stand the jobs that can start.
- **A job knows when its turn comes.** Its **State** reads **Can start** as soon as the job in **Waits for** is done, and **Waits for parts** while a part of the order is missing.
- **The plan of the week** has hours. Drag a job to another person or time. A second view shows the same jobs for each machine.
- **Order a missing part.** On the page **Parts for an order**, open a line that is missing and press **Order it**. The purchase starts with the material and the quantity, and the part reads **On order**. When the material is here, press **Arrived** on the purchase: the quantity goes into the stock, and the part is set aside.
- **Stock** is the last count plus what has arrived on a later day. Material that is used up is not taken off by itself. After a new count, write the number and the day on the card of the material.
- **Delivered.** The button on the card of an order writes the day, too. A card you drag to **Delivered** on the board stays there without a day until you press the button on its card, or until the automation for it is switched on.
- **My jobs** is made for the phone: start, pause, done, and a photo of a fault. The work timer adds its hours to the job.
- It brings four roles (Manager, Planner, Workshop, Buyer). Workshop sees its own jobs, its own working times and no prices.
- It brings four automations, switched off. A new order gets six standard jobs, which you then change to fit the product. The last finished job moves the order to the quality check. A material below its minimum gets a purchase request. An order that becomes delivered gets the day. None of them sends an e-mail.
- The people, firms, prices and pictures are made up. Replace them with your own.

![Details of the template Warehouse and trade](../../../screenshots/setup-template-detail.png)

## Use it

1. In the details, find the part "Use this template". With a large template, scroll down on the left.
2. Choose where the data comes from. A template of the kind Pages has no such choice: it always uses your own tables.
3. Follow the steps below.

### Create new tables

Choose **Create new tables** when you have no such tables yet. Your existing tables stay as they are. If a name is taken, the new table gets a number, for example "Customers 2".

| Setting | What it does |
|---|---|
| **Add sample data** | Adds a few example records, so that the pages are not empty. You can remove them later with one click. |
| **Add the roles of this template** | Only when the template brings roles, such as Reception or Practice manager. Adds them to **Workspace → Roles** with their pages, tables and row rules. A button on a list or a card is shown to the roles that may do what it does. Nobody gets a role until you give it to a person in **Workspace → Users**. Your own roles do not change and see nothing of the new tables. When a role with the same name exists already, the new one gets a number, such as **Manager 2**: give people that one. Without it, the new tables and pages are visible to owners and designers only. |
| **Create it** | Starts. A bar shows what is being made and how far it is. A large template takes a few minutes. You may close the window or the tab: the work goes on, and the bar is there again when you open **Templates**. |

Some templates also bring **automations, switched off**; the window lists them by name. Nothing runs until you open **Workspace → Automations**, read an automation and switch it on. No automation of a template sends a message. An automation that starts with a new record handles one record per run: when you paste or import several at once, only the first one is handled. An automation that goes through a list, such as *Every morning: invoices past their due date become overdue*, handles up to 1000 records in one run. If there are more, the run history says **rows left out**, and the rest follows in the next run.

If your workspace already has a [People table](../administration/roles.md#first-the-people-table), the window says so and names the pages and tabs that are meant for one person, such as **My day** and **My visits**. The template does not change your People table, so these pages show everyone's entries until people are linked: choose the table with the people of the template as the People table, or let the pages point to your own.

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
