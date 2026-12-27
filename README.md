<p align="center">
  <img src="frontend/public/favicon.svg" width="72" alt="edablo logo">
</p>

<h1 align="center">edablo</h1>

<p align="center">
  <b>Open-source panel builder for your business data.</b><br>
  Orders, projects, properties, service, production – your own internal tools, on your own server.
</p>

<p align="center">
  <a href="https://edablo.com">Website</a> ·
  <a href="https://edablo.com/img/demo.mp4">Demo video</a> ·
  <a href="https://docs.edablo.com">Docs</a> ·
  <a href="LICENSE">AGPL-3.0</a>
</p>

[![The 2-minute demo video: a page built from widgets over your own data](site/img/demo-poster.png)](https://edablo.com/img/demo.mp4)

Think **Airtable Interfaces or Retool, but open source and self-hosted**. Your data lives in
[Baserow](https://baserow.io) and PostgreSQL next to the panel; you build the screens your
team uses from ready widgets, decide who sees which row and field, and let your own AI
assistant work in it.

The panel reads records straight from PostgreSQL, so large tables open quickly. Adding, editing
and deleting records goes through Baserow, so its formulas, links and checks keep working.

It fits any business that outgrew spreadsheets: a workshop tracking parts lists and
purchase orders, a property manager with flats, tenants and repairs, a catering kitchen
planning daily orders. It was born inside a machine-building company, which still runs its
real work on it every day.

edablo is built with [Claude Code](https://claude.com/claude-code).

## What you get

![A page built from widgets: tiles and charts over your own data](docs/screenshots/page-nf-dashboard.png)

- **Pages from widgets** – tables, kanban, charts, map, calendar and scheduler, stat tiles,
  forms, hierarchy and tree views. Drag, configure, publish.
- **Draft and live** – design in a draft, preview as any role, publish when ready, roll back.
- **Roles that really hold** – per page, per table, per field and per row; the API and the AI
  never see more than the person.
- **Automations and webhooks** – buttons, triggers and scheduled jobs; plays well with n8n.
- **Printing** – PDF documents from your records.
- **AI help** – ask questions about your data, fill fields with AI, Help that answers from
  the manual.
- **Works with Claude** – an MCP server lets your own assistant read and write records with
  a personal token, and build tables and pages with a designer token.
- **Templates** – start from a ready application and change it.

## Quick start

```sh
curl -fsSL https://edablo.com/install.sh | sh
```

Needs an x86-64 Ubuntu or Debian server with 4 GB of RAM; the script offers to install Docker
if it is missing. It asks a few questions, generates the secrets and starts everything;
it is short and sends nothing anywhere, so [read it first](site/install.sh) if you like.
Prefer to do it by hand? Follow [selfhosted/README.md](selfhosted/README.md).

Then open the manual: [docs.edablo.com](https://docs.edablo.com).

## Repository

| folder | what it holds |
|---|---|
| `selfhosted/` | Docker Compose files, backup and restore, the installation guide |
| `frontend/` | the React application |
| `backend/`, `auth.py`, `config.py` | the FastAPI server |
| `app_templates/`, `templates/` | ready-made applications and pages |
| `mcp/` | the MCP server for your own AI assistant |
| `scripts/` | the checks that run before a pull request (`check.sh`) |
| `docs/` | the manual (the in-app Help answers from it) and screenshots |
| `docs_site/` | builds the documentation website and the PDF |
| `site/` | the website edablo.com and the installer `install.sh` |

## Contributing and support

- **Bugs, questions, ideas:** [Issues](https://github.com/edablo/edablo/issues) and
  [Discussions](https://github.com/edablo/edablo/discussions).
- **Security:** write privately to **security@edablo.com**, never in a public issue – see [SECURITY.md](SECURITY.md).
- **Ask us about hosting**, a rollout or a commercial licence: **contact@edablo.com**.
- To send a change, read [CONTRIBUTING.md](CONTRIBUTING.md); a contributor agreement
  ([CLA.md](CLA.md)) is needed. Be decent to each other: [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Support

edablo is free. You don't have to pay anything, now or later. But if edablo saves you time or
money, we'd be grateful for your support at [ko-fi.com/edablo](https://ko-fi.com/edablo): once or
monthly, any amount. It lets us develop edablo more actively. Support is voluntary and doesn't
include help, extra features or a warranty.

You can also help for free: give the project a star, report a bug or send a fix.

## Licence

edablo is made by Edgar Dąbrowski, trading as EDAB Automation, and is **free software** under the
[GNU Affero General Public License](LICENSE), version 3 or later. You may use, change, share and
host it, also in a business. If you change it and others use your version, also over a network,
offer them its source under the same licence. Keep the line "Built on edablo by EDAB Automation"
in the interface; on a self-hosted installation it also stays under public forms, and only a
commercial licence (contact@edablo.com) permits removing it there ([NOTICE](NOTICE)). The
licence text decides, not this summary.

The name and logo are not part of the licence: a changed version needs its own name
([TRADEMARKS.md](TRADEMARKS.md)). If the AGPL does not suit you, write to contact@edablo.com.

Baserow, PostgreSQL and other third-party components keep their own licences.
