<!-- covers:  -->
# Connect your AI (MCP)

The assistant you already work with often knows your business: your words, your customers, how you work, what you decided last month. If you have worked with it for a while, it understands better which table and which page you need than an AI built into an app, which usually starts from nothing. What it remembers belongs to the assistant, not to edablo.

Your own AI assistant can work in your edablo: find a record, change a date, attach a file, prepare a new page. The self-hosted package contains a small program for this, the **MCP server**. MCP is an open standard for giving an assistant tools. Claude Desktop, claude.ai, Claude Code and many other programs speak it.

This chapter is for an installation on your own server. For an installation that we host, read [Claude connectors](claude-connectors.md).

## What the assistant may see and do

The MCP server has no access of its own. It signs in to edablo with the **personal token** of one person, and edablo checks every request against that person's role, exactly as it does on the screen:

- A table the role cannot open does not appear in the list of tables.
- A hidden field is missing from the answer. In the history it is shown as hidden, without its value.
- A read-only field cannot be changed.
- A row the person cannot see cannot be read, changed or deleted.
- Every change stands in the record's history under that person's name.

The role is read again all the time. When you change the person's role or switch the person off, the assistant follows within about 30 seconds. A revoked or expired token is refused at once.

A personal token opens only part of edablo. It cannot publish, manage users, change roles, make tokens, or open recovery and automations, even when it belongs to the owner. The MCP server never talks to the database and holds none of the panel's secrets.

There are two kinds:

| Kind | What it is for | Token |
|---|---|---|
| **data** | Read and change records and files | `edablo api-token` |
| **designer** | The same, and propose tables, fields and pages | [`edablo designer-token`](designer-token.md) |

## Choose how to connect

| Way | Use it when | The token lives |
|---|---|---|
| **A. On your computer** | One person, Claude Desktop or Claude Code | In the settings of the program on that computer |
| **B. On the server, one address per person** | claude.ai in the browser or on the phone, ChatGPT | In `.env` on the server |
| **C. On the server, every program sends its own token** | Several people, programs that can send a header | With each person |

## 1. Make a token

On the server, in the installation folder:

```
sudo docker compose exec panel edablo api-token claude-anna anna@example.com
```

The first word is a name you choose, so that you recognise the token later. The e-mail address is the person the assistant will act as. The token starts with `edpat_` and is shown once. Keep it like a password and never paste it into a conversation.

For building pages make a [designer token](designer-token.md) instead.

## 2A. On your computer (Claude Desktop, Claude Code)

The program starts the MCP server itself, on your computer. You need Python 3.10 or newer and the folder `mcp` from the edablo repository. Install what it needs into a folder of its own; many systems refuse a plain `pip install`. On Ubuntu and Debian run `sudo apt install python3-venv` first.

```
python3 -m venv ~/edablo-mcp
~/edablo-mcp/bin/pip install -r mcp/requirements.txt
```

The program to start is now `~/edablo-mcp/bin/python`. Where `/path/to/edablo-mcp` stands below, write the full path of that folder. On Windows it is `edablo-mcp\Scripts\python.exe`.

**Claude Desktop.** Open **Settings → Developer → Edit Config** and add:

```json
{
  "mcpServers": {
    "edablo": {
      "command": "/path/to/edablo-mcp/bin/python",
      "args": ["/path/to/edablo/mcp/server.py"],
      "env": {
        "EDABLO_URL": "https://edablo.example.com",
        "EDABLO_TOKEN": "edpat_..."
      }
    }
  }
}
```

Restart Claude Desktop. The tools appear under the name **edablo**.

**Claude Code.**

```
claude mcp add edablo \
  --env EDABLO_URL=https://edablo.example.com \
  --env EDABLO_TOKEN=edpat_... \
  -- ~/edablo-mcp/bin/python /path/to/edablo/mcp/server.py
```

To build pages, use a [designer token](designer-token.md) and add one more setting: `"EDABLO_MCP_SCOPE": "designer"` in Claude Desktop, `--env EDABLO_MCP_SCOPE=designer` in Claude Code.

