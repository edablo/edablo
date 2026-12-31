<!-- covers:  -->
# Your own server, without a terminal

edablo can run on a server that is yours. You do not need to type commands for it. You get a server at a provider, start edablo on it from one file, and finish in the browser. edablo is free. You pay only for the server, directly to the provider.

If you like a terminal, the [self-hosted guide](../../../selfhosted/README.md) is the other way. Both give you the same edablo.

## What you need

- An account at a server provider and a way to pay there.
- A server with **4 GB of RAM or more** and 30 GB of disk. Take 8 GB if you also want other programs on it, or previews of Office files.
- About fifteen minutes. Most of it is waiting.

## 1. Get a server

These steps were tried at [Hostinger](https://www.hostinger.com/docker-hosting). [Another provider](#another-provider) works in the same way.

1. Open their page for servers with Docker and choose **KVM 1** (4 GB of RAM) or a larger one.
2. Choose the period yourself, for example one month, before you pay.
3. If the page asks for a system, take **Docker and Traefik**.

After the purchase the server is empty. That is right: edablo comes in the next step.

## 2. Start edablo on it

**One warning from your browser is expected after this step.** [Step 3](#3-open-the-address-of-the-server) says what it means and when to continue.

1. Open your server in the provider's control panel, then **Docker Manager**, then **Compose**.
2. Choose **Compose from URL** and paste this address:

   ```
   https://edablo.com/easy/traefik/docker-compose.yml
   ```

3. Type the name `edablo` and press **Deploy**.
4. Wait about two minutes, then go on with [step 3](#3-open-the-address-of-the-server).

**No Docker Manager there?** Then the server has another system. Open **OS & Panel**, then **Operating System**, then **Applications**, and choose **Docker and Traefik**. This erases everything on the server, so do it only on a new one. Then begin this step again.

### Another provider

Any provider will do whose control panel starts a "Docker Compose" file from an address. The names of the buttons differ. Give it the right address:

| Server | Address of the file |
|---|---|
| Traefik already runs on it, as at Hostinger | `https://edablo.com/easy/traefik/docker-compose.yml` |
| Any other server | `https://edablo.com/easy/docker-compose.yml` |

If the control panel has only a field for the text of the file, open the address in your browser and copy the whole text into that field.

### What you see then

You fill in nothing. Passwords and keys are made on the server at the first start and stay there.

In the list of containers, `secrets` and `db-setup` soon show **Exited**. That is normal: they do their work once and stop.

## 3. Open the address of the server

The provider shows the address of your new server: a name or four numbers such as `203.0.113.5`. Type it into your browser.

edablo works over a safe connection only (`https://`). At Hostinger the browser goes there at once. On other servers a page asks you to press **Open** first.

**Before you press Open: your browser will show a warning.** It says that the connection is not private. This is expected here. A certificate is a proof of who a server is, and other companies give it out. Your server is a few minutes old and does not have one yet, so it made its own. The connection is encrypted all the same. The browser only says that nobody has confirmed whose server this is. You can check that yourself: compare the address with the one your provider shows.

Then press **Open**, if the page shows it, and go past the warning:

| Browser | What to press |
|---|---|
| Chrome | **Advanced**, then **Proceed to (address) (unsafe)** |
| Edge | **Advanced**, then **Continue to (address) (unsafe)** |
| Firefox | **Advanced**, then **Proceed to (address) (Risky)**. In older versions: **Accept the Risk and Continue** |
| Safari on a Mac | **Show Details**, then **visit this website**, then **Visit Website**. The Mac may ask for your password |
| Safari on an iPhone | **Show Details**, then **visit this website**, then **Visit Website** |

**When it is right to continue:** only now, during this first setup, and only when the address in the browser is the one your provider shows. **When to stop:** the address is a different one, or the warning comes back later, when your server already had its certificate. Then close the page and do not type your password. On other websites, a warning like this is a reason to leave.

The first start takes several minutes. The page says **Preparing** and goes on by itself. You can leave it open. The setup code is not in the log yet: it appears when the preparation ends.

## 4. Find the setup code

The page asks for a **setup code**. It proves that you are the person who started this server, and not somebody who found its address.

The code is in the log of the container `panel`. At Hostinger:

1. Open your server and its **Docker Manager**.
2. At the project `edablo` press **Manage**.
3. Open **Logs** and choose the container `panel`. The log of all containers together is long and hard to read.
4. At the end, look for the framed lines with `SETUP CODE: XXXX-XXXX-XXXX`.

At another provider look for the same: the Docker page, the project `edablo`, the logs of `panel`.

The code works once. After your account exists it opens nothing.

The page first asks: **Is this your server?** It shows the address you opened. Compare it with the one your provider shows, enter the code and press **Yes, use this address**. Your server now asks for a real certificate for this address. That usually takes a minute.

**The warning can come a second time at this point.** The server changes its certificate, and when no real one arrived, it uses another one of its own. If the page says that the connection was interrupted, press **Open the page again**. If the browser cannot open it yet, wait a minute and reload. If it warns again, check the address and continue as before. The page may then ask for the code once more. A server that is reached by a bare number does not always get a real certificate. Then the warning stays until you [add your own domain](#your-own-domain).

**Your browser can keep showing "Not secure" after the real certificate has arrived.** The connection is secure then, and the setup page says so. The browser only remembers that you went past its warning. A private (incognito) window shows it at once. In your normal window the words go away when you have closed the whole browser, with all its windows, and opened it again.

Why the server asks: anybody can send a new server a wrong address. It believes only the person who has the code.

### Without a warning (optional)

You do not need this. If you prefer to see no warning, tell the server its address yourself, before you open the setup page:

1. In your provider's control panel add the variable `EDABLO_ADDRESS` to the project `edablo`. The value is your domain, when its record already points to this server, or the address of the server.
2. Start the project again, wait a minute, and open `https://` and that address.

The server then asks for a real certificate at once, and the page does not ask whether this is your server. With a domain this is the surest way. With a bare number the certificate may not arrive, and then the browser warns all the same.

## 5. Create your account

Enter the name of your company, the language, your e-mail and a password, twice. If the page was opened again in the meantime, it asks for the code once more. Press **Create my account**.

The page waits until edablo is ready and then opens it. You are signed in as the owner. Start with [Getting started](getting-started.md).

## Your own domain

You can use a name such as `panel.your-company.com` in place of the server's address.

1. Where you bought your domain, add a record: type **A**, name `panel`, value: the numbers of your server. The setup page shows the exact record.
2. On the setup page open **Use my own domain**, type the name and press **Check**. The page tells you when the record is found, and moves to the new address when its certificate is ready.

**Later**, when your account already exists: in the provider's control panel add the variable `EDABLO_ADDRESS` with your domain to the project `edablo` and start the project again. The record at your domain must exist first.

## When something else already uses ports 80 and 443

Some providers put their own proxy on the server. Then edablo cannot have ports 80 and 443. When that proxy is Traefik, as at Hostinger, use the file for Traefik from [step 2](#2-start-edablo-on-it): there is nothing to set, and other apps on the server keep their own addresses.

For another proxy take the other file, set these three variables on the project `edablo` and send your domain to edablo through that proxy:

| Variable | Value |
|---|---|
| `EDABLO_HTTP_PORT` | a free port, for example `8088` |
| `EDABLO_TLS` | `external` |
| `EDABLO_ADDRESS` | your domain, for example `panel.your-company.com` |

The proxy in front must make the connection safe (`https://`). edablo refuses to take a password over a plain connection.

## Update

The owner sees a notice when a newer version exists. Nothing updates by itself.

**One command (recommended).** Paste it in a terminal of the server, from any folder:

```
$(command -v sudo) sh -c 's=$(docker run --rm --pull always --entrypoint cat ghcr.io/edablo/edablo:stable /app/selfhosted/env-read.sh /app/selfhosted/easy/update.sh) && sh -c "$s" update.sh "$@"' update.sh
```

It finds your installation, shows what changes and asks once. It makes a backup first, then starts the new version and waits until it answers. Your variables stay in force. At the end it names the folder of the backup: copy it off the server and keep it private. It holds your data and the secrets of the installation. If the new version does not start, the script prints the command that goes back to that backup.

**Try a beta.** Before a big version we publish a beta. The notice never speaks of it. To take it, write `edablo:beta` in place of `edablo:stable` in the line above, and add ` beta` at its end. To go back when the finished version is out, use the line as it stands above, with ` stable` at its end. Try a beta on a test installation first: going back to an older version works only with a backup.

**The button of your provider's page.** In the Docker page of your provider, or in Portainer, press **Redeploy** or **Update** with "pull the newest image" switched on. This way makes no backup and keeps your compose file as it is, so make a copy first: **Workspace → My copy**.

## Buttons that open a locked field

A button may do what the person cannot do by hand: see [Who may press may do all that the button does](designer/buttons.md#who-may-press-may-do-all-that-the-button-does). This command lists every published button that lets a role change a field that is locked for it. It only reads, and it shows no records.

In the Docker page of your provider, open a terminal of the container **panel** and run:

```
edablo button-rights
```

Each line names the company, the page or card, the button, the roles with their locked fields, and what the button writes. *For all roles* means that nobody chose roles for the button. To narrow one: open the button in Designer, choose **Roles**, publish.

## Good to know

- **Nothing goes through us.** Your data, your traffic and your certificate stay between you, your server and your visitors. edablo sends nothing to its makers.
- **Starting again is safe.** A restart, a second start or a newer version keeps your passwords, keys and data.
- **Backups are made in the panel:** open **Workspace → My copy**. You get one encrypted file on your own computer, by hand or every day, and you can put it back into a new installation: [My copy](administration/my-copy.md). Make the first copy before you rely on the server.
- **Updates** are one command or one button: see [Update](#update).
- **The setup page is gone for good** once your account exists, also after a restart or a restore.
