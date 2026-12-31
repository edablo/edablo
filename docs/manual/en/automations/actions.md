<!-- covers:  -->
<!-- settings: components/automations/StepCards.jsx, components/automations/NewStepCards.jsx, components/automations/AiCard.jsx, components/automations/StepRetry.jsx -->
# Actions

Actions are the steps after the trigger. They run one after another. Press **Add action** to choose one, **Cancel** closes the list. The owner and designers can build them.

![All steps you can add](../../../screenshots/auto-action-menu.png)

| Action | What it does | Short name in the list |
|---|---|---|
| **Create a row** | Adds a row to a table | **Create row** |
| **Update a row** | Changes one row | **Update row** |
| **Delete a row** | Deletes one row | **Delete row** |
| **Create many rows** | Adds a list of rows in one step | **Create many rows** |
| **Update many rows** | Changes a list of rows in one step | **Update many rows** |
| **Get single row** | Reads one row for later steps | **Get row** |
| **List multiple rows** | Reads many rows for later steps | **List rows** |
| **Summarize field** | Calculates one number from a table | **Aggregate rows**, in the list of automations **Aggregate** |
| **Send an HTTP request** | Calls another program | **HTTP request** |
| **Send email (edablo)** | Sends a mail with the mail service of the panel | **Send email** |
| **Send an email (SMTP)** | Greyed out. It needs another mail service that is not set up. Use the one above. | **Send email** |
| **AI prompt** | Asks an AI model and gives you its answer | **AI agent** |
| **Read a CSV file** | Turns a CSV file into a list of rows | **Read a CSV file** |
| **Start another automation** | Starts an automation that waits for a call | **Start automation** |
| **Iterate on items** | Repeats steps for each item of a list | **Loop** |
| Router | Chooses between branches | **Router** |

A step named **Slack message** can appear in older automations. You cannot add a new one.

## Text or Formula

Almost every value has the small switch **Text** and **Formula**.

| Choice | What it does |
|---|---|
| **Text** | Takes exactly what you type (**plain text**) |
| **Formula** | Calculates the value, for example from the row that started the automation. Pick values with Variables. See [Formulas](formulas.md). |

## Create a row

| Setting | What it does |
|---|---|
| **Create in table** | Where to add the row. Choose at **Select a table**. |
| **Field values** | **Add field** adds a line. Choose the field at **Select a field** and give its value. Fields you leave out get their default. |

- A link field takes the ID of a row, a single select the name of the option.
- Formula, lookup and other calculated fields are not in the list, because nobody can write to them.

![Adding a row: the machine comes from the booking, the kind is fixed text](../../../screenshots/auto-action-create.png)

## Update a row

| Setting | What it does |
|---|---|
| **Table** | The table of the row |
| **Row ID** | Which row. Usually a formula: the ID of the trigger row, or of a linked row. |
| **Field values** | The fields to change. The others stay. |

## Delete a row

Needs **Table** and **Row ID**. Put a condition before it, and test with a copy of a row. A deleted row goes to the trash of the table.

## Create many rows, Update many rows

One step for a whole list, without a loop.

| Setting | What it does |
|---|---|
| **Create in table** or **Table** | The table of the rows |
| **Rows** | The list. Choose an earlier step at **Pick a list**, write a formula, or type the rows as JSON. Then the box shows **Own list (below)**. |

Example of a typed list: `[{"Name": "First"}, {"Name": "Second"}]`

- The names in the list must be the names of the fields in the table. An unknown name stops the run, and nothing is written.
- For an update every row also needs `"id"`, the ID of the row to change.
- At most 1000 rows at once.
- A value that does not fit the field stops the run. The history says which row and field.

## Get single row

Reads one row, so that later steps can use its fields. Choose the **Table** and give the **Row ID**. Typical use: the trigger row is a booking, and you need the e-mail of its customer. If you do not know the ID, use "List multiple rows" with a filter.

## List multiple rows

| Setting | What it does |
|---|---|
| **Table** | Where to read |
| **Filters** | Which rows. **Add filter** adds a line: field, operator, value. With several lines choose AND (all must fit) or **OR** (one is enough). The field list is empty until you choose a table (**Pick a table first**). |
| **Rows at most** | How many rows the step reads: 200 in a new step, up to 1000. If more rows match, the rest is left out, and the step says so in [the run history](runs.md) |
| **Search (optional)** | Text that must occur anywhere in the row |

