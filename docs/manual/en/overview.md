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

The companies below are made up.

### Equipment rental

Tables: machines, customers, rentals. A **Calendar** shows which machine is out on which day. A **Kanban** board moves each rental from *Booked* to *Returned*. A number tile shows the rentals of this week. The record card of a machine lists its past rentals. The pictures in this manual show such a company.

![A page of the made-up rental company](../../screenshots/page-nf-reports.png)

### Catering kitchen

Tables: clients, orders, dishes, order lines. The office enters orders in a **form**. The kitchen opens a page on a tablet with a **table** of today's dishes, grouped by delivery time. A **Route map** shows the drivers their stops. Kitchen staff do not see prices, because their role hides the price fields.

### Service workshop

Tables: devices, jobs, parts, technicians. A new job starts from a form. **Stages** on the record card show how far the repair is, and the customer signs the handover in a **Signature** field. An automation sends an email when the job is finished. A **Chart** shows jobs per month.

## Where to go next

- New user: [Getting started](getting-started.md)
- Building pages: [Designer](designer.md)
- Installing on your own server: [self-hosted guide](../../../selfhosted/README.md)
