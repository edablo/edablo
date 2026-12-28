<!-- covers:  -->
# What edablo is and how it is built

edablo is a panel for your company's own data. You keep the data in tables, and you design the pages your people work on: lists, boards, calendars, charts and record forms. Everything runs in the web browser, on a computer, a tablet or a phone. You can run it on your own server.

**On this page:** [who it is for](#who-it-is-for) · [the building blocks](#the-building-blocks) · [how it fits together](#how-it-fits-together) · [from draft to users](#from-draft-to-users) · [automations, integrations and AI](#automations-integrations-and-ai) · [examples](#examples) · [where to go next](#where-to-go-next)

## Who it is for

- **Small and mid-sized companies** that work from spreadsheets today and need one shared place with rules.
- **The person who builds the panel**, often the owner or an office manager. No programming is needed: pages are set up in the browser.
- **The team**, who open the pages, fill in records and see only what their role allows.
- **The person who runs the server** in a self-hosted installation. See the [self-hosted guide](../../../selfhosted/README.md).

edablo is not an accounting program or a website builder. It holds the data your company works with every day and shows it the way your team needs it.

## The building blocks

| Block | What it is |
|---|---|
| **Installation** | edablo running on one server. |
| **Company** | One organisation inside the installation, with its own users, data and pages. A self-hosted installation has [one company or many](administration/companies.md). |
| **Database** | A group of tables that belong together. A company has one or more. |
| **Table and field** | A table is a list of one kind of thing, such as orders. A field is one column of it, such as the delivery date. A field can link to records in another table. See [Databases](administration/databases.md). |
| **Page and section** | A page is one screen in the menu. Sections group what is on it and can be folded. |
| **Widget and view** | A widget is a block on a page: a table, a chart, a number tile, a map. A view is one way of showing the same records, for example as a table or as a [Kanban](views/kanban.md) board. See [Data widget and views](views/data-widget.md). |
| **Record card** | The window of one record: its fields, linked records, comments, history and buttons. See [Record card](record-card/overview.md). |
| **Role and user** | A user is a person who signs in. A role says which pages, widgets, fields, tables and rows the person may see or change. See [Roles](administration/roles.md) and [Users](administration/users.md). |
| **Draft and publish** | Pages are changed in a draft. Users see the change after you publish it. See [Designer](designer.md). |

## How it fits together

![From the installation down to the record card: a company holds databases and pages, pages hold sections and widgets](images/structure.svg)

Data and pages are two separate things. **Tables** hold the data. **Pages** only show it. You can delete a page and keep every record, or show one table on many pages in different ways.

Behind the panel is [Baserow](https://baserow.io), an open-source database, with Postgres. edablo adds the pages, the widgets, the permissions and the publishing. People open edablo only.

The panel reads records straight from Postgres, so large tables open quickly. Adding, editing and deleting records goes through Baserow, so its formulas, links and checks keep working. A few jobs, such as restoring a snapshot, write to the database themselves.

## From draft to users

1. Switch to **Designer** and add or change widgets. The changes stay in the draft.
2. Check them. **View-As** shows the panel as a chosen role.
3. Click **Publish**. All users see the new version.
4. If something is wrong, restore an earlier version from **Version history**.

Publishing changes pages, menus, widgets and record cards. It does not change your data. A change of data or of a table field takes effect at once.

## Automations, integrations and AI

- [Automations](administration/automations.md) do work when a record changes or at a set time, for example send an email.
- [Webhooks](administration/webhooks.md) and [API access](administration/api-access.md) connect other programs.
- [Integrations](administration/integrations.md) are outside services such as maps, address search, routes and e-mail. All are optional.
- [AI](administration/ai.md) can fill fields, answer questions about your data and propose tables and pages. It is off until the owner turns it on.

## Examples

edablo is not made for one kind of business. If your work has customers, orders, dates and people, you can build it from your own tables. The companies below are made up. For rental, property, clinics, retreats, catering, production, service, warehouse, construction, agencies and orders there is a ready [template](designer/templates.md) to start from.

### Equipment rental

Tables: customers, team, machines, bookings, hand-overs, service orders, invoices, spare parts, monthly figures. The **Equipment rental** template creates them with five weeks of sample bookings and these pages:

- **Dashboard**: what is out, what comes back today, what is late, revenue by month.
- **Today in the yard**: the next hand-overs and today's returns. *Hand over* opens the form for a new hand-over; *Take back* opens the return with hours, fuel, photos and a signature.
- **Bookings**, **Booking board** and **Fleet planner**: the same bookings as a table, as cards by status and as bars per machine. Drag a bar to move a booking or to give it to another machine.
- **Hand-overs**, **Fleet** and **Service**: every hand-over with its photos, every machine with its hour meter, and the machines that need a service soon.
- **Invoices**: what is overdue, and which customers are over their credit limit.

The template sends no email. The pictures in this manual show such a company.

![A page of the made-up rental company](../../screenshots/page-nf-reports.png)

### Catering kitchen

Tables: clients, orders, dishes, order lines. The office enters orders in a **form**. The kitchen opens a page on a tablet with a **table** of today's dishes, grouped by delivery time. A **Route map** shows the drivers their stops. Kitchen staff do not see prices, because their role hides the price fields. For daily deliveries with a menu, orders from one day to another and rounds, start from the template [Kitchen with daily deliveries](designer/templates.md).

### Service workshop

Tables: devices, jobs, parts, technicians. A new job starts from a form. **Stages** on the record card show how far the repair is, and the customer signs the handover in a **Signature** field. An automation sends an email when the job is finished. A **Chart** shows jobs per month. For a ready example with technicians, visits by the hour, devices and signed reports, start from the template [Service and repairs](designer/templates.md).

### Production

Tables: orders, products, parts, operations. The parts of a product are a tree, and a **Production tree** shows which operation can start now and which one waits. A **Scheduler** shows the load of each machine. The workshop sees its own work on a tablet, without prices. For a ready example of a workshop with orders, parts lists and a plan of the week, start from the template [Production workshop](designer/templates.md).

### Warehouse and trade

Tables: articles, places, stock movements, orders, deliveries, suppliers, customers. Nobody types the stock: it is counted from the movements. A **Scanner** finds an article by its barcode, and a list shows what has to be ordered. Only the manager sees the stock value. For a ready example, start from the template [Warehouse and trade](designer/templates.md).

### Construction and installation

Tables: sites, stages, crews, materials, site diary, photos, defects, payments. A calendar shows which crew is on which site. The record card of a site holds everything about it, and the customer signs the handover there. For a ready example, start from the template [Construction and installation](designer/templates.md).

### Agency or studio

Tables: clients, projects, tasks, hours, drafts, invoices. Everybody starts the day with their own tasks, and a **work timer** writes the hours. A list compares the hours sold with the hours spent. For a ready example, start from the template [Agency and projects](designer/templates.md).

### Property management

Tables: buildings, units, tenants, leases, rent, repairs, inspections. A list sorted by end date shows which lease ends next. A colour marks rent that is late. A tenant reports a repair in a public **form**, and it lands on a **Kanban** board.

### Clinic or dental practice

Tables: patients, practitioners, services, appointments. A **Calendar** shows the day with start and end times. The reception moves an appointment by dragging it, and an automation can send a reminder. This plans the day. It is not a system for medical records, and names with appointments are already sensitive data: check the rules of your country before you use it with real patients.

### Bakery

Tables: products, recipes, standing orders, shops. In the evening a **table** adds up what to bake for the next morning. A **Route map** shows the driver the shops in order.

## Where to go next

- New user: [Getting started](getting-started.md)
- Building pages: [Designer](designer.md)
- Installing on your own server: [self-hosted guide](../../../selfhosted/README.md)