| Operator | Fits when |
|---|---|
| **is**, **is not** | The value is the same, or not the same |
| **contains**, **doesn't contain** | The text occurs, or does not occur |
| > , >= , < , <= | Compares numbers |
| **select is** | A single select has this option. Choose it under **Option** |
| **checkbox is** | The checkbox is on or off |
| **is empty**, **is not empty** | The field has no value, or any value |

Use the result in [Iterate on items](#iterate-on-items). You can also use it without a loop: in Variables each field stands as "Number of all rows", "Open amount of all rows" and so on, and gives the values of all rows, one on each line. One e-mail can then name every overdue invoice.

![Reading the overdue invoices](../../../screenshots/auto-action-list.png)

## Summarize field

| Setting | What it does | Default |
|---|---|---|
| **Table** | Where to read | None |
| **Field** | The field to calculate | None |
| **Aggregation** | sum, average, min, max, median, count, unique count, empty count or not empty count | sum |

It takes the whole table. If you need only a part, for example unpaid invoices, use a formula field that is 0 for the other rows.

## Send an HTTP request

| Setting | What it does | Default |
|---|---|---|
| **Method** | GET, POST, PUT, DELETE, PATCH, HEAD or OPTIONS | POST |
| **URL** | The address of the other program | Empty |
| **Headers** | **Add header** adds a name and a value, for example a key of the service | None |
| **Body** | **None** sends nothing. **JSON** sends structured text. **Raw** sends any text. **Form** sends lines of names and values. | **None** |

The answer of the service is available to later steps. Check it with a condition when the next steps depend on it. If nobody answers, the run stops.

Everybody who can edit automations can read the keys in the headers.

![Calling another program](../../../screenshots/auto-action-http.png)

## Send email (edablo)

| Setting | What it does | Limit |
|---|---|---|
| **To** | One or more addresses, with a comma or semicolon between them. Use a formula to take the address from a row; one value from a row gives one address. | 20 |
| **Subject** | The subject line | 300 characters |
| **Body** | The text. **Plain text** sends it as typed. **HTML** allows formatting with HTML tags. | 100,000 characters |
| **Insert as HTML** (for HTML) | For each value from a record: inserts its formatting too, for example from a rich text field | Off |

- In **HTML** the tags you write in the body format the mail, and a value from a record is inserted as text, exactly as it stands in the record. With **Insert as HTML** a value keeps its formatting and links; scripts, forms and pictures from the web are left out.
- An HTML step saved in an earlier version works as before until you save it again. Then its values are inserted as text, unless you choose **Insert as HTML**.
- The installation must be able to send mail: [E-mail](../administration/integrations.md#e-mail). The sender is the address set there.
- Under the text stands a line with the name of your company, for example "Sent by Northfield Rental", so the reader knows who the mail is from. It is in the panel language of the person who saved the step. A step last saved before this was added shows only the name: save and publish the automation to get the whole line.
- You can type several addresses in **To**, and use several values, with commas between them. One value from a record may hold only one address. If it holds more, the mail goes to nobody and the run history says why. A step saved in an earlier version accepts such a value until you save its automation again.
- A workspace can send 60 mail steps per hour.
- With a wrong or empty address, an empty subject or an empty body the mail is not sent. The [run history](runs.md#run-history) shows the run as failed, with the reason. The steps after the mail still run. Check with a condition that the customer has an e-mail.

![A mail to a customer](../../../screenshots/auto-action-email.png)

### Send an email (SMTP)

You see its fields only in an older automation: **To**, **Cc**, **Bcc**, **From email**, **From name**, **Subject** and **Body**. Replace the step with "Send email (edablo)".

## AI prompt

Greyed out until the person who runs the server adds an AI provider to the database service. This is a different setting from [AI in the panel](../administration/ai.md), and its budgets do not count here.

| Setting | What it does | Default |
|---|---|---|
| **Prompt** | What the model should do. Add values from the row with a formula. | Empty |
| **Output** | **text** gives free text. **choice** makes the model choose one answer. | **text** |
| **Choices** (for choice) | The answers it can choose from, with commas between them | Empty |
| **Temperature** | 0 to 2. Low gives the same answer each time, high gives variety. | The provider's |
| **AI provider** | One of the providers set up on the server | The first one |
| **Model** | One of the models of this provider | The first one |

The answer is in the variable "Result". The data in the prompt goes to the AI provider.

## Read a CSV file

| Setting | What it does | Default |
|---|---|---|
| **Read from** | Where the CSV is: **A file** from a File field, or **Text** you give in the step | A file |
| **File** | A File field of the trigger row or of an earlier step. The first file of the field is read. The empty list shows **Select a File field**, or **No earlier step has a File field** when there is nothing to choose. | None |
| **CSV text** | The text itself, often a formula | Empty |
| **Separator** | The sign between the columns: **Comma**, **Semicolon**, **Tab** or **Pipe**. Excel in many countries writes a semicolon. | Comma |
| **Encoding** | How the letters are stored: **UTF-8** for most files, **UTF-8 with BOM** when the first column name starts with a strange sign, **Latin-1** when letters with accents come out wrong | UTF-8 |
| **First line has the column names** | On: the first line gives the names. Off: the columns are called column_1, column_2 and so on. | On |

The file cannot come from a web address.

1. Start with "Rows are created" on a table with a File field.
2. Add "Read a CSV file" and choose the field.
3. Add "Create many rows" and pick that list. The column names in the file must be the field names of the table.

If the names differ, use [Iterate on items](#iterate-on-items) with "Create a row" inside. There "Current item" is one line of the file: add the column name at the end, for example `.item.Amount`.

## Start another automation

| Setting | What it does |
|---|---|
| **Automation to start** | Press **Select an automation** and choose. You can choose an automation of this workspace with a [Manual](triggers.md#manual-trigger) or Periodic trigger |

- The other automation must be published and live, or this step fails. The list marks the others with "(not live)".
- This automation goes on without waiting for the other one, and gets no data from it.
- An automation cannot start itself. Do not let two automations start each other.

Use it for work that several automations share, and to go on after a [Router](#router).

## Iterate on items

Runs the steps inside it once for each item of a list.

| Setting | What it does |
|---|---|
| **Source — the list to iterate** | Choose at **Pick a list**: the rows of the trigger, or the result of "List multiple rows", "Read a CSV file", "Create many rows" or "Update many rows" |
| **Custom formula** | Any formula that gives a list. Then the box shows **Custom formula (below)**. |

1. Add "List multiple rows" with the table Invoices and Status select is Overdue.
2. Add "Iterate on items" and choose that list.
3. Inside the loop add "Send email (edablo)". Take the address from the current item.

Remember the limit of mails. The run stops at the first item that fails. A refused mail does not stop it: the other mails go out.

## If this step fails

Every step has this setting at its end, except the trigger, the loop and the Router. It needs Baserow 3 on the server. With an older version the setting is not there.

| Setting | What it does | Default |
|---|---|---|
| **If this step fails** | **Stop the run**, or try the step again: from **Try 1 more time** to **Try up to 5 more times** | **Stop the run** |
| **Try again when** | Only for steps that call an address, also "Send email (edablo)". **Only when there is no answer**, **Also when the server is busy (429, 500 and above)** or **Also on every error answer (400 and above)** | The middle one, when you switch trying again on |

- **Own condition, set in Baserow** stands there when somebody wrote another condition in Baserow. It stays until you choose something else.
- The setting is saved at once, without **Save**. Publish the automation so that the live version uses it.
- The waits between the tries are 1, 1, 2, 3 and 6 seconds. They are fixed. For a service that is away for minutes, five tries are not enough.
- No answer also means: the answer did not come within the time limit of the step. The history shows it as HTTP 504.
- When a try works, the run goes on as if nothing had happened. When the last one fails too, the run stops and counts as failed.
- With **Also when the server is busy** or **Also on every error answer**, an error answer that stays makes the run fail. Without them, an answer such as 503 is only noted at the step and the run goes on.
- A mistake in the settings, such as a table that is gone, or a record that does not exist, is not tried again. It would fail the same way.
- A request that got no answer may still have been carried out. Use this for calls that may arrive twice.

## Router

A Router splits the way. Each branch has a name (**Branch name**) and a **Condition**. The first branch that fits runs. "Otherwise" runs when none fits.

| Control | What it does |
|---|---|
| **Builder** | **Build the condition** with fields, operators and values, like a [filter](../designer/filters.md). On choice fields and links also **has any of** and **has none of**; links are compared by name. Not possible if the formula was written by hand. |
| **Formula** | Write the condition as a [formula](formulas.md), for example `equal(a, b)` |
| Reads | Which step's row the condition looks at. Shown when there are several. A change clears the condition. |

- An empty condition always fits.
- The builder tells you which conditions an automation cannot use. Such a condition is skipped, so replace it.
- A comparison of a number fails when the field is empty, and the whole run stops. Make the number required, or give it a default.
- Branches do not join again. A Router is the last step of its chain.

![A condition with two ways](../../../screenshots/auto-router.png)
