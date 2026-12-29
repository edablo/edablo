<!-- covers: screen:api_tokens -->
<!-- settings: pages/ApiAccessPage.jsx, components/ApiTokensPanel.jsx, components/AutomationKeysPanel.jsx -->
# API access

With a token another program can work with your data: an automation tool such as n8n, a report, an AI connector. Open **Workspace → API access**. Only the **owner** can open this screen. It cannot be given to a role or to a designer.

![API access screen](../../../screenshots/screen-api-tokens.png)

The screen **API access** has four sections. The last one, **Allowed image domains**, is about pictures, not tokens: see [Allowed image domains](#allowed-image-domains).

| Section | What it is for | Do roles apply |
|---|---|---|
| **Baserow API token (for n8n)** | Data tokens: a program reads or writes whole tables | **No** |
| **Personal tokens (assistant connectors)** | A program or AI connector works as one person | Yes |
| **Automation keys (public form links)** | A workflow makes links to public forms | The key reads no data |

Which one do I need?

- A program that must follow your roles: a personal token.
- An assistant such as Claude: a personal token, see [Connect your AI (MCP)](../connect-your-ai.md) on your own server, or [Claude connectors](../claude-connectors.md) on an installation that we host.
- A trusted program that needs every row of some tables: a data token.
- A workflow that sends customers a form: an automation key.

What each kind can see, with a worked example, is in [Permissions](permissions.md#api-and-tokens).

## Data tokens

**A data token skips your roles.** It returns hidden fields and rows outside row rules. Limit it to the tables it needs, and give it only to services you trust.

It also skips the [rules for values](../database/field-rules.md) that belong to the panel: **Required**, **Unique**, **Allowed range** and the defaults marked **edablo only**. The program must send correct values itself.

### Make a token

1. Type the name of the service, for example "Monthly report" (at most 80 characters, each name once).
2. Click **Generate token** next to the name.
3. The box **Your API token** shows three values. Copy them into the other program.
4. Click **I've copied it — Done** to close the box.

![A new data token](../../../screenshots/admin-api-data-token-new.png)

| Value | What it is |
|---|---|
| **Token** | The secret that the program sends |
| **Host** | The address of the data API. |
| **Authentication** | What to choose in the other program: Token, not Basic auth. In n8n add a credential of the type Baserow API. |

Make one token for each service. If one leaks, you revoke only that one. Changes in the history carry the name of the token.

### Rights of a token

A new token can only read, and it reads all tables. Change that in its row, under **Permissions** and **Tables**:

| Setting | What it does | Default |
|---|---|---|
| **Read** | Read rows | On |
| **Create** | Add rows | Off |
| **Update** | Change rows | Off |
| **Delete** | Delete rows | Off |
| **Tables** | **All tables**, or only the tables you tick. Confirm with **Save** or leave with **Cancel**. | **All tables** |

**This token reaches every table of your data** is the hint at a token with **All tables**. **All tables** means every table of your data that exists when you save. A token never reaches the system users table. A table you add later is reached only after you save the token's tables or a permission toggle again.

**Older scope: this token can still reach the system users table** is a warning at a token saved before this limit existed. Save its tables or a permission toggle once to apply the limit.

- **Read**, **Create**, **Update** and **Delete** work at once, also while the program runs.
- A program often asks for the number of a table. It is the **Table id** at the top of an [open table](../database/tables.md#the-table-screen).
- "Mixed scope" means that the rights differ from table to table. Setting the tables again makes them equal.

### Show, replace, revoke

| Button | What it does |
|---|---|
| **Show** | Shows the token again so you can copy it (**Show the token again so you can copy it**). |
| **Regenerate** | Makes a new secret with the same name and rights. The old one stops at once. The panel asks **Regenerate this token?** first. |
| **Revoke** | Removes the token. The panel asks **Revoke this token?** first. Programs that use it stop at once. |

Data tokens have no expiry date. The panel cannot show when a data token was last used. So name each token after its program, look at the list from time to time, and revoke what nobody uses.

**Self-hosted installation.** The data API is not open to the outside. These tokens work only for programs in the same Docker network, with the host `http://baserow`. From outside use a personal token.

## Personal tokens

A personal token starts with `edpat_` and acts as one person. It is limited by the roles of that person: closed tables, hidden and read-only fields, row rules. Changes stand in the history under that person.

You cannot make it on this screen. The token is made on the server, so that it is never left open in a browser. In a self-hosted installation:

```
sudo docker compose exec panel edablo api-token "Stock sync" stock@example.com
```

The first word is the name of the token, the second the e-mail of the account. Without an e-mail it acts as the first owner. The token is printed once. Only its fingerprint is stored, so nobody can show it again. This command makes a token of the kind **data** without an expiry date. A token of the kind **designer** is made with `edablo designer-token create`; see [Designer token](../designer-token.md). On an installation that we host, ask support for a token.

| Kind | What it may do |
|---|---|
| **data** | List tables and fields, read, add, change and delete rows, link and unlink, files, address search, history, read and write comments on records |
| **designer** | The same, and read the structure and pages, create tables and fields, and prepare changes as [AI proposals](ai.md#ai-proposals). Only for an account that is designer or owner. |

Neither kind can publish, manage users, roles or tokens, or start a recovery.

How a program sends it: the header `Authorization` with the value `Bearer edpat_...`, to the address of your workspace. The addresses for records are in [Integrations](integrations.md#from-n8n-to-edablo-read-and-write-records). One request changes at most 200 rows.

### Comments with a token

A program writes a comment in two steps, so that it can show the person who will be notified before anything is sent.

1. `POST /api/comments/preview` with `table_id`, `row_id`, `text` and, if needed, `mention` (a list of names or e-mails) and `parent_comment_id` (the comment it answers). The answer is the comment as it will look, the people who get a notification (`notify`) and the people who are mentioned but get none (`silent`), because they cannot open the record or their account is off. Nothing is saved.
2. `POST /api/comments/send` with the same values and `notify`, the list of `login` values from the first answer. For an owner a `login` is the e-mail of the person, for everybody else a neutral key such as `p-3f…`, the same in history and comments. When other people would be notified by now, the answer is 409 and nothing is saved.

`GET /api/comments?table_id=…&row_id=…` reads the comments of a record. The comment stands under the name of the token's person. The text is plain text of at most 4000 characters and mentions at most 20 people. One token can send 30 comments an hour. A token cannot edit, resolve or delete a comment.

### The list

Each line shows the name, the person, the kind, the state, the dates it was made and last used, and the expiry.

| State | Meaning |
|---|---|
| active | It works |
| revoked | Stopped by an owner, for ever |
| expired | Its date has passed |
| account inactive | The account is deactivated. The token works again when the account is reactivated. |

**Revoke** stops the token at its next request. A change of the person's roles reaches the token within 30 seconds. After 10 wrong tokens from one address within 10 minutes, further wrong tokens from it are answered with "too many attempts" for up to 10 minutes. Valid tokens from the same address keep working.

![Personal tokens, one active and one revoked](../../../screenshots/admin-api-personal-tokens.png)

## Automation keys

With an automation key a workflow can create links to [public forms](../designer/forms.md) without signing in. Example: when a booking ends, n8n makes a link to the form "Return report" and mails it to the customer.

1. Type a label, for example "n8n returns" (at most 120 characters).
2. Click **Create key** next to the label.
3. **Copy this key now — it is not shown again.** It is shown shortened. The eye (**Reveal** and **Hide**) shows the whole key or covers it again. **Copy key** copies it.
4. Click **Done** when the key is safe in your workflow tool.

![A new automation key, shown only once](../../../screenshots/admin-api-automation-key.png)

The list shows every key that still works and the 50 newest revoked ones, with when they were made and last used. **Revoke** stops a key at once. Links that were already made keep working until they expire. Keys have no expiry date.

The program sends a `POST` to `/api/automation/public-links` at the address of your workspace, with the key in the header `X-Automation-Key`:

```
{
  "tableId": 12,
  "mode": "update",
  "rowId": 345,
  "editableFields": ["Condition", "Photos"],
  "contextFields": ["Equipment", "To"],
  "ttlHours": 72
}
```

| Value | Meaning | Default |
|---|---|---|
| `tableId` | The table | Required |
| `mode` | `update` changes one row, `create` adds a new row | `update` |
| `rowId` or `rowIds` | The row, or 1 to 200 rows at once. With many rows you get one answer for each. | Required for `update` |
| `formId` | A published form from the designer. It then decides the fields. | None |
| `editableFields` | Fields the visitor fills in | Required without a form |
| `contextFields` | Fields shown only for reading | None |
| `prefill` | Values stored with a new row, not shown for editing | None |
| `ttlHours` | How long the link works: 1 hour to 365 days | 24 hours |
| `singleUse` | The link stops after one answer | On for `update` |
| `maxUses` | How many answers a `create` link takes | No limit |
| `maxPerDay` | How many answers the link takes in one day | 200 |
| `requireLogin` | The visitor must sign in first | Off |
| `allowUpsert` | With a form that has **Match on**: change the matching row instead of adding one | Off |
| `label` | A name for your list of links | None |

Field types a visitor can fill in: text, long text, URL, e-mail, phone, number, rating, checkbox, date, single and multiple select, duration and file. A visitor can send files up to 10 MB each.

The key cannot read tables. It works only at the address of the workspace where it was made.

## Links to files

The address of a file or a picture from the panel works for at most 1 hour. Do not store such an address in another program or on a web page. Let the program read the record again when it needs the file.

## If a token leaked

1. **Revoke** it, or **Regenerate** a data token.
2. Put the new token into the program.
3. Look at the history of the tables the token could write.
4. For a personal token also think about the password of that person. The token does not reveal it.

## Allowed image domains
By default a page shows only pictures that are stored in edablo. A picture linked from another website is blocked by the browser, because a page must not load things from places we do not control.

Under **Allowed image domains** the owner lists the websites whose pictures are welcome, one per line, for example `images.example.com`. Subdomains of a listed website are included. Press **Save**.

For a listed website our server fetches the picture and shows it from this address. The website never sees who looks at the page. Pictures from any other website keep the hint "Images from other websites may be blocked", with the way out: **Copy into edablo** in the settings of the image, or an upload.

- The server shows only pictures up to 15 MB. SVG files and addresses that are not pictures are refused.
- An address that points to an internal network is refused, also when a listed website redirects to it.
- A website that redirects to another website works only when both are on the list.
- The list is for the whole workspace. Every image widget and card uses it.
