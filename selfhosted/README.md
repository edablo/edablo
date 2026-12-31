# edablo, self-hosted

edablo is a panel for your company's own data: tables, pages you design yourself
(tables, boards, calendars, charts, record forms), files, roles and permissions.
This folder installs it on your server with Docker: the panel, Baserow (the database
engine behind it) and Postgres. One installation serves one company, or [many companies of your own group](#9-one-company-or-many).

The links to the manual and to other files work in the
[repository](https://github.com/edablo/edablo/tree/main/selfhosted). On the server you have only the
files of this folder.

Contents: [without a terminal](#without-a-terminal) · [requirements](#1-server-requirements) · [install](#2-install-on-a-fresh-server) ·
[first sign-in](#3-first-start-and-first-sign-in) · [HTTPS](#4-https) · [AI](#5-ai-optional) ·
[update](#6-update) · [backup and restore](#7-backup-and-restore) · [options](#8-options) ·
[integrations](#integrations) · [one company or many](#9-one-company-or-many) ·
[problems](#10-when-something-is-wrong) · [support](#11-support)

## Without a terminal

You can also start edablo from the control panel of a server provider and finish in the browser.
edablo is free. You pay only for the server, directly to the provider.

1. **Get a server** with 4 GB of RAM or more. Tried at Hostinger: on their page for
   [servers with Docker](https://www.hostinger.com/docker-hosting) take KVM 1 or larger and choose
   the period yourself. System: Docker and Traefik.
2. **Start edablo on it.** Open **Docker Manager → Compose → Compose from URL**, paste

       https://edablo.com/easy/traefik/docker-compose.yml

   type the name `edablo` and press **Deploy**. After about two minutes open the address of the
   server in your browser. One warning from the browser is expected: the server has no certificate yet.

Another provider: anything that starts a Docker Compose file from an address. Where Traefik does
not run on the server, the address is `https://edablo.com/easy/docker-compose.yml`.

Every step, with the setup code and your own domain:
[Your own server, without a terminal](../docs/manual/en/own-server.md). The rest of this page is
about the way with a terminal; its scripts belong to that way.

## 1. Server requirements

| | Minimum | Comfortable |
|---|---|---|
| CPU | 2 cores, x86-64 | 4 cores |
| RAM | 4 GB and 2 GB of swap | 8 GB |
| Disk | 30 GB SSD | 80 GB SSD plus your files |

- Linux with Docker Engine 24 or newer and the Compose plugin 2.20 or newer.
- Measured on an empty installation at rest, without PDF: about 2.4 GB of RAM with the
  default 3 Baserow workers, about 1.7 GB with 1; data and users add to it.
- Most of the memory is Baserow: 0.4-0.7 GB for each of its 3 worker processes
  (`BASEROW_WORKERS`). On a 4 GB server set it to `2` and add swap. The
  one-command installer sets the first and offers the second; by hand:

      sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
      sudo mkswap /swapfile && sudo swapon /swapfile
      echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

  Do not skip the swap: a 4 GB server without it can stop answering altogether, SSH included,
  when several things need memory at once (measured with the profiles `office` and `cad`).
  On btrfs, zfs and in containers (LXC, OpenVZ) a swap file made this way does not work: add
  swap the way your system or provider describes. To remove it later:

      sudo swapoff /swapfile && sudo rm /swapfile
      sudo sed -i '\|^/swapfile |d' /etc/fstab

- **PDF export and printing** use a separate service (Gotenberg), **on by default**:
  about 1.7 GB of disk and 280 MB of RAM. To run without it, set `COMPOSE_PROFILES=`
  (empty, or only `https`) in `.env`; on a running installation also
  `sudo docker compose --profile pdf rm -sf gotenberg print-gate`.
- **Previews of Office files** and the **3D view of STEP files over 20 MB** are off by default
  and need more: [what each takes](#previews-of-office-files-and-large-models). A 4 GB server runs
  both only with the swap above; with many users or many large models take the comfortable one.
- The images need several GB; updates keep the old ones until you remove them
  (`docker image prune`).
- For HTTPS: a domain name pointing at the server, ports 80 and 443 open.

## 2. Install on a fresh server

**With one command.** On a fresh Ubuntu or Debian server, as a user with `sudo` (or root):

    curl -fsSL https://edablo.com/install.sh | sh

In this order it:

1. checks the server: x86-64, at least 4 GB of RAM, at least 10 GB free for Docker's data
   (below that it stops and says why; `EDABLO_SKIP_CHECKS=1` goes on anyway);
2. installs Docker Engine and the Compose plugin from Docker's own apt repository when the
   server has none, after asking (`EDABLO_INSTALL_PACKAGES=1` answers yes in advance, `0`
   no). On other systems install Docker first (2.1 below). With less than 6 GB of RAM and less
   than 2 GB of swap it then offers to add a 2 GB swap file, `/swapfile`, that stays after a
   restart (Enter = yes; `EDABLO_SWAP=1` answers yes in advance, `0` no). A swap or a
   `/swapfile` you already have is never changed. If the file cannot be made, it removes what
   it made, says so and goes on. Without a terminal and without `EDABLO_SWAP=1` it only prints
   the commands. It works with `sudo` and puts nobody into the group `docker`
   (2.1 below says why);
3. downloads the release image, prints its digest, checks its signature when `cosign` is on the
   server ([Check what you install](#check-what-you-install)), and takes the files of this folder
   out of it into `~/edablo`;
4. asks for your e-mail, a password (typed twice; any characters, spaces at the ends count too), a domain for HTTPS (or none for now), your
   organisation and language (names such as O'Brien are fine), and runs `init-env.sh`, which generates every secret.
   Your password is not written down: `.env` gets only its hash, so nothing readable stays behind when you
   stop the script (Ctrl+C) or it fails. With a
   domain it checks that ports 80 and 443 are free and whether the domain already points at
   the server;
5. starts everything, waits for `installation ready` (the first time usually about 6 minutes
   on 4 GB of RAM and 2 cores, longer on a slower server), removes the hash of your password from `.env` and
   from the running panel (it is needed only to create the account), then checks that every service runs,
   that the panel answers `/api/health` and, with a domain, that HTTPS answers with a valid
   certificate (if the domain does not point here yet, it says so and Caddy keeps trying);
6. prints the address, how to sign in and how to get back in if the password does not work
   (the `admin-link` command of section 3).

It prints no secret and sends nothing anywhere: it downloads Docker images, and Docker's
packages when it installs Docker. Run again, it only starts and checks an installation that
already has a `.env`; a start password that an older version left there in clear text is removed.
With `EDABLO_NO_START=1` the hash stays in `.env` until you start; delete the line
`EDABLO_ADMIN_PASSWORD_HASH` once you can sign in. The questions can be answered in advance; the head of the script lists
the names. They go in front of `sh`, not of `curl`:

    curl -fsSL https://edablo.com/install.sh | EDABLO_ADMIN_EMAIL=you@example.com EDABLO_DOMAIN=panel.example.com sh

Everything is then in `~/edablo`: go there (`cd ~/edablo`) for every command in the sections
below. Skip 2.1 to 2.4, which do the same by hand, and sign in as section 3 says.

**2.1 Docker** (Ubuntu / Debian; see docs.docker.com for others):

    curl -fsSL https://get.docker.com | sudo sh

Docker belongs to root, so every `docker` command in this guide starts with `sudo`. Leave it out
when you are root or use Docker Desktop. The scripts of this folder (`./backup.sh`, `./restore.sh`,
`./recovery.sh`, `./routes.sh`) need no `sudo` in front: when your user may not use Docker, they ask
for your password once and go on as root, and the files they make still belong to the owner of the
folder. (Files of version 1.1.0 or older do not do that yet: type `sudo ./backup.sh`.)

**Docker without `sudo`** is possible, but we do not recommend it:

    sudo usermod -aG docker $USER        # then sign out and in again

Whoever is in the group `docker` has full control of the server. To leave the group again:
`sudo gpasswd -d $USER docker`, then sign out and in. If you had switched on the nightly backup
as a member of the group, run `./backup.sh --nightly 03:00` once more after that.

**2.2 Get the installation files.** They are the folder `selfhosted` of this repository.
Download the repository to the server with `git clone` (or the green **Code** button →
*Download ZIP*; Ubuntu needs `sudo apt install unzip` to open it), then:

    git clone https://github.com/edablo/edablo.git
    cd edablo/selfhosted

All commands below are run in this `selfhosted` folder.

**2.3 Settings.**

    ./init-env.sh      # asks "one company or many?", creates .env, generates the secrets
    nano .env

Press Enter at the question for one company; [section 9](#9-one-company-or-many) explains
the other answer. Without a terminal the script does not ask: `EDABLO_MODE=multi ./init-env.sh`.

Fill in at least:

| Variable | What |
|---|---|
| `EDABLO_ADMIN_EMAIL` | the e-mail you will sign in with |
| `EDABLO_ADMIN_PASSWORD` | at least 8 characters; empty = a one-time link in the log instead (nothing to clean up afterwards). By hand, put a value with spaces, `$` or `#` in 'single quotes' |
| `EDABLO_PUBLIC_URL` | the address people will open, e.g. `https://panel.example.com` |
| `EDABLO_TENANT_NAME`, `EDABLO_LANGUAGE` | your organisation; `en`, `pl`, `de`, `es` or `it` |

For HTTPS also set `COMPOSE_PROFILES=pdf,https` and `EDABLO_DOMAIN` (section 4).

`.env` holds your secrets. Keep it private; never delete or regenerate
`BASEROW_TOKEN_KEY` of a running installation.

**2.4 The image.** Docker downloads it by itself at the first start; its name is
`EDABLO_IMAGE` in `.env`. Released images are public and need no sign-in. They exist from
release 1.0.0 on (see the **Releases** of this repository). Before that, or to run your own
changes, build the image in the root of the repository (the folder above `selfhosted`; about
5 minutes on a server with 2 cores and 4 GB of RAM):

    sudo docker build -t edablo:local .

and set `EDABLO_IMAGE=edablo` and `EDABLO_VERSION=local` in `.env`. The profile `cad`
([large 3D models](#previews-of-office-files-and-large-models)) has an image of its own; build it
in the same folder, only when you use that profile:

    sudo docker build -f selfhosted/cad/Dockerfile -t edablo:local-cad .

### Check what you install

Optional. With explanations: [Check what you install](../docs/manual/en/check-what-you-install.md).

- **Read the script first:** `curl -fsSL https://edablo.com/install.sh -o install.sh`, read it, then
  `sh install.sh`. The same file is in the repository: `site/install.sh`.
- **Signature.** From 1.2.0 on the release workflow of the public repository signs both images
  (GitHub build provenance; nobody keeps a key). The installer checks it when `cosign` 3 or newer is
  on the server and stops on a wrong or missing signature before anything out of the image runs;
  without `cosign` it says in one line that it did not check. `EDABLO_VERIFY=1` always checks
  (without `cosign` it uses cosign's Docker image), `EDABLO_VERIFY=0` never.
- **By hand,** with Docker only: the command is in the chapter above.
- **One exact image.** The text of each release names the digests. `EDABLO_VERSION=sha256:... sh
  install.sh` installs that image and no other, and writes `EDABLO_VERSION=1.2.0@sha256:...` into
  `.env`. The converter of the profile `cad` is a second image: `EDABLO_CAD_IMAGE` in `.env`.
- **`EDABLO_NO_START=1`** does not start edablo, but everything before that happens: missing packages
  (Docker too) are installed, swap is offered, the image is downloaded and `.env` is written.

## 3. First start and first sign-in

    sudo docker compose up -d
    sudo docker compose logs -f panel

The first start usually takes about 6 minutes on a server with 4 GB of RAM and 2 cores,
longer on a slower one (Baserow prepares an empty database). It is done
when the log says `installation ready`; press Ctrl+C to leave the log.

Open `EDABLO_PUBLIC_URL` and sign in with the admin e-mail and password. If you left the
password empty, the log shows a one-time link to set it. To get a new link later, also
when the password you chose does not work:

    sudo docker compose exec panel edablo admin-link

Sign-in works over **HTTPS**, or on `http://localhost` only: browsers refuse the session
cookie over plain HTTP from another computer. To try it before the domain is ready, open
a tunnel from your computer, `ssh -L 8080:localhost:8080 you@your-server`, and browse to
`http://localhost:8080`.

The password in `.env` is used only to create the account (the installer never writes it
there). Installed by hand: change it in the panel, turn on two-factor
authentication, then clear the line in `.env` and run `sudo docker compose up -d`, so the running
panel forgets it too (the panel's log reminds you at every start while it is there). A backup never contains it.

**The database.** The panel connects to Postgres as its own role `edablo_panel`, which is
**not a superuser**. It reads and writes the records, and creates only its own schemas
(`panel` and the snapshots `snap_*`). It cannot read or run anything on the database
server, change Baserow's tables, other roles or other databases. Baserow keeps the superuser
`baserow` (the Postgres image makes it). The short service `db-setup` creates or updates the
role on every `sudo docker compose up` before the others start, and then ends: `sudo docker compose ps -a`
shows it as `exited (0)`, which is what it should do. The password of the role is made by
`db-setup` once and kept in the volume `db_secret`, so it is not in `.env`. The panel never
receives `PG_PASS`, the superuser's password. To see the role:

    sudo docker compose exec postgres psql -U baserow -d baserow -c "\du edablo_panel"

Invite your team in **Workspace → Users**. Without [e-mail set up](#integrations) copy the
invitation link there and send it yourself.

## 4. HTTPS

**With the included Caddy** (automatic certificate). In `.env`:

    COMPOSE_PROFILES=pdf,https
    EDABLO_DOMAIN=panel.example.com
    EDABLO_PUBLIC_URL=https://panel.example.com

then `sudo docker compose up -d`. The DNS record must already point at this server and ports
80 and 443 must be free. `Caddyfile` in this folder holds the security headers. Without
`EDABLO_DOMAIN` Caddy does not start and its log says so.

**With your own reverse proxy:** leave `https` out of `COMPOSE_PROFILES` and forward to
`127.0.0.1:8080`. It has to pass `Host` and `X-Forwarded-*`, allow uploads of 640 MB, and
not buffer `/api/sse/` (live updates). Tell the panel to believe it, in `.env`:

    EDABLO_TRUSTED_PROXIES=gateway      # a proxy on this server; elsewhere: its address

Without this the panel sees every visitor under the proxy's address, and a few wrong
passwords lock sign-in for everybody for a minute. The MCP server (profile `mcp`) needs no
entry: the panel always believes it for the address of each AI client.

Do not publish Baserow's port: whoever reaches it directly bypasses the panel's permissions.

## 5. AI (optional)

AI features use **your own** Anthropic API key (console.anthropic.com); you pay Anthropic
directly. In `.env`:

    ANTHROPIC_API_KEY=sk-ant-...
    AI_MONTHLY_LIMIT_USD=50

then `sudo docker compose up -d`. The limit is a ceiling on the *estimated* cost of one month
for the whole installation: `50` in a new `.env`; empty or `0` = no ceiling. Set a spending limit in Anthropic's
console as well. Without a key the AI features are off and everything else works.

You can also build a table that learns overnight from the notes your people write, with a script to
copy: [Let AI learn from your data overnight](../docs/manual/en/administration/ai-learning.md).

### Connect your AI (MCP)

Separate from the key above: your own AI assistant (Claude Desktop, claude.ai, Claude Code,
any MCP client) can read and change records, and with a designer token build tables and
pages. It works as one person, with that person's **personal token**; the panel checks
every request against the person's role, so the assistant sees and changes exactly what
the person may. The MCP server is in the image, holds none of the panel's secrets and is
off until you switch it on.

    sudo docker compose exec panel edablo api-token claude-anna anna@example.com

In `.env` add `mcp` to `COMPOSE_PROFILES`, then `sudo docker compose up -d`. Two ways:

- **Recommended:** leave `EDABLO_MCP_TOKEN` empty. Every program sends its own token to
  `https://<your address>/mcp` in the header `Authorization: Bearer edpat_...`; the server
  stores no token and the address is no secret.
- For a program that cannot send a header (claude.ai): set `EDABLO_MCP_TOKEN` together with
  `EDABLO_MCP_SECRET` (`openssl rand -hex 24`; with fewer than 24 characters the server does not
  start). The address `/mcp/<secret>` is then a key to that person's data: anybody who sees it
  in a log or a browser history can use it. The included Caddy keeps it out of its log; in your
  own reverse proxy switch the access log off for `/mcp/`.

With many companies `/mcp` answers on the main address (`EDABLO_DOMAIN`) only.

A token for building, for an owner, with an end date:

    sudo docker compose exec panel edablo designer-token create claude-build
    sudo docker compose exec panel edablo designer-token list
    sudo docker compose exec panel edablo designer-token revoke <id>

Any personal token is also revoked in **Workspace → API access**; the next request with it
gets 401. Step by step, for each program:
[Connect your AI (MCP)](../docs/manual/en/connect-your-ai.md) and
[Designer token](../docs/manual/en/designer-token.md).

## 6. Update

One command, in the installation folder:

    ./update.sh

It shows the installed and the new version with the lines of the CHANGELOG between them and asks
once. Then it makes a backup, checks the signature of the new image, takes the new files of this
folder out of it, starts it and waits until the panel answers. At the end it says which version
runs and where the backup lies. It asks for your `sudo` password when Docker needs it.

- `./update.sh --check` only says whether there is a newer version.
- `./update.sh --yes` asks nothing (for scripts).
- With a fixed number in `EDABLO_VERSION` it says so, asks, and writes the new number into `.env`.
  `./update.sh 1.4.0` takes that version. Nothing else in `.env` is ever changed.
- `./update.sh beta` and `./update.sh stable` change the channel: see "Try a beta" below.
- A `Caddyfile`, compose file or script that you changed is kept beside the new one as
  `<name>.before-update-<date>`; put your changes into the new file. A file of your own, for
  example `docker-compose.override.yml`, is not touched.
- When something fails before the new version starts, nothing has changed. When it fails later,
  the script prints the commands that bring you back. It never restores by itself.
- When `EDABLO_VERSION` is another moving name than `stable`, or the image is your own copy, the old
  image stays on the server as `<version>-before-update`, for that way back. One is kept.

**No `update.sh` in your folder yet** (version 1.3.0 and older): paste this one line. It gets the
script out of the newest image and runs it, with the backup before the new version starts.

    cd ~/edablo && sudo env EDABLO_VERSION=stable docker compose pull panel && sudo env EDABLO_VERSION=stable docker compose run --rm --no-deps -T --entrypoint tar panel -C /app/selfhosted -cf - update.sh env-read.sh | tar -xf - && ./update.sh

Change `~/edablo` when your folder is elsewhere.

**The one-file installation** (`easy/`, also behind Traefik): paste this line in a terminal of the
server, from any folder. It is the same line every time.

    $(command -v sudo) sh -c 's=$(docker run --rm --pull always --entrypoint cat ghcr.io/edablo/edablo:stable /app/selfhosted/env-read.sh /app/selfhosted/easy/update.sh) && sh -c "$s" update.sh "$@"' update.sh

It finds the installation by its containers, checks the signature of the new image (with the checker
of the version you have, from 1.2.0 on), shows what
changes and asks once. Then it makes a backup (database, uploaded files, pages and the two secret
volumes) in `/root/edablo-backups/<date>` (in `~/edablo-backups` when you run it without root),
keeps the three newest, takes the newer compose file and starts it. Variables that your provider's
page gives stay in force; those that were in no file are written into the `.env` beside the compose
file. A compose file that you changed is kept as `<name>.before-update-<date>`. At the end of the
line: `--check` only says whether there is a newer version, `--yes` asks nothing, `1.4.0` names the
version when `EDABLO_VERSION` is a fixed number.

If the new version does not start, the script prints the command that puts that backup back
(`sh <folder>/update.sh --restore <folder>`). It never restores by itself. Copy the backup off the
server and keep it private: it holds the secrets of the installation.

When the compose file is kept where the script cannot reach it (Portainer), it makes the backup and
tells you to press **Redeploy** or **Update** with "pull the newest image" there.

### Try a beta

Before a big version we publish a beta, for example `2.0.0-beta.1`. It is meant for a test
installation, or for people who want to look at the news early. The notice in the panel speaks of
finished versions only, so nobody gets a beta without asking for it.

- **In a folder, from 2.0.0 on:** `./update.sh beta`. It writes `EDABLO_VERSION=beta` into `.env`,
  and from then on `./update.sh` brings the next beta.
- **In a folder, from 1.4.0:** write `EDABLO_VERSION=beta` into `.env`, then run `./update.sh`.
- **The one-file installation:** in the line above write `edablo:beta` in place of `edablo:stable`,
  and put ` beta` at its end.
- **One beta and no other:** write its number, `EDABLO_VERSION=2.0.0-beta.1`.

**Back to the finished versions:** `./update.sh stable`, or the line above with ` stable` at its end.
Do this when the finished version is out: a beta and its finished version carry the same number, so
the panel shows `2.0.0` for both and gives no notice. While the finished version is still older than
your beta, the script refuses, because a database never goes back to an older version. The only way
back then is the backup that the update made.

### By hand

The same steps one by one:

1. Read `CHANGELOG.md` of the new version:

       sudo docker compose pull
       sudo docker compose run --rm --no-deps --entrypoint cat panel CHANGELOG.md

2. Back up (section 7): `./backup.sh`. With the files of version 1.1.0 or older, and a user who is
   not in the group `docker`: `sudo ./backup.sh`
3. If the CHANGELOG says that the files of this folder changed, unpack them (the `tar`
   command below).
4. Start the new version: `sudo docker compose up -d`. To check its signature first (from 1.2.0 on):
   `./verify.sh && sudo docker compose up -d`; on a wrong or missing signature it is not started
5. Watch it: `sudo docker compose logs -f panel` until `installation ready`.
6. Only when you come from 1.1.0 or older and have a nightly backup: look at the end of
   `backups/backup.log`. `Backup written` = it works, nothing to do. `permission denied` or
   `a terminal is required` = it never ran: it was switched on without `sudo` by a user who is not in
   the group `docker`, and an update alone does not repair it. Switch it on once more, with your hour:

       cd ~/edablo
       ./backup.sh --nightly 03:00

   It asks for your `sudo` password and offers to encrypt the backups. Look into the log again a
   day later.

With an image you built yourself (2.4) there is nothing to pull, and `sudo docker compose pull`
ends with `pull access denied`. Instead of step 1 run `git pull` and `sudo docker build -t
edablo:local .` in the root of the repository; it also brings the new files of this folder.
With the profile `cad` build its image again too (2.4). Building next to a running installation
left 0.2 GB free on a 4 GB server without swap: add the swap first (section 1).

Database migrations run by themselves at start. If one fails, the panel does not start and
the last lines of its log say why. To go back: put the previous number in `EDABLO_VERSION`
in `.env`, unpack the files of that version (the `tar` command below, after
`sudo docker compose pull`), and restore the backup made before the update (a migrated
database is not usable by an older version).

When a release changes the files of this folder (the CHANGELOG says so), unpack them
again. They also travel inside the image, so after `sudo docker compose pull`, in this folder:

    sudo docker compose run --rm --no-deps -T --entrypoint tar panel \
      -C /app/selfhosted -cf - . | tar -xf -

It never touches `.env` or your backups; it does overwrite a `Caddyfile` or compose file
you edited. New settings are described in `.env.example`.

**An installation from before the panel had its own database role** (before 1.0.0) needs
the new files of this folder: unpack them as above, then `sudo docker compose up -d`. The service
`db-setup` creates the role `edablo_panel` and hands the panel's own schemas over to it
(`sudo docker compose logs db-setup` says how many objects); the panel then connects as that role.
Nothing in `.env` changes. An image older than this cannot run with the new files.

**The image and the files of this folder travel separately**, so one can be newer than
the other. Neither case stops the panel:

- New image, old files: everything works as before. Recovery cannot be switched on,
  because `./recovery.sh` and its service are in the new files; if `EDABLO_RECOVERY` was
  written into `.env` by hand, the Recovery screen says that the service is not running
  and that the files have to be unpacked.
- New files, old image: everything works as before. `./recovery.sh nightly` (or `minute`)
  says that the image has no Recovery yet and changes nothing.

The panel shows the owner a notice when a newer release exists (`EDABLO_UPDATE_CHECK=off`
turns it off). Nothing updates by itself.

## 7. Backup and restore

An installation is four things: the database (volume `postgres_data`), uploaded files
(`baserow_data`), pages and settings (`panel_data`) and `.env`. A backup without any one
of them is incomplete. The volume `db_secret` (the panel's database password) is not backed
up: `db-setup` makes a new one when it is missing and sets the role to it.

### Back up

    ./backup.sh                      # into backups/<date>-<time>/
    ./backup.sh /mnt/disk/monday     # or into a folder you name
    ./backup.sh --nightly 03:00      # every night by itself, the 14 newest stay
    ./backup.sh --new-key key.txt    # encrypt every backup from now on

The panel is unavailable while the copy is taken and until Baserow has started again
(together usually a few minutes; about 3 on a small server), also when the backup fails.
The folder contains `db.dump` (`pg_dump`, custom format), `baserow_data.tar.gz`,
`panel_data.tar.gz`, `env`, `image` (the version that made it) and `SHA256SUMS`.

The copy is written into a hidden folder next to the target (`.<name>.partial`) and is
renamed only when every part is complete and checked (the whole database copy is read back
once). A backup that fails, for example on a full disk, is removed, and the script prints
`THE BACKUP FAILED` and ends with an error code. So a folder with a date as its name is
always a whole backup. The same happens when you stop the script or lose the SSH connection.
Only a backup killed outright (`kill -9`, a power cut) can leave a `.partial` folder; a backup
made more than 12 hours later removes it, and `sudo docker compose up -d` starts the services again.

**Encrypt them.** A backup contains your secrets and all your data. The first backup you make at a
terminal, and `--nightly`, offer to encrypt while there is no key: press Enter, copy the key that is
shown to a safe place outside this server (a password manager), and type its last 6 characters from
your copy. Only then is it used. To open a backup you need just that line in a text file. If you stop
or type it wrong three times, the key is removed and nothing changes. `n` makes backups without
encryption. Scripts and `cron` are never asked (in a script with a terminal, add `</dev/null`).

To make a key without the questions: `./backup.sh --new-key
edablo-backup-key.txt` makes a key pair: the public key goes into `.env` as
`EDABLO_BACKUP_KEY`, the private one into the file you named. **Move that file off this
server**, to two safe places: without it nobody can open the backups, and next to them it
protects nothing. From then on every part is encrypted before it reaches the disk
(`db.dump.age`, `env.age` and so on), in the open format of the program
[age](https://age-encryption.org). You can also open a part without us:
`age -d -i edablo-backup-key.txt -o db.dump db.dump.age`. The server cannot read an encrypted
copy back to check it, so test a restore now and then. To stop encrypting, delete the line
from `.env`.

**Every night.** Run `./backup.sh --nightly 03:00`. It adds one line to the `crontab` of root, or
to yours when your user may use Docker without `sudo`. Root then runs the files of this folder
every night, so let nobody else change them. Run it again to change the hour, or with `off` to stop. The 14
newest backups in `backups/` stay (`--nightly 03:00 --keep 30` for another number; a wrong hour, such
as `3:00`, is refused and leaves the backup you had), and only
folders named by the script are ever deleted. What happened is in `backups/backup.log`: look
there a day later, and now and then after that.

**Copy the backups to another machine.** The script does not do it, and a copy on the same
server is lost together with it.

Only one `backup.sh` or `restore.sh` works in an installation at a time: a second one says so and
changes nothing. The next nightly backup runs as usual.

### Restore

    ./restore.sh backups/20270101-030000
    ./restore.sh --key edablo-backup-key.txt backups/20270101-030000     # an encrypted one

It asks you to type `restore`, then **replaces everything** the installation holds with the
backup, including `.env`. Nothing is deleted on the way:

1. **Check.** Every file and its checksum, the database copy (`pg_restore --list`) and the
   Postgres version it came from against this server's, and every name inside the file archives
   (nothing may land outside its volume). A backup that fails a check changes
   nothing, and the installation keeps running.
2. **Unpack next to the data in use.** The database into a second database, the files into a
   folder inside each volume. If this fails (a damaged copy, a full disk), the unpacked copy is
   removed and the installation starts again with its old data. The message says so.
3. **Switch.** Database, files, `.env` (the previous one becomes `.env.before-restore`, readable
   only by you) and the database password. If a step fails, the steps already taken are
   turned back and the old installation starts. If even that fails, nothing has been
   deleted and the message says where everything is.

`EDABLO_VERSION`, every image (`EDABLO_IMAGE`, `BASEROW_IMAGE`, `POSTGRES_IMAGE` and the
other `*_IMAGE` settings) and Compose's own settings (`COMPOSE_FILE`, `COMPOSE_PROJECT_NAME`;
not `COMPOSE_PROFILES`) stay the ones of the installation, because they belong to the files of
this folder; the restore says so when the backup had something else. The settings in a backup
have to be one `NAME=value` per line. The
database of an older backup is brought up to date by the migrations at start. Before it
loads the database, the restore runs `db-setup`, so that the panel's role exists (the copy
names it as the owner of the panel's tables); at the start afterwards `db-setup` gives the
role its rights in the restored database.

The data the restore replaced stays on the server, out of the way, until you decide:

    ./restore.sh --undo      # put it back (what was entered since the restore is lost)
    ./restore.sh --forget    # delete it and free the space

It takes as much space as the installation did, and a next restore asks you to choose first.
A restore therefore needs free space for a second copy of the database and the files.

**On a new server:** do 2.1 and 2.2, copy the backup folder over, then run `./restore.sh
<folder>` straight away (no `init-env.sh`), with `--key` when it is encrypted. There the
backup's `.env` is used, version and images included (of Compose's own settings only
`COMPOSE_PROFILES` and `COMPOSE_PROJECT_NAME`): the script shows the images the backup names
and asks before anything of them runs. On a server with an installation, the image installed
there opens an encrypted backup. Use the same or a newer edablo version and the
same `BASEROW_IMAGE`; if that is the patched image, build it first (section 8).

Test a restore on a spare machine now and then: a backup is only as good as the last time
you restored it.

`restore.sh` replaces everything except `/data/backups`, the database copies described next.

### Restore the database copy taken before a switch

Before the panel switches from one company to many ([section 9](#9-one-company-or-many)) it
copies the whole database (`pg_dump`, custom format) to the volume `panel_data`, as
`/data/backups/before-many-companies-<date>-<time>.dump`. The panel never overwrites or
deletes these files. The copy holds the database only: **not** uploaded files, pages or
`.env`.

To put the database back as it was before the switch, run this in the installation folder.
Everything entered in the database since the copy was taken is lost.

1. Find the file, and take it out of the volume:

       sudo docker compose run --rm --no-deps -T --entrypoint ls panel -l /data/backups
       sudo docker compose run --rm --no-deps -T --entrypoint cat panel \
         /data/backups/before-many-companies-20270101-030000.dump > before.dump

2. Keep what you have now: `./backup.sh`.
3. If `.env` says `EDABLO_MODE=multi`, change it to `single`; otherwise the next start
   switches again.
4. Replace the database:

       sudo docker compose stop panel jobs baserow
       sudo docker compose exec -T postgres dropdb -U baserow --force --if-exists baserow
       sudo docker compose exec -T postgres createdb -U baserow -O baserow baserow
       sudo docker compose exec -T postgres pg_restore -U baserow -d baserow --exit-on-error < before.dump
       sudo docker compose up -d

5. Wait for `installation ready` in `sudo docker compose logs -f panel`, then sign in at the
   address you used before the switch.

`before.dump` holds all your data and the password hashes: delete it, or store it as you
store backups.

**On another server** the database copy needs the `.env` of this installation (copy it
there before the first `sudo docker compose up -d`, instead of running `init-env.sh`), then do
steps 4 and 5. Uploaded files and pages do not come with it; to move a whole installation
use `./backup.sh` and `./restore.sh`.

## 8. Options

### Integrations

Outside services are optional and set in `.env`; without a key the feature hides or says
it is not configured. The owner sees the state of each one, tests it and copies the
addresses for n8n in **Workspace → Integrations**. Step by step, with examples:
[the Integrations chapter](../docs/manual/en/administration/integrations.md).

| Service | Settings in `.env` | Without them |
|---|---|---|
| Satellite maps (Esri or Google) | `ESRI_MAP_API_KEY` or `GOOGLE_MAP_TILES_API_KEY` | OpenStreetMap only |
| Address search | `GEO_PROVIDER`, `GEO_API_KEY` or your own `NOMINATIM_URL` | the free public server |
| Driving routes | [`./routes.sh`](#your-own-route-server), or your own `OSRM_URL` | the public demo server, only for trying out |
| AI | `ANTHROPIC_API_KEY` (section 5) | AI is off |
| Your own AI assistant (MCP) | profile `mcp`, `EDABLO_MCP_TOKEN`, `EDABLO_MCP_SECRET` ([section 5](#connect-your-ai-mcp)) | no assistant can connect |
| E-mail: your SMTP server, or a webhook you run | `EDABLO_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM`; or `EDABLO_MAIL_WEBHOOK_URL` | you send invitation links yourself |
| n8n and webhook buttons | `N8N_WEBHOOK_HOSTS`, `N8N_WEBHOOK_SECRET` | such buttons are refused |
| Another program starts an automation | nothing: the HTTP trigger has an address on the panel, `/api/webhooks/<secret>/` ([manual](../docs/manual/en/automations/triggers.md#http-trigger)) | - |
| Telegram security alerts | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_REPORT_CHAT_ID` | no alerts |
| Previews of Office files, large 3D models | profiles `office`, `cad` ([below](#previews-of-office-files-and-large-models)) | these files are downloaded |
| Error tracking (GlitchTip, Sentry) | `GLITCHTIP_BACKEND_DSN` | errors only in the log |

**E-mail** needs no other program: enter your mail server in `.env`, run
`sudo docker compose up -d` and press **Send test email** in Workspace → Integrations.

    EDABLO_SMTP_HOST=smtp.example.com
    EDABLO_SMTP_PORT=587
    EDABLO_SMTP_USER=panel@example.com
    EDABLO_SMTP_PASSWORD='the password'
    EDABLO_SMTP_FROM=edablo <panel@example.com>

Gmail and Microsoft 365 are described in
[the chapter](../docs/manual/en/administration/integrations.md#e-mail). A webhook
(`EDABLO_MAIL_WEBHOOK_URL`) is the other way; it receives JSON
`{recipient, subject, html, text}`, and SMTP wins when both are set. Webhook buttons and
table webhooks need a public `https` address; table webhooks cannot point at a private
network. A token for another program, shown once:

    sudo docker compose exec panel edablo api-token n8n

**What leaves your server.** With no settings at all the panel still uses these public
servers. They are free, limit how much you may ask and promise nothing:

| Service | What is sent | To keep it inside |
|---|---|---|
| Map pictures (`tile.openstreetmap.org`) | the piece of the map somebody looks at, from their browser | |
| Address search (Nominatim, Photon) | the address somebody types | a key or your own server, and `PHOTON_URL=off` ([chapter](../docs/manual/en/administration/integrations.md#address-search)) |
| Driving routes (`router.project-osrm.org`) | the coordinates of the start and of every stop | [your own route server](#your-own-route-server) |
| Update notice (`ghcr.io`) | nothing about you | `EDABLO_UPDATE_CHECK=off` |

Satellite maps, when you set a key, ask Esri or Google for the pictures from your server;
without a key the map shows OpenStreetMap only and the satellite switch is hidden;
[how to get the key, step by step](../docs/manual/en/administration/integrations.md#satellite-maps).

### Your own route server

The public demo server for driving routes is meant for **trying out only**: it limits use and
may stop at any time. For daily work switch on the included one (OSRM, free software). It
answers from a road map of the area you choose, made from OpenStreetMap data.

    ./routes.sh list poland                      # areas you can choose
    ./routes.sh check europe/poland/opolskie     # does it fit here? Builds nothing
    ./routes.sh build europe/poland/opolskie     # download, build, test, switch on

Name several areas to join them into one map, for example regions on both sides of a border.
The script fills in `OSRM_URL` and adds `routes` to `COMPOSE_PROFILES` in `.env`. Run the same
`build` again every few months to refresh the roads; the old map works until the new one has
passed a test. `./routes.sh off` goes back to the demo server.

A run with a stop outside your area is planned by straight lines, and the page says so. The
map is kept in the folder `osrm-data`. It is not part of a backup: after a restore on a new
server build it again.

**Building needs far more memory than running.** The script refuses to start when the
estimate is more than half of the free memory, when swap is more than half full, or when the
disk is too small. The build cannot take more than its limit, and if the server still runs
short, it is stopped before anything else.

#### What it needs

Measured in December 2026 with the included OSRM, car profile, on a server with 2 processors:

| Area | Download | Memory while building (peak) | Map on disk | Disk while building | Time without the download |
|---|---|---|---|---|---|
| Bremen | 22 MB | 0.25 GB | 35 MB | 45 MB | under 1 min |
| Luxembourg | 49 MB | 0.3 GB | 55 MB | | under 1 min |
| Lubuskie (a Polish voivodeship) | 64 MB | 0.45 GB | 100 MB | | 1 min |
| Berlin | 101 MB | 0.6 GB | 160 MB | 200 MB | 1-2 min |
| Małopolskie | 205 MB | 1.3 GB | 405 MB | | 2-3 min |
| Brandenburg | 299 MB | 1.6 GB | 480 MB | 610 MB | 2-5 min |
| Switzerland | 554 MB | 3.5 GB | 1.0 GB | 1.3 GB | 10 min |
| Austria | 818 MB | 4.8 GB | 1.5 GB | 1.9 GB | 11 min |
| **Poland** (estimate, not measured) | 2.1 GB | 11-14 GB | 3.5-4.5 GB | 4.5-5.5 GB | 15-40 min |
| **Germany** (estimate, not measured) | 4.9 GB | 24-32 GB | 8-10 GB | 10-12 GB | 40-90 min |

The download comes on top: the free mirror often gives less than 1 MB a second, so count
20 minutes for Austria and an hour or more for Poland.

**Running** takes very little: under 50 MB of memory of its own. The map is read from disk;
free memory, up to about the size of the download, makes it faster but is not required.

Which server for which area, when the panel runs on it too and the script keeps its safe
limit (half of the free memory):

| Server | Largest download it builds | For example |
|---|---|---|
| 4 GB | none safely | build elsewhere |
| 8 GB | about 250 MB | one or two regions |
| 16 GB | about 800 MB | Switzerland, a few large regions |
| 32 GB | about 1.9 GB | the Netherlands, Spain |

For a larger country build the map on another machine: 24 GB of memory for Poland, 48 GB for
Germany. Any of the servers above can then run it.

#### Build it on another machine

Any Linux computer with Docker and enough memory will do, also one rented for an hour. Copy
this folder there (no `.env` needed) and run:

    ./routes.sh build --only --memory 22000 europe/poland
    ./routes.sh export map.tar

`--memory` is in MB: how much the build may use on a machine that does nothing else. Copy
`map.tar` to your server, into this folder, and run:

    ./routes.sh import map.tar

Both folders must be of the same edablo release: a map works only with the version of OSRM
that built it.

### Recovery in the panel

Somebody deleted or overwrote rows and you want only those back, not yesterday's whole
database. Snapshots (Workspace > Snapshots) do that for a moment you saved yourself.
Recovery does it for every night, without anybody having to remember: the owner opens a
night in Workspace > Recovery, sees which rows were lost or changed since, and brings back
the ones they pick. Every bring-back has an Undo.

It is **off** by default: no menu entry, nothing runs, nothing is stored. Switch it on in
the installation folder:

    ./recovery.sh nightly      # on: a copy now, then one every night
    ./recovery.sh minute       # on: every night, and any minute of the last 3 days
    ./recovery.sh              # what it holds and how much disk is free
    ./recovery.sh now          # one more copy now, e.g. before a large import
    ./recovery.sh off          # off; add --delete to remove the copies too

You can go from one level to another at any time. None of them restarts the database.
The one-file installation (`easy/`) has no Recovery in the panel: it has no folder with
`./recovery.sh`. Use the full package for it.

| Level | What the owner can go back to | What it costs | Switch |
|---|---|---|---|
| `off` (default) | nothing; the screen is not in the menu | nothing runs, nothing is stored | `./recovery.sh off` |
| `nightly` | the last 7 nights | one more service (up to 1 GB of memory); a compressed copy of the database per night | `./recovery.sh nightly` |
| `minute` | the last 7 nights, and any second of the last 3 days | the same, plus a base copy per day, the record of every change, and 1 GB that the database keeps of its last changes | `./recovery.sh minute` |

At every level Recovery brings back **rows** of tables. It does not bring back pages,
users, roles, settings or uploaded files: for those, and for a lost server, there is
`./backup.sh` and `./restore.sh` (section 7).

After `./recovery.sh off` the database role of the service stays, without the right to
log in, and so does its password file; snapshots made before a bring-back stay in
Workspace > Snapshots until the owner deletes them. `off --delete` removes the copies.

What it costs, so that you can choose by the size of your server:

- **One more service**, `recovery`, limited to 1 GB of memory (`RECOVERY_MEMORY`).
  It reaches the database and nothing else, as a database role that is not a superuser.
  The panel gets no new right for this and no access to Docker.
- **Disk for the copies.** One night is a compressed copy of the database, usually a tenth
  to a third of its size. Seven nights stay (`EDABLO_RECOVERY_KEEP`). The copy is made at
  02:30 UTC (`EDABLO_RECOVERY_AT`) and stops nothing.
- **Disk while a night is open.** Opening loads the night into a throwaway database and
  copies the company's tables next to the live ones, so for a while it needs free disk of
  about twice the database plus 1 GB. The panel says so and refuses to open when there is
  less; it also refuses when the server has under 300 MB of memory available. The
  throwaway is removed as soon as the night is open, the opened night after 24 hours or
  when the owner discards it.

The Recovery screen shows the level, how much the copies take and how much is free. When
a nightly copy could not be made (a full disk), it says that too, and the older nights stay.

#### Level `minute`

`./recovery.sh nightly` gives one moment a day. With `./recovery.sh minute` the owner
chooses any second of the last 3 days (`EDABLO_RECOVERY_DAYS`), for example one minute
before a wrong import. The command says how much disk it needs on your server and asks
before it switches on; `--yes` answers for a script.

How it works, and why the database cannot stop because of it:

- The `recovery` service follows the database like a second reader and writes every
  change into its own volume as it happens. Every night it takes one full copy (a base
  copy, compressed, about half the size of the database). A minute is rebuilt from the
  last base copy before it plus the changes up to it, in a throwaway database inside the
  `recovery` service: limited memory, no network, never the live database.
- The database does **not** wait for the recorder and keeps **nothing** for it beyond a
  fixed 1 GB of its last changes (`wal_keep_size`, set by `db-setup` without a restart
  and taken back when you leave the level). No archive command, no replication slot. When
  the recorder is down, slow or its disk is full, the database works on as before.
- When the recorder was away for longer than that 1 GB of changes covers, there is a gap.
  It then starts anew with a fresh base copy, and the minutes before the gap can no longer
  be opened. The nights are not touched by this.

Disk, on top of the nights:

| What | How much |
|---|---|
| base copies | about half the database, times (days + 1) |
| the changes | small while people edit rows; about the size of the data for every large import, for every bring-back with its Undo, and for every backup that is opened |
| in the database volume | up to 1 GB more, fixed |
| while a minute is open | about twice the database plus 1 GB, for a while |

Measured on a small server with a database of 1.1 GB (a million rows): the first base
copy took 30 seconds and 547 MB, opening a minute took 88 seconds, the `recovery` service
used under 60 MB of memory besides its throwaway database, and the live database was not
restarted.

When less than 1 GB of disk is free, the service first drops the oldest base copy with its
changes (fewer days), then stops recording. The Recovery screen and `./recovery.sh` then
say "The record of changes stands still" with the reason, and show up to which minute one
can still go back. Free some space and it goes on by itself; nothing has to be restarted.
The same is shown when the folder of the record cannot be written.

`./recovery.sh nightly` goes back to nights only and removes the record of changes and the
base copies; `./recovery.sh off` switches everything off.

With many companies each owner opens a night for their own company only and sees only its
tables. One night is opened at a time on the whole server; the next request waits. The
sizes of the server's disk are shown to the operator only.

**This is not the backup of the server.** The copies lie in the volume `recovery_data`,
on the same disk as the database, and Recovery brings back rows only: no uploaded files,
no pages, no users, no settings. Those come back with `./backup.sh` and `./restore.sh`
(section 7). Keep making `./backup.sh` and send that folder elsewhere.

### Previews of Office files and large models

Two optional services. A new installation runs without them: Office files show an icon and
are downloaded, STEP files up to 20 MB open in the browser and larger ones are downloaded.

| Profile | What it adds | Disk | Memory |
|---|---|---|---|
| `office` | Word, Excel, PowerPoint, OpenDocument and RTF files open in the panel as PDF, with a small picture in tables and cards | none when `pdf` is on, else 1.7 GB | up to 1 GB |
| `cad` | STEP files from 20 to 600 MB open in 3D, with measuring | about 1.4 GB, plus up to 5 GB for the models | up to 2 GB while it converts |

To switch them on, add the names to `COMPOSE_PROFILES` in `.env`, keep what is there, and start:

    COMPOSE_PROFILES=pdf,office,cad
    sudo docker compose up -d

**Workspace → Integrations** shows both and tests them. Models prepared earlier open also after
`cad` is switched off. To switch one off, take its name out and run:

    sudo docker compose --profile office rm -sf office office-gate      # or
    sudo docker compose --profile cad rm -sf cad cad-gate
    sudo docker compose up -d

- **Large models** are converted one at a time, once each; the next person gets the model at
  once. Memory depends on the model: a file of 76 MB took 1 GB and one and a half minutes, one of
  315 MB took 4 GB and six minutes. The ceiling is 2 GB. For larger models raise it, on a server that has the memory:
  `CAD_MEMORY=5g`. A model that needs more than the ceiling ends with a message; the
  service, the panel and the other models go on.
- **On a 4 GB server** with 2 GB of swap and 2 Baserow workers, both profiles and `pdf` on: a STEP
  file of 60 MB was ready in one and a half minutes while people exported PDFs and opened Office
  files, and nothing slowed down. One of 137 MB reached the 2 GB ceiling and ended with the message;
  the rest went on. The same work without swap froze the server until it was restarted.
- The finished models may take 5 GB of disk (`CAD_CACHE_MAX_MB`). The ones not opened for the
  longest time go first and are made again when needed, so they are not part of a backup.
- `OFFICE_MEMORY` (1 GB) is the ceiling of the Office service.
- **Both open files from other people, so both are locked in.** Neither reaches the internet,
  Postgres, the panel or its data. The converter gets the uploaded file it asks for by name, through
  `cad-gate`, and nothing else of Baserow.
- The image of the converter has the version of the panel with `-cad` added. Another mirror of the
  images (`EDABLO_IMAGE`) needs both. Your own build: see 2.4.

### Other

**Deleted data** can be restored for `BASEROW_TRASH_HOURS` (default 720 = 30 days).

**Files no record uses.** A file taken out of a record stays on the disk, because undo, the trash,
the history and snapshots can bring it back. This shows how many stored files nothing uses any
more, and their size. This command deletes nothing and shows no file names:

    sudo docker compose exec panel edablo unused-files --record

`--record` notes the day a file was first seen unused. A file counts as unused for good after 12
months, as long as the history is kept. Only the dates show that, so run the command now and then, for
example once a month. If one place cannot be searched, there is no list at all.

To remove the files that are ready, make a backup, then run this at a terminal on the server:

    sudo docker compose run --rm clean-up

It shows the number of files and their size and asks you to type the number back. Anything else
stops it. It removes only files that nothing has used for 12 months and that were uploaded more
than 12 months ago, for all companies of the installation. One kind does not wait that long: a file
that came in through a public link more than a day ago and was never sent with the form. It searches everything again before it
removes anything, so a file somebody used meanwhile stays. Removed files come back only from a
backup. Without dates from `--record` it removes nothing. It does not work when Baserow keeps its
files in S3.

Do not delete files from the volume by hand: all companies share them, and the same file can be
in many records.

**Version.** `EDABLO_VERSION=stable` follows releases: `sudo docker compose pull` brings whatever is
newest that day. `beta` follows the betas (section 6, "Try a beta"). A number such as `1.0.0` stays put until you change it. Once people work in the
installation every day, set the number: an update then happens when you decide, after a backup,
and a restore on a new server gets the same version. A number with the digest behind it
(`1.2.0@sha256:...`) is that exact image; for an update change both together.

**What the services may do.** The services are on separate networks, and each reaches only what
it needs:

| Service | Reaches |
|---|---|
| Postgres | nothing outside; only the panel, `jobs`, `db-setup` and Baserow reach it |
| Baserow | Postgres, and the internet (table webhooks, files added by address) |
| panel, `jobs` | Postgres, Baserow, the internet; the panel also the PDF and Office services |
| MCP server, Caddy, route server | the panel and the internet, not the database or Baserow |
| `clean-up`, only while you run it | Postgres, the uploaded files; the panel's data without changing it |
| Gotenberg (PDF), Office previews | nothing |
| converter of large models | uploaded files, through `cad-gate` |

None of them can gain new rights (`no-new-privileges`); all but Baserow run without root's
special rights except the few named in `docker-compose.yml`. The files of the panel and
of the MCP server are read-only. Memory has ceilings, so that one service cannot take down the
server: 2 GB for the panel (`PANEL_MEMORY`), 1 GB for the PDF service (`PDF_MEMORY`), 1 GB for Office previews (`OFFICE_MEMORY`), 2 GB for the
converter of large models (`CAD_MEMORY`). Postgres and
Baserow have none, because they need what your data needs.

**Versions of the services.** Every image in `docker-compose.yml` names an exact version,
tested with this release: Postgres `17.12`, Baserow `2.4.1`, Gotenberg `8.40.0`, Caddy
`2.11.9`, OSRM `v26.11.0`. A new release moves them when it has been tested; the CHANGELOG
says so. To move one yourself, back up first, then set it in `.env` and restart:

    POSTGRES_IMAGE=postgres:17.13
    sudo docker compose pull && sudo docker compose up -d

Stay within the same major version of Postgres (17.x): a newer major needs a dump and a
restore, not a new image. Set an older one back the same way. `GOTENBERG_IMAGE`,
`CADDY_IMAGE` and `BASEROW_IMAGE` work alike; for OSRM see the route server above.

**PDF printing** (profile `pdf`) runs Gotenberg on a network of its own. The panel reaches it
through the small service `print-gate`, which forwards in that direction only; Gotenberg
reaches neither the panel, nor the database, nor Baserow, nor the internet. Printing
does not need them: the panel puts pictures and fonts into the page before sending it.

**Baserow fixes** (optional: for many linked tables, for many people writing at once, and for
sorted **Join text** rollups). One
command builds Baserow with them on your server:

    sudo docker build -t baserow-edablo:2.4.1-p4 baserow-patch

then set `BASEROW_IMAGE=baserow-edablo:2.4.1-p4` in `.env` and run `sudo docker compose up -d`.
Details and how to go back: [`baserow-patch/README.md`](baserow-patch/README.md).

**Not included:** n8n. Recovery from inside the panel is off until you switch it on
("Recovery in the panel" above).

**Licences** of the software inside the image: `THIRD_PARTY_NOTICES.md`, in the repository
and in the image under `/app`.

## 9. One company or many

An installation works in one of two ways. `./init-env.sh` asks which, and writes the
answer to `.env` as `EDABLO_MODE`.

| | One company (`single`, the default) | Many companies (`multi`) |
|---|---|---|
| Who it is for | one organisation | a group of your own companies, or an IT department serving its own subsidiaries |
| The address you open | the company's workspace | the operator's panel, where you add companies |
| Each company | | its own address `<name>.<your domain>`, its own database, users, pages and files |
| Needs | nothing more | a domain with a wildcard DNS record |

**What the licence allows.** edablo is free software under the GNU AGPL, version 3 or
later ([LICENSE](../LICENSE)). You may use it, change it, share it and host it, also for
outside customers and for money. In return:

- If you **change** edablo and others use your version, also only over a network, you must
  offer them the source code of your version under the same licence.
- Keep the line "Built on edablo by EDAB Automation" in the interface ([NOTICE](../NOTICE)).
- A changed version that you share or host needs its own name and logo
  ([TRADEMARKS.md](../TRADEMARKS.md)).

The licence text decides, not this summary. If the AGPL does not suit you, ask for a
commercial licence: **contact@edablo.com**.

### Install for many companies

1. `./init-env.sh`, answer `2` (or `EDABLO_MODE=multi ./init-env.sh`).
2. In `.env`:

   | Variable | What |
   |---|---|
   | `EDABLO_ADMIN_EMAIL`, `EDABLO_ADMIN_PASSWORD` | who signs in to the operator's panel |
   | `EDABLO_DOMAIN` | the domain companies live under, e.g. `example.com` |
   | `EDABLO_PUBLIC_URL` | the address of the operator's panel, e.g. `https://example.com` |
   | `COMPOSE_PROFILES` | `pdf,https` |
   | `EDABLO_FIRST_CUSTOMER_NAME`, `_SUBDOMAIN`, `_EMAIL` | optional: the first company, made by the first start |

3. DNS: point `example.com` **and** `*.example.com` at the server.
4. `sudo docker compose up -d`, wait for `installation ready`, open `EDABLO_PUBLIC_URL` and sign
   in. You are in the operator's panel.

The included Caddy obtains the certificate of a company's address the first time somebody
opens it, and only for companies that exist. Behind your own reverse proxy, send
`*.example.com` to the panel as well, with the `Host` header unchanged.

**To try it on one computer** leave `EDABLO_DOMAIN` empty and
`EDABLO_PUBLIC_URL=http://localhost:8080`: the operator's panel is at
`http://localhost:8080` and a company named `acme` at `http://acme.localhost:8080`
(browsers resolve `*.localhost` by themselves).

### Add a company

In the operator's panel open **Customers → Add customer**: the company's name, its address
(the part before your domain) and the e-mail of its owner. The panel creates the company's
database and workspace and invites the owner. With [e-mail set up](#integrations) the
invitation is sent; without it, copy the link shown and send it yourself. The owner sets
a password and then invites the company's own users.

The same screen suspends a company (nobody can sign in, data stay) and shows what each
one uses. Plans and limits are optional: a company you add has none unless you set them there (it
holds one database until you raise that number).
A user of one company cannot see another company. You, the operator, do not see their
data from the operator's panel either; **Customers** only shows counts.

AI uses the one `ANTHROPIC_API_KEY` of the installation for all companies, with the one
ceiling `AI_MONTHLY_LIMIT_USD`. Integrations in `.env` are shared the same way.

### Switch from one company to many

An installation that started with one company can become one for many. The company
becomes the first of them and keeps everything: data, users, passwords, pages, files.

1. Set `EDABLO_DOMAIN` (and DNS for `*.<domain>`) if you have not yet, and
   `sudo docker compose up -d`.
2. **Back up: `./backup.sh`**, and copy the backup off the server. There is no switch back
   in the panel; a backup is the way back.
3. Sign in as the owner and open **Settings → About → Installation → Switch to many
   companies**. Type the address name of the company (`acme` gives `acme.example.com`), read
   the two new addresses, tick the box and confirm.

Before anything changes the panel copies the whole database to `/data/backups` and shows
how far it is. It can take a few minutes. If the copy fails (for example, the disk is full),
the screen says why and nothing is switched. That copy does not replace step 2: it holds no
files, pages or `.env`. [How to restore it](#restore-the-database-copy-taken-before-a-switch).

Afterwards:

- the company is at `<its name>.<your domain>`; its users sign in there as before. Tell
  them the new address;
- the address you used so far is the operator's panel. You sign in with the same e-mail
  and password, and you are still the owner of the company at its new address;
- the database copy from before the switch is in `/data/backups` (the screen shows its
  name), and a small list of the installation's own records as they were is in
  `/data/state/installation/`, both in the volume `panel_data`.

The same switch happens at start when you put `EDABLO_MODE=multi` into `.env` of an
installation that has one company (`EDABLO_FIRST_CUSTOMER_SUBDOMAIN` then names its address;
empty keeps the name it has, `main` unless you chose another). The database is copied first here too; if
that fails, the panel does not start and its log says why (set `EDABLO_MODE=single` to go on
with one company). The switch is recorded in the database: setting
`EDABLO_MODE=single` afterwards changes nothing.

## 10. When something is wrong

    sudo docker compose ps
    sudo docker compose logs --tail 100 panel baserow
    sudo docker compose exec panel edablo check     # state of the installation; changes nothing
    sudo docker compose exec panel edablo button-rights   # buttons that let a role change a field locked for it; reads only

- The panel restarts every minute: the last lines of `sudo docker compose logs panel` name the
  setting to fix.
- `installation ready` but sign-in does not stick: you are on plain HTTP (section 3).
- The only owner lost the phone with the two-factor codes and the recovery codes:
  `sudo docker compose exec panel edablo reset-2fa owner@example.com`. The password stays.
- The rule "Require two-factor sign-in" stops people and no owner can switch it off: set
  `EDABLO_TWOFA_RULE=off` in `.env` and run `sudo docker compose up -d`. Remove the line afterwards.
- Slow or killed containers: not enough memory; see section 1.
- `sudo docker compose up -d` stops with `service "db-setup" didn't complete successfully`, or the
  panel's log says `password authentication failed for user "edablo_panel"` or that
  `PG_PASS_FILE` is missing: look at `sudo docker compose logs db-setup`. It needs `PG_PASS` in `.env`
  to be the database's password (it is set once; changing it in `.env` later does not change
  the database). Run `sudo docker compose up -d` again after fixing it.

## 11. Support

Bugs, questions and ideas go to the **GitHub Issues** and **Discussions** of this repository,
[github.com/edablo/edablo](https://github.com/edablo/edablo). Say which version you run, and attach the relevant log
lines; remove passwords, keys and personal data. A security vulnerability goes privately to **security@edablo.com**,
never in a public issue. A commercial licence or a rollout: **contact@edablo.com**.
