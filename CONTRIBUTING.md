# Contributing to edablo

Questions, bugs and ideas go to the **Issues** of this repository. Security problems do
not: see [SECURITY.md](SECURITY.md).

## How a change gets in

1. **Open an issue first** for anything larger than a small fix, so nobody writes code
   that will not be merged.
2. **Open a pull request** against `main`. One subject per pull request. Say what changes
   for the user and how you checked it.
3. **Sign the contributor agreement** ([CLA.md](CLA.md)), one page in plain English.
   You keep your copyright; you allow Edgar Dąbrowski, trading as EDAB Automation, to
   license your contribution under the AGPL and also commercially. A bot asks for it in your first pull request: answer with
   the sentence it shows. Once per person. Without it the change cannot be merged.
4. **Review and tests.** Every change is read in full by a reviewer who did not write it,
   and tried on a test installation. CI must be green. A new commit after the review means
   a new review. For a first-time contributor CI starts after the maintainer allows it.
5. **Merge.** Only the project owner merges, by hand. There is no auto-merge, no bot or
   workflow merges or approves, and nobody pushes to `main` directly. The rules of the
   branch enforce this: green CI, a signed agreement, and the review of the owner named in
   [CODEOWNERS](.github/CODEOWNERS).

We may decline a change that works but does not fit the product.

## Setting up

You need git, Node 20, Python 3.13 with `venv`, and Docker (your user must be allowed to
run it). Work in a virtual environment: current Ubuntu and Debian refuse a system-wide
`pip install`.

    cd frontend && npm ci && npm run build && cd ..
    python3 -m venv ../edablo-venv && . ../edablo-venv/bin/activate    # outside the repository
    pip install --no-deps --require-hashes -r requirements.lock
    pip install --require-hashes -r mcp/requirements.lock    # the tests of the MCP server
    docker build -t edablo:local .

Then follow [selfhosted/README.md](selfhosted/README.md) with `EDABLO_IMAGE=edablo` and
`EDABLO_VERSION=local` in `.env`.

## Before you open a pull request

    ./scripts/check.sh           # everything CI runs, except the Docker image
    ./scripts/check.sh quick     # lint, checks and the public-content scan, without tests

Tests are plain scripts: `python3 backend/scripts/test_<name>.py` and
`node frontend/scripts/test_<name>.cjs`. They need no database and no network. A fix
comes with a test that fails without it.

## Conventions

- edablo is licensed under the AGPL, version 3 or later. A new source file starts with
  `SPDX-License-Identifier: AGPL-3.0-or-later`; `python3 backend/scripts/spdx_headers.py --write`
  adds the line.
- **Nothing about one company in the code.** Texts, labels, colours, the meaning of a
  status: all of it is a setting of the widget or the installation.
- Reuse what is there before adding a component or a dependency.
- The interface is written in English; translations live in `frontend/src/i18n/locales`.
- Icons come from `lucide-react`. Colours, radii and font sizes come from the theme
  tokens; the checks refuse literal values.
- Commit titles say what changed, in English.
- **No real data**: no customer names, e-mail addresses, server addresses or keys, also
  in tests and comments. Use `example.com` and `192.0.2.x`.
  `python3 scripts/public_scan.py` checks this.

## References you will meet in comments

edablo was developed in a private repository first. Comments still carry its references:
`T1234` (a ticket), `KL-123` (a note about a past mistake), and names of internal
documents such as `DOCS_…` or `INSTRUKCJA`, and of internal tools such as
`edablo-deploy-dev`. They are not published. The comment itself is
meant to be enough; if it is not, open an issue. Some comments are in Polish.
