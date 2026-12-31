<!-- covers: screen:integrations -->
<!-- settings: pages/IntegrationsPage.jsx -->
# Integrations

Integrations are outside services that edablo can use: satellite maps, address search, routes, AI, e-mail, n8n, Telegram, PDF export, previews of Office files and large 3D models, and error tracking. All of them are optional. This chapter is for the person who runs a [self-hosted](../../../../selfhosted/README.md) installation.

![Integrations screen with the state of each service](../../../screenshots/screen-integrations.png)

Open **Workspace → Integrations**. Only the owner can use it. It cannot be given to a role or to a designer. In an installation for [many companies](companies.md) only the operator sees it, because the keys serve all companies. Each service shows one of these states:

- **Configured**: the settings are there. Press **Test** to make one real call.
- **Public server**: it works with a free public server. The screen says what is sent to it.
- **Incomplete**: something is missing. The screen names the setting.
- **Not configured**: the feature is hidden or says it is not set up. Nothing else is affected.

## How to add a key

1. On the server, open the file `.env` in the installation folder. It is `~/edablo` after the installation with one command, or `selfhosted` in a copy of the repository.
2. Fill in the setting named on the screen.
3. Run `sudo docker compose up -d`.
4. Open **Workspace → Integrations** and press **Test**.

**Installed from one file, in the control panel of your provider?** Then there is no `.env`. Add the setting there as a variable of the project `edablo` and start the project again: [Your own server](../own-server.md).

Keys stay in `.env` or in those variables. The screen never shows them and you cannot type them there. The file `.env.example` describes every setting.

| Service | Cost | Without it |
|---|---|---|
| Satellite maps | Paid by use, with a free monthly allowance | Maps show OpenStreetMap only |
| Address search | Free, or a plan of the provider | Works with the public server |
| Driving routes | Free | Works with the public demo server, which is only for trying out |
| AI | Paid by use | AI features are off |
| E-mail | Depends on your mail service | You copy and send links yourself |
| n8n | Free when you run it yourself | Webhook buttons are refused |
| Telegram alerts | Free | No alerts |
| PDF export | Free, included | No PDF export |
| Office previews | Free, included, needs memory | Office files are downloaded |
| Large 3D models | Free, included, needs memory and disk | STEP files over 20 MB are downloaded |
| Error tracking | Free when you run GlitchTip yourself | Errors are only in the log |

## Satellite maps

Satellite pictures come from Esri or from Google. One key is enough. If both are set, Esri is used.

**Esri World Imagery.** Use this one in Europe. The first 2 million map pictures a month are free. After that the pictures stop until the next month, unless you turn on pay-as-you-go in your Esri account.

