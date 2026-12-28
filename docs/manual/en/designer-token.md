<!-- covers:  -->
# Designer token

A designer token lets an AI assistant **build** in your edablo: propose tables, fields, pages, record cards and forms. It is a [personal token](administration/api-access.md#personal-tokens) of the kind **designer**. For reading and changing records the ordinary token is enough; see [Connect your AI (MCP)](connect-your-ai.md).

## What it may do

- Everything a data token may do, within the role of the person.
- Read the structure and the draft of the pages.
- Create tables and fields, and save changes as [AI proposals](administration/ai.md#ai-proposals).

What it may not do: publish, manage users, roles or tokens, start a recovery, or change who may see, edit or add on a field, the stage workflow of a field (which move, by which roles), the AI fill of a field, or whether a button runs its webhook silently. A person sets those in the panel. Every change it makes to a page goes to the draft. A person publishes.

Changing the type of a field and deleting a field or a table stay off until the owner allows them in **Workspace → AI**.

## Who can have one

The command makes a designer token for an **owner**. The person must be active. (A designer token can also belong to an account that is a designer, see [API access](administration/api-access.md#personal-tokens); the command is the owner's way.) edablo checks the role again on every request: when the person is neither an owner nor a designer any more, the token stops building at once, without being revoked.

A designer token always has an end date. The default is 90 days, the longest is 366.

## Before you start

The owner switches on **AI features are available in this workspace** in **Workspace → AI**. While it is off, edablo refuses every proposal, also from a designer token. No AI key is needed for this: your assistant does the thinking, edablo only checks and stores what it proposes. See [AI](administration/ai.md#settings).

## Make one

On the server, in the installation folder:

```
sudo docker compose exec panel edablo designer-token create claude-build
```

`claude-build` is a name you choose. Without an e-mail address the token acts as the administrator from `.env`. For another owner, and for 30 days:

```
sudo docker compose exec panel edablo designer-token create claude-build anna@example.com --days 30
```

The token starts with `edpat_` and is shown once. Only its fingerprint is stored, so nobody can show it again. Give it to the MCP server as its token and set the kind to designer:

```
EDABLO_MCP_TOKEN=edpat_...
EDABLO_MCP_SCOPE=designer
```

These are the names in `.env` on the server. When the MCP server runs [on your own computer](connect-your-ai.md#2a-on-your-computer-claude-desktop-claude-code), the token is `EDABLO_TOKEN` and the kind is `EDABLO_MCP_SCOPE`, both in the settings of your program.

On an installation with many companies add `--company <name in its address>`.

## See the tokens

```
sudo docker compose exec panel edablo designer-token list
```

Each line shows the id, the state (`active`, `expired`, `revoked`), the person, the end date, when it was last used and the name. The token itself is never shown.

The owner sees the same tokens in **Workspace → API access**, under **Personal tokens**, with the kind **designer**.

## Revoke one

Either on the server, with the id from the list:

```
sudo docker compose exec panel edablo designer-token revoke 1a2b3c4d5e6f
```

or in the panel: **Workspace → API access → Personal tokens → Revoke**.

The next request with the token gets the answer 401. A revoked token cannot be switched on again; make a new one.

## Good practice

- Make the token when you start building and revoke it when you finish.
- Keep it out of conversations, e-mails and screenshots. If it may have leaked, revoke it.
- Use a data token for daily work. A designer token is for building.