`EDABLO_URL` is the address you open edablo at. With many companies it is the address of your company.

## 2B. On the server, one address per person (claude.ai, ChatGPT)

claude.ai connects to an address on the internet and cannot send a token with it. So the server keeps the token, and the address itself is the secret.

1. In `.env` on the server:

   ```
   COMPOSE_PROFILES=pdf,https,mcp
   EDABLO_MCP_TOKEN=edpat_...
   EDABLO_MCP_SECRET=<a long random text>
   ```

   Make the random text with `openssl rand -hex 24`. The server refuses to start with a short one.

2. Start it:

   ```
   sudo docker compose up -d
   sudo docker compose logs mcp
   ```

   The log says `one token, secret address /mcp/<secret>`. With `EDABLO_DOMAIN` set, the server answers only to that host name. If your programs reach it under another one (your own reverse proxy), put that name into `EDABLO_MCP_ALLOWED_HOSTS`; a wrong name is answered with 421. Without either, the log warns that the host name is not checked.

3. The address of your connector is `https://<your address>/mcp/<the random text>`. With the `https` profile Caddy already passes `/mcp` on. With your own reverse proxy, send `/mcp` and everything under it to port 8090 of the server (`EDABLO_MCP_BIND`, `EDABLO_MCP_HOST_PORT`). In an installation for many companies `/mcp` answers only on the main address (`EDABLO_DOMAIN`), not on the addresses of the companies.

4. In claude.ai open **Settings → Connectors → Add custom connector**, give it a name and paste the address. Leave the OAuth fields empty.

5. In a conversation, switch the connector on.

**In ChatGPT** steps 4 and 5 are different. Do them in a browser on a computer:

1. Open [chatgpt.com/plugins](https://chatgpt.com/plugins), click the plus button and choose **Add custom MCP server**. If the entry is missing, switch on **Developer mode** in the settings of ChatGPT first. In a company workspace an administrator may have to allow it.
2. Type a name and paste the address from step 3 as **Server URL**.
3. For authentication choose **No authentication**: the address itself is the secret.
4. Accept the warning, click **Create as a plugin** and install the plugin.
5. In a new chat type `@`, choose the plugin and ask for something.

**Whoever knows the address works as that person.** Do not share it. When your program can send a header, use way C instead: there the address is no secret. The included Caddy keeps the secret out of its log; in your own reverse proxy switch the access log off for `/mcp/`. One address serves one person; for a second person run a second copy with its own token and secret, or use way C. To close an address, revoke the token (below) or change `EDABLO_MCP_SECRET` and run `sudo docker compose up -d`.

## 2C. On the server, every program sends its own token

Leave `EDABLO_MCP_TOKEN` and `EDABLO_MCP_SECRET` empty:

```
COMPOSE_PROFILES=pdf,https,mcp
```

Now the address is `https://<your address>/mcp` for everybody, and every request must carry the person's own token in the header `Authorization: Bearer edpat_...`. A request without one, or with a token edablo does not accept, gets 401 before any tool runs, so a stranger does not even see the list of tools. The server stores no token.

A token edablo does not know counts as a failed attempt for the address it came from. After 10 in 10 minutes that address gets "Too many attempts" for a while; other people keep working. The MCP server passes each caller's address on to edablo, and edablo believes it only from the MCP server of this installation. With your own reverse proxy in front of `/mcp`, name that proxy in `EDABLO_TRUSTED_PROXIES` (see the installation guide); otherwise everybody shares the proxy's address and one person's wrong tokens slow down all of them.

Claude Code:

```
claude mcp add --transport http edablo https://edablo.example.com/mcp \
  --header "Authorization: Bearer edpat_..."
```

Any other MCP client: choose the transport **Streamable HTTP**, the address above, and add the header. A check from the command line:

```
curl -s https://edablo.example.com/mcp \
  -H "Authorization: Bearer edpat_..." \
  -H "Content-Type: application/json" -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## Settings

Set them in `.env` on the server. On your own computer use the names in the second column.

| In `.env` | On your computer | What it does |
|---|---|---|
| `EDABLO_MCP_TOKEN` | `EDABLO_TOKEN` | The personal token. Empty on the server = way C |
| `EDABLO_MCP_SECRET` | | The secret part of the address, for way B |
| `EDABLO_MCP_SCOPE` | `EDABLO_MCP_SCOPE` | `data` (default) or `designer`. `designer` adds the building tools and needs a designer token |
| `EDABLO_MCP_READ_ONLY` | `EDABLO_MCP_READ_ONLY` | `1` = the assistant can only read. The tools that change something are not offered |
| `EDABLO_MCP_CONFIRM` | `EDABLO_MCP_CONFIRM` | `1` (default) = every change takes two steps. `0` = one step: the change is saved at once. Only a change of many records in one call still shows a preview first |
| `EDABLO_MCP_PANEL_URL` | `EDABLO_URL` | Where the MCP server reaches edablo. On the server leave it empty with one company. With many companies set the address of the company the token belongs to |
| `EDABLO_MCP_BIND`, `EDABLO_MCP_HOST_PORT` | | Where the MCP server listens on the host. Default `127.0.0.1` and `8090` |

These settings can only take away. Nothing here gives the assistant more than the role allows.

## Tools of the data connector

The first group only reads.

| Tool | What it does |
|---|---|
| `edablo_tables` | Lists the tables, or the fields of one table with their types |
| `edablo_schema` | Describes the structure: tables, fields, links and choices, without any records |
| `edablo_search` | Finds records by text and filters, sorts them and returns the fields you ask for |
| `edablo_record` | Opens one record with all its filled fields, links and files |
| `edablo_history` | Shows who changed a record, when, and the value before and after |
| `edablo_history_many` | Shows the values of up to 200 records as they were at a given moment, to undo a mistake |
| `edablo_file_get` | Shows a file from a record: a picture as a picture; PDF, Word, Excel and text files as text |
| `edablo_location` | Looks an address up and returns places with coordinates for a Location field |
| `edablo_manual` | Searches this manual and opens a chapter, so the assistant can explain how edablo works |

The second group changes data.

| Tool | What it does |
|---|---|
| `edablo_create` | Adds a record, with its links to other records |
| `edablo_update` | Changes fields of one record |
| `edablo_update_many` | Changes up to 200 records of one table in one go |
| `edablo_link` | Adds or removes linked records |
| `edablo_file_put` | Adds a file to a record, next to the files already there |
| `edablo_file_remove` | Takes a file off a record |
| `edablo_delete` | Deletes a record. It goes to the trash and can be restored |

## Tools of the designer connector

These come on top of the data tools when `EDABLO_MCP_SCOPE=designer`.

| Tool | What it does |
|---|---|
| `edablo_docs` | Opens the building guide written for the assistant: widgets, settings and examples |
| `edablo_pages` | Reads the draft of the menu, pages, record cards and forms |
| `edablo_access` | Says which roles see a table, a page or a widget, and why a role does not. Owner's token only |
| `edablo_propose` | Saves a proposal of changes. Nothing is changed yet |
| `edablo_apply` | Applies a saved proposal after you say yes |
| `edablo_undo` | Takes back a proposal this token applied |

The designer tools work on the **draft** only. They cannot publish. You look at the result in Designer and click **Publish** yourself. See [Designer](designer.md).

You can review a proposal in the conversation or on the screen **AI proposals**, where you see each change before it is applied. See [AI](administration/ai.md).

A whole small app comes as one proposal: tables, their fields, links between them, a page, the menu entry and example records in the new tables. You say yes once, and `edablo_undo` takes the whole back. If a step fails, nothing of the proposal stays. If the assistant stops in the middle and does not come back, edablo closes the proposal as failed after an hour; check then which steps were made. Before the assistant builds new tables, edablo makes a data snapshot if the workspace has none from the last 48 hours, so the first such build can take a little longer. See [A whole small app in one proposal](administration/ai.md#a-whole-small-app-in-one-proposal).

Changing the type of a field and deleting a field or a table are **high-risk** changes. They are off until the owner allows them in **Workspace → AI**. The assistant may apply them only when the owner has also switched on **The owner's designer connector may apply them itself**, only with the owner's own token, and only after a person approved the change in the panel: the assistant gives you a link to the proposal, you check what it removes, type the name and click **Approve for the assistant**. The approval lasts 15 minutes and one apply. The assistant cannot approve for you. edablo makes a copy of the data first.

You can also ask who should see a table, for example "Open the tables Tools and Repairs for the role Office". The same works for a field, for example "Hide the price from Drivers". The assistant proposes it and gives you a link. Only the owner's token can do this. More access always waits for the owner's click on **Approve for the assistant**, one click for all tables of the proposal. Less access needs only your yes in the chat. First switch on **The owner's designer connector may change who sees a table or a field** in **Workspace → AI**. Without it you apply the proposal on its page. See [Who sees a table](administration/ai.md#who-sees-a-table).

## How a change is made

A change takes two steps:

1. The assistant calls the tool. Nothing is saved, and it gets a preview: the value now and the value after.
2. You say yes to that preview. Only then does the assistant call the tool again, and the change is saved.

The second call saves only the change that was shown: the same person, the same values, and a record that did not change in between. A preview counts once, for 30 minutes. In every other case nothing is saved and a new preview comes back.

The server does not see your answer. You decide in your program's own approval window: let it ask you every time before a tool that changes something, and read what it shows.

Changing many records always takes these two steps, whatever the setting.

## Switch it off

Open **Workspace → API access**, find the token under **Personal tokens** and click **Revoke**. The next request with it is refused. See [API access](administration/api-access.md#personal-tokens).

To stop the MCP server itself, take `mcp` out of `COMPOSE_PROFILES` and run `sudo docker compose --profile mcp rm -sf mcp`.

## Stay safe

- Give each person their own token. Never use the owner's token for a colleague: the history would show one name for everybody.
- Start with a role that sees only what the work needs. The assistant inherits it.
- Treat the token and the address of way B like a password. If one may have leaked, revoke the token and make a new one.
- In a table with more than 50 000 records the assistant does not change the options of a choice field. Do that in the panel.
- Read the preview before you say yes. Text inside a record or a file can contain instructions meant for an assistant. Only your own words are a request.
- Use the designer kind only when you build. For daily work the data kind is enough.
- The assistant's provider receives what the tools return. Connect only an assistant you trust with that data.

## If something does not work

| What you see | What to do |
|---|---|
| `edablo refuses the token` | The token was revoked, has expired, or the person is switched off. Make a new one |
| The same with a fresh token, many companies | `EDABLO_MCP_PANEL_URL` (or `EDABLO_URL`) must be the address of the company the token belongs to |
| `not started: EDABLO_MCP_SECRET must have at least 24 characters` | Way B needs the secret. Or empty `EDABLO_MCP_TOKEN` for way C |
| The address answers 404 | Way B: the address must end with `/mcp/<the random text>` |
| The address answers 502 | The profile `mcp` is not in `COMPOSE_PROFILES`, or the container is not running: `sudo docker compose logs mcp` |
| A table or a field is missing | The person's role does not allow it. Check [Roles](administration/roles.md) |
| A person who is not the owner sees no table at all | A token reaches the tables of the pages on that person's menu, in the published interface. A new table is also the owner's alone until the owner opens it with **Who can see this table** |
| People read **You have no access to this table** on a page that the AI made | A table that an AI proposal creates is visible only to the owner, like every new table. The owner opens it in **Workspace → Databases**, menu of the table, **Who can see this table**, or asks the assistant to propose it and approves with one click |
| The designer tools are missing | Set `EDABLO_MCP_SCOPE=designer` and use a [designer token](designer-token.md) |
| `AI features are turned off for this workspace` | The owner switches them on in **Workspace → AI**. The designer tools need it; the data tools do not |
| A new page is not visible to others | It is in the draft. Open Designer and publish it |