1. Make a free account at [ArcGIS Location Platform](https://location.arcgis.com) and sign in.
2. Open **My portal → Content → My content → New item → Developer credentials → API key credentials**. Choose **Public application** and **No item access**. Under the privileges tick **Basemap styles service** and **Static basemap tiles** (the names on **Satellite + labels**). Leave the referrers empty, because the server fetches the pictures.
3. Choose an expiry date, at most one year ahead, and generate the key. Esri shows it only once. Put it in `.env`:

```
ESRI_MAP_API_KEY=your-key
```

Make a new key before the old one expires. When it expires, the **Satellite** switch disappears. A change of the privileges ends the key at once: generate a new one and put it in `.env`.

**Google Map Tiles.** Google gives no satellite pictures to projects made after 8 July 2025 with a billing address in the European Economic Area. Elsewhere:

1. Open the [Google Cloud Console](https://console.cloud.google.com) and create a project.
2. Turn on billing for the project. Google asks for a card, also for use within the free allowance.
3. Open **APIs & Services → Library**, find **Map Tiles API** and press **Enable**.
4. Open **APIs & Services → Credentials** and choose **Create credentials → API key**.
5. Edit the key. Under **API restrictions** choose **Map Tiles API** only. Under **Application restrictions** choose **IP addresses** and enter the public IPv4 address of your server.
6. Put the key in `.env`:

```
GOOGLE_MAP_TILES_API_KEY=your-key
```

The browser never sees the key: the server fetches the pictures. Set a daily quota for the API in the console to limit the cost.

Without a key, or while the service refuses it, the **Satellite** switch is hidden. A map saved with satellite opens as a normal map.

**Daily limit.** All workspaces of a server share 60,000 Esri pictures a day, so that the free monthly allowance lasts. One workspace gets at most 5,000 a day, with Esri and with Google. When a limit is reached, maps and printed routes show the street map until midnight, and the log of the panel says which limit it was.

## Address search

Address search works without any setting. It uses the public server of OpenStreetMap, which answers at most one question a second. Addresses typed by your users are sent to that server, and to a second one (Photon) while somebody is still typing.

**With a key.** Make a free account at [LocationIQ](https://locationiq.com) or [Geoapify](https://www.geoapify.com), then:

```
GEO_PROVIDER=locationiq
GEO_API_KEY=your-key
```

For Geoapify write `geoapify`. If the key is missing, edablo uses the public server and the screen says **Incomplete**.

**With your own server.** Nominatim is free software. Create the file `docker-compose.override.yml` next to `docker-compose.yml`. This example loads Monaco; take the address of your country from [Geofabrik](https://download.geofabrik.de):

```
services:
  nominatim:
    image: mediagis/nominatim:4.5
    restart: unless-stopped
    environment:
      PBF_URL: https://download.geofabrik.de/europe/monaco-latest.osm.pbf
    volumes:
      - nominatim_data:/var/lib/postgresql/16/main
volumes:
  nominatim_data:
```

and in `.env`:

```
NOMINATIM_URL=http://nominatim:8080
PHOTON_URL=off
```

`PHOTON_URL=off` stops the second public server, which is asked while somebody is still typing. It needs much more than a route server: for one country count on tens of gigabytes of disk, 8 GB of memory or more, and hours to days for the first import. For most companies a key of LocationIQ or Geoapify is the better choice.

## Driving routes

The [route map](../widgets/map.md) asks a route server for distances, driving times and the best order of stops. You can use one of two.

| | Public demo server (default) | Your own route server |
|---|---|---|
| Setup | None | One command, some minutes to some hours |
| Meant for | Trying out | Daily work |
| Limits | Slows down or refuses many questions, may stop at any time | None |
| Where the coordinates of your stops go | To router.project-osrm.org | Nowhere: they stay on your server |
| Area | The whole world | The area you choose |

When no route server answers, the map still orders the stops, by straight lines instead of roads, and says so.

### Run your own

The route server OSRM is part of the installation, switched off. It needs a road map of your area, which is built from free OpenStreetMap data. In the installation folder:

1. Find your area: a country, or one or more regions of it.

   ```
   ./routes.sh list poland
   ```

2. See whether your server has enough memory and disk for it. This builds nothing.

   ```
   ./routes.sh check europe/poland/opolskie
   ```

3. Build the map and switch it on.

   ```
   ./routes.sh build europe/poland/opolskie
   ```

4. Open **Workspace → Integrations** and press **Test** next to **Driving routes**.

Several areas become one map, so routes can cross the border between them:

```
./routes.sh build europe/germany/brandenburg europe/poland/lubuskie
```

The script sets `OSRM_URL` in `.env` by itself. It does not start when memory, swap or disk is too short, because building a large map next to a running panel can stop the whole server. Then choose a smaller area, or build the map on a larger computer and copy the result. How much each size of area needs, and how to build it elsewhere: [Your own route server](../../../../selfhosted/README.md#your-own-route-server).

- Choose an area that contains all your stops and the start. A run with a stop outside it is planned by straight lines.
- Roads change. Run the same `build` command again every few months; routes work meanwhile.
- `./routes.sh off` goes back to the public demo server.

If you already have an OSRM server somewhere, only set its address:

```
OSRM_URL=https://osrm.example.com
```

Start it with `--max-table-size 200 --max-trip-size 200`: a run may have 150 stops and OSRM accepts 100 by default.

## AI

1. Open the [Anthropic Console](https://console.anthropic.com), add credit and create an API key.
2. In `.env`:

```
ANTHROPIC_API_KEY=your-key
AI_MONTHLY_LIMIT_USD=50
```

`.env` of a new installation starts with a limit of 50 USD. An installation from one file has no limit until you add the variable. Empty or `0` means no limit. The limit stops AI when the estimated cost of the month reaches it. What people may do with AI is set in [Workspace → AI](ai.md).

## E-mail

edablo mails invitations, password resets and notifications. Set up one of two ways: your mail server (SMTP), or a webhook you run. When both are set, SMTP is used.

In both cases set the address people open. Links in the messages start with it:

```
EDABLO_PUBLIC_URL=https://panel.example.com
```

### Your mail server (SMTP)

1. In `.env`:

   ```
   EDABLO_SMTP_HOST=smtp.example.com
   EDABLO_SMTP_PORT=587
   EDABLO_SMTP_SECURITY=starttls
   EDABLO_SMTP_USER=panel@example.com
   EDABLO_SMTP_PASSWORD='the password'
   EDABLO_SMTP_FROM=edablo <panel@example.com>
   ```

2. Run `sudo docker compose up -d`.
3. Open **Workspace → Integrations** and press **Send test email** next to **Mail (SMTP)**. The message goes to your own address.

| Setting | Meaning |
|---|---|
| `EDABLO_SMTP_HOST` | The mail server. Empty: SMTP is not used. |
| `EDABLO_SMTP_PORT` | Empty: 587, or 465 with `tls`, or 25 with `none`. |
| `EDABLO_SMTP_SECURITY` | `starttls` (port 587), `tls` (port 465) or `none`. `none` is for a relay in your own network and cannot be used with a password. |
| `EDABLO_SMTP_USER`, `EDABLO_SMTP_PASSWORD` | The sign-in. Leave both empty when the server asks for none. |
| `EDABLO_SMTP_FROM` | The sender. Empty: the user name. |

A password with `$` or `#` in it must be in single quotes.

**Gmail or Google Workspace.** Turn on 2-Step Verification, then make an [app password](https://myaccount.google.com/apppasswords) and use it instead of your own password.

```
EDABLO_SMTP_HOST=smtp.gmail.com
EDABLO_SMTP_PORT=587
EDABLO_SMTP_USER=panel@example.com
EDABLO_SMTP_PASSWORD=the-app-password
```

**Microsoft 365.** The mailbox needs **Authenticated SMTP**: in the Microsoft 365 admin centre open the user, then **Mail → Manage email apps**. Microsoft is switching off passwords for SMTP; if the test says the password is refused although it is right, use a webhook instead.

```
EDABLO_SMTP_HOST=smtp.office365.com
EDABLO_SMTP_PORT=587
EDABLO_SMTP_USER=panel@example.com
EDABLO_SMTP_PASSWORD='the password'
```

**Mail of your web hosting.** Take the server name from your hosting's help pages. The user name is usually the whole address.

```
EDABLO_SMTP_HOST=mail.example.com
EDABLO_SMTP_PORT=465
EDABLO_SMTP_SECURITY=tls
EDABLO_SMTP_USER=panel@example.com
EDABLO_SMTP_PASSWORD='the password'
```

So that messages do not land in spam, send from a domain whose SPF and DKIM records allow that server.

### A webhook

edablo hands each message to your webhook and the webhook sends it. An n8n workflow with two nodes is enough:

1. In n8n create a workflow with a **Webhook** node: method **POST**, path `edablo-mail`, **Respond**: *When Last Node Finishes*.
2. Add a **Send Email** node with your mail account. Use these expressions: to `{{ $json.body.recipient }}`, subject `{{ $json.body.subject }}`, HTML `{{ $json.body.html }}`, text `{{ $json.body.text }}`.
3. Activate the workflow and copy its **Production URL** into `.env`:

```
EDABLO_MAIL_WEBHOOK_URL=https://n8n.example.com/webhook/edablo-mail
```

Without e-mail, copy the invitation or password link in [Workspace → Users](users.md) and send it yourself.

## n8n

In the list on the screen this service is called **n8n and webhook buttons**.

Two complete examples with a workflow to download: [Connect n8n](connect-n8n.md) and [Connect Google Calendar](connect-google-calendar.md).

n8n runs workflows. The two programs talk in both directions. You can [run n8n yourself](https://docs.n8n.io/hosting/) for free, on this server or another one.

### From edablo to n8n: a button

1. In `.env` list the host of your n8n and make up a secret (`openssl rand -hex 32`):

   ```
   N8N_WEBHOOK_HOSTS=n8n.example.com
   N8N_WEBHOOK_SECRET=a-long-random-text
   ```

2. In n8n add a **Webhook** node: method **POST**, **Authentication**: *Header Auth*. The header name is shown in **Workspace → Integrations** under **Secret header**; the value is the secret.
3. Copy the **Production URL**. It must start with `https`.
4. In edablo add a [button](../record-card/buttons.md) with the action **Run webhook (n8n)** and paste the address.

On an installation that serves many companies, the operator also says whose buttons may call n8n, because all companies share the secret. `N8N_WEBHOOK_TENANTS=acme, beta:beta-` lets *acme* call every address and *beta* only addresses that start with `/webhook/beta-`. Other companies are refused. With one company there is nothing to set.

**Play test** on the button calls only addresses under `/webhook-test/`.

The workflow receives who pressed what, and on which record:

```
{
  "source": "edablo",
  "label": "Order parts",
  "tableId": 12,
  "tableName": "Orders",
  "rowId": 345,
  "actor": "anna@example.com",
  "role": "office",
  "fields": { "Name": "New order" }
}
```

`fields` holds the values of the record. A few more keys are sent too, such as the time and the page.

To start a workflow whenever data changes, without a button, use a [table webhook](webhooks.md).

### From n8n to edablo: read and write records

The part **Addresses for your n8n workflows** at the end of the Integrations screen shows what to copy into n8n. The addresses appear when the public address of the panel is set on the server.

| Address | What it is for | What it needs |
|---|---|---|
| **Records** | Read and write rows | A [personal token](api-access.md#personal-tokens). The token follows the roles of its person. |
| **Public form links** | Make links to forms | An [automation key](api-access.md#automation-keys) |
| **Secret header** | The name of the header in which edablo sends your secret. Check it in your workflow. | The secret in the settings of the server |


1. On the server make a token. It acts as the owner, or as the person whose e-mail you add at the end:

   ```
   sudo docker compose exec panel edablo api-token n8n
   ```

2. The token is shown once. In n8n create a **Header Auth** credential: name `Authorization`, value `Bearer ` followed by the token.
3. In **Workspace → Integrations** copy the **Records** address into an **HTTP Request** node and choose that credential.

| What | Method and address |
|---|---|
| List of tables | `GET` the Records address |
| Rows of table 12 | `GET` …`/12/data` |
| One row | `GET` …`/12/data/345` |
| Change a row | `PATCH` …`/12/data/345` with `{"Status": "Ordered"}` |
| Add a row | `POST` …`/12/rows` with `{"Name": "New order"}` |

Names in the body are the names of the fields. The token may do what its person may do, and changes appear in the history under that person. Revoke it in [Workspace → API access](api-access.md).

The tokens under **Baserow API token (for n8n)** on that screen are tokens of Baserow itself. In a self-hosted installation Baserow is not reachable from outside, so they work only for programs in the same Docker network, with the host `http://baserow`.

## Telegram alerts

edablo can report many failed sign-ins and new owner rights to a Telegram chat.

1. In Telegram write to [BotFather](https://t.me/BotFather), send `/newbot` and follow it. Copy the token.
2. Write any message to your new bot, or add it to a group and write there.
3. Open `https://api.telegram.org/bot<token>/getUpdates` in a browser and find `"chat":{"id":` in the answer. The number is the chat id. For a group it starts with a minus.
4. In `.env`:

```
TELEGRAM_BOT_TOKEN=your-token
TELEGRAM_REPORT_CHAT_ID=your-chat-id
```

**Test** sends a message to the chat.

## PDF export

The PDF service is part of the installation and is on by default. It is on when `COMPOSE_PROFILES` in `.env` contains `pdf`. It needs about 1.7 GB of disk and 280 MB of memory.

## Office previews

Word, Excel, PowerPoint, OpenDocument and RTF files open in the panel as PDF and show a small picture in tables and cards. The service is part of the installation and is **off** by default.

1. In `.env` add `office` to `COMPOSE_PROFILES` and keep the names that are there, for example `COMPOSE_PROFILES=pdf,https,office`.
2. Run `sudo docker compose up -d`.
3. Press **Test** at **Office previews**.

It needs up to 1 GB of memory. It uses the same program image as PDF export, so with `pdf` switched on it takes no more disk; without it about 1.7 GB.

## Large 3D models

STEP files larger than 20 MB, up to 600 MB, open in 3D. The server makes a lighter copy of each model once. The service is **off** by default; smaller STEP files open without it.

1. In `.env` add `cad` to `COMPOSE_PROFILES` and keep the names that are there, for example `COMPOSE_PROFILES=pdf,https,cad`.
2. Run `sudo docker compose up -d`.
3. Press **Test** at **Large 3D models**.

It needs about 1.4 GB of disk, and up to 5 GB for the finished models. Memory is used only while it converts, up to 2 GB. A server with 4 GB of memory needs 2 GB of swap first (the installer offers to add it; [by hand](../../../../selfhosted/README.md#1-server-requirements)); without it the whole server can stop answering. A model that needs more shows **The preview of this model could not be prepared**. If your server has more memory, raise the limit with `CAD_MEMORY` in `.env`: a model of 315 MB took 4 GB.

Both services have no access to the internet or to your database. More for the person who runs the server: [self-hosted guide](../../../../selfhosted/README.md#previews-of-office-files-and-large-models).

## New versions of edablo

When a newer version exists, the owner sees a bar at the top: "edablo 1.2.0 is available." With [many companies](companies.md), only the operator sees it. It also says what to do. On an installation made from one file it shows the line to paste in a terminal of the server ([Update](../own-server.md#update)). On an installation in a folder: run `./update.sh` on the server, in that folder. The command shows the list of changes, asks once, makes a backup and updates. Nothing updates by itself.

- The cross, **Hide until the next version**, hides the bar for this version.
- The bar speaks of finished versions only, never of a beta. How to try a beta, and how to come back, is in section 6 of the [self-hosted guide](../../../../selfhosted/README.md). A beta and its finished version carry the same number, so the bar does not tell you when the finished one is out.
- The server asks the place where the program is published once a day. It sends nothing about you.
- The person who runs the server can switch the check off with `EDABLO_UPDATE_CHECK=off`. With version 1.3.0 and older there is no `update.sh` yet. Paste this one line on the server (change `~/edablo` when your folder is elsewhere):

```
cd ~/edablo && sudo env EDABLO_VERSION=stable docker compose pull panel && sudo env EDABLO_VERSION=stable docker compose run --rm --no-deps -T --entrypoint tar panel -C /app/selfhosted -cf - update.sh env-read.sh | tar -xf - && ./update.sh
```

The steps by hand are in section 6 of the [self-hosted guide](../../../../selfhosted/README.md).

## Error tracking

Server errors can go to your own [GlitchTip](https://glitchtip.com) or Sentry project. Create a project there, copy its DSN and set:

```
GLITCHTIP_BACKEND_DSN=your-dsn
```

Without it, read the errors with `sudo docker compose logs panel`.
