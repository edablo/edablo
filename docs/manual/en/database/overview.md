<!-- covers:  -->
# How the database works

edablo keeps your data in tables. Pages, cards, calendars and charts only show these tables. If you build the tables well, everything else is easy.

![Databases screen](../../../screenshots/screen-rawdata.png)

## The parts of a database

| Part | What it is | Example at Northfield Rentals |
|---|---|---|
| Database | A group of tables. Every company starts with one. | Northfield Rentals |
| Table | A list of things of one kind. | Equipment |
| Record | One thing in the list. It is a row. | Mini excavator, number EX-001 |
| Field | One fact about every record. It is a column. | Daily price |
| Primary field | The first field. It is the name of the record everywhere in the panel. | Machine number |
| Link | A field that points at records of another table. | A rental points at a machine and a customer |

## Plan your tables

1. Write down the things you keep a list of: machines, customers, rentals, service jobs. Each one is a table.
2. For each table, write down the facts you need. Each fact is a field.
3. Where one thing belongs to another, use a link. Do not type the customer name in every rental.
4. Numbers that follow from other numbers are formulas, not typed values.

![The Bookings table with links to Customers and Equipment](../../../screenshots/db-overview-links.png)

A link replaces copying. When the phone number of a customer changes, you correct it once in **Customers**, and every booking shows the new number through a [lookup](field-types.md#lookup).

## Link tables together

1. Open the table **Bookings** and add a field of the type **Link to table**.
2. Choose **Customers** as the linked table. Now the switch **Allow linking to multiple records** appears. It is on. Switch it off if a booking has only one customer.
3. Save. edablo adds a matching field in **Customers** by itself, named after both sides, for example "Bookings - Customer". You can rename it. There you see all bookings of a customer.
4. In **Bookings**, add a **Lookup** to show the phone number of the customer. In **Customers**, add a **Rollup** to add up the values of the bookings.

## Who may change what

| Action | Owner | Designer right | Other roles |
|---|---|---|---|
| Add, rename, duplicate and delete a table | Yes | Yes | No |
| Add, change and delete a field | Yes | Yes | No |
| Decide which roles see or edit a field | Yes | No | No |
| Decide which roles see a table | Yes | No | No |
| Change the order of tables | Yes | Yes | No |
| Add a database | Yes | No | No |
| Work with records | Yes | Yes | As the pages and [permissions](../administration/permissions.md) allow |

## Two kinds of settings on a field

| Kind | What it means |
|---|---|
| Settings of the data | The type, the options, the number of decimals, the formula. They belong to the database. They also work for imports, automations and the API. |
| Settings marked **(everywhere)** | Required, unique, roles, picker filter and similar. They belong to the panel. They work on all pages, and the server checks the rules about access and allowed values. |

A page can make some of these settings tighter for one widget. It cannot make them looser.

## The database chapters

| Chapter | What you learn there |
|---|---|
| [Tables](tables.md) | Add, copy, order, protect, delete and bring back tables |
| [Tools of the table editor](editor-tools.md) | Views, field type colours, jumping to a column, dependencies, deleted fields |
| [Fields](fields.md) | Add, edit, copy, move and delete a field; change its type |
| [Field types](field-types.md) | Every type with every option |
| [How fields are displayed](field-display.md) | Link, button, progress bar, location, formatted text, number and date formats |
| [Rules for values](field-rules.md) | Default values, required, unique, ranges, roles, stages, AI fill |
| [Formulas](formulas.md) | Write, test and explain formulas; list of functions |
| [Import from Excel and CSV](import.md) | Bring data in from a file |

## Good to know

- Before a big change, make a [snapshot](../administration/snapshots.md). It is a copy of all tables that you can look at and restore.
- You can rename a field or a table at any time. Pages, filters and formulas keep working, because they do not remember the name.
- Two tables cannot have the same name. This also holds for tables in different databases of your company.
