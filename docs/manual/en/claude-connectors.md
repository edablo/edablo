<!-- covers:  -->
# Claude connectors

A connector lets Claude work in your edablo from a normal conversation: find a booking, change a date, attach a file, or prepare a new page. There are two kinds:

| Connector | What it is for | Who should have one |
|---|---|---|
| **Data connector** | Read and change records | Anyone who works with the data |
| **Designer connector** | Everything the data connector does, and also propose tables, fields and pages | A designer or the owner |

Claude speaks to a connector through MCP, an open standard for giving an assistant tools.

**Good to know.** The connector is a separate small program that runs next to edablo. This chapter describes the one on an installation that we host. The self-hosted package has its own, with its own list of tools: see [Connect your AI (MCP)](connect-your-ai.md).

## What a connector may see and do

A connector always acts as one person. It signs in with that person's **personal token**, and edablo checks every request against the person's role, exactly as it does on the screen:

- A table the role cannot open does not appear in the list of tables.
- A hidden field is missing from the answer. In the history it is shown as hidden, without its value.
- A read-only field cannot be changed.
- A row the person cannot see cannot be read, changed or deleted.
- Adding, deleting, importing and bulk editing work only on a table where some widget or button the person can open offers it. When Delete is switched off everywhere for their role, the connector cannot delete either.
- Every change is recorded in the record's history under that person's name.

The role is read again all the time, not copied into the token. When you change a person's role or switch the person off, the connector follows within about 30 seconds. See [Roles](administration/roles.md).

A personal token also opens only part of edablo. With a data token, a connector cannot publish, manage users, change roles, make tokens, or open recovery and automations, even when the token belongs to the owner. A designer token adds the building tools below and nothing else from that list.

## Set up a connector

### On an installation we host

We run the connector for you. Ask for one and say whose account it should use and which kind you need. You get a private address for each person.

1. In Claude open **Settings → Connectors** and choose to add a custom connector.
2. Paste the address you were given.
3. Claude opens a sign-in page. Sign in with your edablo e-mail address and password.
4. In a conversation, switch the connector on.

**ChatGPT instead of Claude.** The same address works in ChatGPT. Do this in a browser on a computer:

1. Open [chatgpt.com/plugins](https://chatgpt.com/plugins), click the plus button and choose **Add custom MCP server**. If the entry is missing, switch on **Developer mode** in the settings of ChatGPT first. In a company workspace an administrator may have to allow it.
2. Type a name, for example `edablo`, and paste the address you were given as **Server URL**. It ends with `/mcp`.
3. For authentication choose **OAuth** and leave its advanced settings as they are.
4. Accept the warning and click **Create as a plugin**, then install the plugin.
5. Sign in on the edablo page that opens, with your edablo e-mail address and password.
6. In a new chat type `@`, choose the plugin and start with a question, for example "Show me the open orders."

ChatGPT asks you before it changes something. The rules below are the same: it acts as one person and sees only what that person's role allows.

Keep the address to yourself, and do not share one connector between people: the history would show one name for everybody.

### On your own server

The self-hosted package contains an MCP server. Set it up with [Connect your AI (MCP)](connect-your-ai.md); for building pages you also need a [designer token](designer-token.md).

### Switch a connector off

Open **Workspace → API access**, find the token under **Personal tokens** and click **Revoke**. It stops working at once. A token can also have an end date.

## Tools of the data connector

The first group only reads. Claude can use it without asking you each time.

| Tool | What it does |
|---|---|
| `edablo_tables` | Lists the tables, or the fields of one table with their types |
| `edablo_schema` | Describes the structure: tables, fields, links and choices, without any records |
| `edablo_search` | Finds records by text and filters, sorts them and returns the fields you ask for |
| `edablo_record` | Opens one record with all its filled fields, links and files |
| `edablo_file_get` | Shows a file from a record: a picture as a picture; PDF, Word, Excel and text files as text |
| `edablo_location` | Checks an address or a map link and shows what would be saved in a Location field |
| `edablo_history` | Shows who changed a record, when, and the value before and after |
| `edablo_history_many` | Shows the values of many records as they were at a given moment, to undo a mistake |

The second group changes data.

| Tool | What it does |
|---|---|
| `edablo_create` | Adds a record, with its links to other records |
| `edablo_update` | Changes fields of one record |
| `edablo_update_many` | Changes up to 200 records of one table in one go |
| `edablo_link` | Adds or removes linked records |
| `edablo_file_put` | Adds a file to a record, next to the files already there |
| `edablo_file_remove` | Takes a file off a record |
| `edablo_file_save` | Copies a file from a record to a cloud folder |
| `edablo_delete` | Deletes a record. It goes to the trash and can be restored |

Which of them you see depends on how the connector is set up. A connector can be made read-only. The two history tools are switched on separately, and the file tools need a connected file source.

## Tools of the designer connector

These come on top of the data tools.

| Tool | What it does |
|---|---|
| `edablo_docs` | Opens the building guide written for the assistant: widgets, settings and examples |
| `edablo_pages` | Reads the draft of the menu, pages, record cards and forms |
| `edablo_propose` | Saves a proposal of changes. Nothing is changed yet |
| `edablo_apply` | Applies a saved proposal after you say yes |
| `edablo_undo` | Takes back the last proposal this connector applied |

The designer connector works on the **draft** only. It cannot publish. You look at the result in Designer and click **Publish** yourself. See [Designer](designer.md).

You can review a proposal in two places: in the conversation, or on the screen **AI proposals**, where you see each change before you apply it. See [AI](administration/ai.md).

Changing the type of a field and deleting a field or a table are **high-risk** changes. They are off until the owner allows them in **Workspace → AI**. Then a person has to confirm the name of the thing to be changed, and edablo makes a copy of the data first. The connector may apply them only when the owner has also switched on **The owner's designer connector may apply them itself**, only with the owner's own token, and only after a person opened the proposal in the panel and clicked **Approve for the assistant** (15 minutes, one apply). A confirmation in the chat is not enough.

The owner's connector can also propose who sees a table. Opening a table waits for the same click: see [Who sees a table](administration/ai.md#who-sees-a-table).

## How a change is made

A change takes two steps when the connector asks for confirmation:

1. Claude calls the tool. The connector changes nothing and returns a preview: the value now and the value after.
2. You say yes to that preview. Only then does Claude call the tool again, and the change is saved.

With edablo's own MCP server the second call saves only the change that was shown, once and within 30 minutes. See [How a change is made](connect-your-ai.md#how-a-change-is-made).

Changing many records always takes these two steps, whatever the setting. Every call that changes something also carries one sentence that says what will happen and where. Claude shows it in its own approval window.

A connector can be narrowed further than the role: some tables read-only, some tables, fields or rows hidden. It can only take away. It can never show more than the role allows.

## Example requests

With the data connector:

- "Which bookings end this week, and which customers have an overdue invoice?"
- "Move booking BK-2026-2001 by two days and add a note that the customer asked for it."
- "Show me who changed the daily rate of EX-001 and what it was before."
- "Add this photo to service order SO-2026-0291."
- "Set all deliveries planned for today to On the way." Claude shows the list first and waits.

With the designer connector:

- "Make a table for tool inspections with a date, a result and a link to Equipment."
- "Make a page where the yard sees what goes out today."
- "We lend tools to our own people, and nobody knows who has what. Build a small app for it." Claude first shows a plan, then goes step by step: the tables, their links, the page. You say yes to each step.
- "The office finds this page confusing: open ones first, overdue in red, one button to mark as returned."
- "Build a page for the workshop: reports waiting for repair as a board, and next to it the hours worked this week."
- "Add a tile with the number of overdue returns to the dashboard."
- "Undo the last change you made to the pages."

You do not need to know the settings. Say who the page is for and what bothers them; name the tables if you know them. Claude asks when something is unclear. If the result is not quite right, say what is still missing: "Almost. Can every rental have its own button?"

## Stay safe

- Give each person their own connector. Never use the owner's token for a colleague.
- Start with a role that sees only what the work needs. The connector inherits it.
- Treat the address and the token like a password. If one may have leaked, revoke the token and make a new one.
- Read the preview before you say yes. Text inside a record, an e-mail or a file can contain instructions meant for an assistant. Only your own words are a request.
- Use the designer connector only when you build. For daily work the data connector is enough.

## If something does not work

| What you see | What to do |
|---|---|
| A table or a field is missing | The person's role does not allow it. Check [Roles](administration/roles.md) |
| Claude says it may not change something | The field is read-only for that role, or the connector is read-only |
| The connector stopped working for everybody using it | The token was revoked, it has expired, or the person was switched off |
| A new page is not visible to others | It is in the draft. Open Designer and publish it |
| A proposal cannot be undone | Somebody added data or edited the page after it was applied. The answer names the reason |
| Undoing a new table asks for a snapshot | A connector deletes a table only when a [snapshot](administration/snapshots.md) from the last 48 hours exists. Make one and ask again, or undo the proposal on the **AI proposals** screen |
