<!-- covers: screen:installation -->
<!-- settings: components/InstallationMode.jsx, pages/CustomersPage.jsx, components/CustomersPanel.jsx, components/CustomerLimitsModal.jsx -->
# One company or many

A [self-hosted](../../../../selfhosted/README.md) installation serves one company, or many companies of your own group. This chapter is for the person who runs the installation.

![Settings, About: the installation and the switch to many companies](../../../screenshots/screen-installation.png)

| | One company | Many companies |
|---|---|---|
| The address you open | The company's workspace | The operator's panel |
| Each company | | Its own address, database, users, pages and files |
| Where you choose | `./init-env.sh` asks when you install | The same question, or the switch described below |

Many companies is for your own group: companies you own, or subsidiaries served by your IT department. The licence (GNU AGPL, version 3 or later) also allows hosting edablo for outside customers. If you modify edablo, you must offer the users of your version its source code, and a modified version needs its own name. See `LICENSE`, `NOTICE` and `TRADEMARKS.md` in the repository.

## Which one do I have

Open **Settings → About**. The block **Installation** says **One company** or **Many companies**. With many companies it also shows the domain the companies live under and how many there are. Only the owner of the installation sees this block.

| Line in **Installation** | What it says |
|---|---|
| **Serves** | One company or Many companies |
| **Companies live under** | Your domain. Each company has a name in front of it. |
| **Companies** | How many companies there are |

## The operator's panel

With many companies, the address of the installation opens the operator's panel. You sign in with the admin account from `.env`.

- **Customers** lists the companies and adds new ones.
- **Workspace → Integrations** shows the outside services of the whole installation. See [Integrations](integrations.md).
- **Workspace → Users** holds the people who may use the operator's panel.

The operator's panel shows counts for each company: users, records, files. It does not show their data.

## Add a company

1. Open **Customers → All customers** and press **Add customer** (**Add a new customer**).
2. Fill in the form.
3. Press **Create customer** at the bottom.

| Setting | What it does | Default |
|---|---|---|
| **Company / customer name** | The name in lists and in the company's panel | Empty, required |
| **Subdomain** | The address: the part before your domain. `acme` gives `acme.example.com`. It cannot be changed later. | Empty, required |
| **Owner email** | The first owner of the company. This person is invited. | Empty, required |
| **Language** | The language of the names of the first roles: **English**, **Polski**, **Deutsch**, **Español** or **Italiano**. The owner can rename them later. | **English** |
| **Database limit** | How many databases the company may have | 1 |

![Adding a company](../../../screenshots/admin-customers-add.png)

The panel creates the company's database and workspace and invites the owner. The window **Customer created** shows the **One-time activation link**. It is valid for 72 hours. If the installation can send mail, the owner gets it by mail. If not, press **Copy** to copy the link and send it yourself. **Done** closes the window. The owner opens the link, sets a password, and invites the company's own [users](users.md).

A company you add has no limits. It holds one database until you raise that number in **Customers**. To stop a company from signing in without deleting anything, suspend it there.

Users of one company cannot see another company. The same person can have an account in several companies; each account has its own password.

## Look after companies

The list on **Customers** shows each company with its state, its users, records and files. **Refresh** reads it again. Only the owner of the operator's panel can open this screen.

| Button | What it does |
|---|---|
| **Edit** | Opens **Plan and limits**, see below |
| **Send reset link** | Makes a link for a new password, valid 72 hours, and mails it to the company's owner after **Send**. You never see the link. |
| **Suspend** | **Suspend this customer**: nobody of the company can sign in, and open sessions end. Nothing is deleted. The panel asks first. |
| **Activate** | **Reactivate this customer**: everybody can sign in again |
| Alert address (the bell) | The address that gets mails when an automation of this company fails. **Save recipient** stores it, **Cancel** leaves the old one. Empty means the owner. |

![The companies of an installation, one of them suspended](../../../screenshots/admin-customers-list.png)

### Plan and limits

The window **Plan and limits —** and the company name sets what a company may use.

| Item | What it does |
|---|---|
| **Plan** | A ready set of limits. **No plan** means only the overrides below count. |
| Usage now | What was measured in the last hour |
| From plan | The limit of the plan |
| Override | Your own number for this company. It wins over the plan. Empty uses the plan. |
| Effective | The limit that counts now |

| Limit | What is counted |
|---|---|
| Max users, Included users | Accounts. Included users is only for invoices. |
| Max records | Rows in all tables |
| Storage GB | Files and database |
| Traffic GB / month | Data sent to browsers |
| AI credits / month | Use of AI. At 100% AI pauses until the next month. |
| Databases | At the limit no new database can be added |

The other limits block nothing. They colour the bars in [Usage](usage.md). **Save** stores the window, **Cancel** and **Close** leave it.

![Plan and limits of a company](../../../screenshots/admin-customers-limits.png)

## Switch from one company to many

The company becomes the first of many. Its data, users, passwords, pages and files stay as they are.

Before you start:

1. Set `EDABLO_DOMAIN` in `.env` and point `*.<your domain>` at the server. The self-hosted guide says how.
2. Make a backup with `./backup.sh` and copy it off the server. There is no switch back to one company in the panel. A backup is the way back.

Then:

1. Sign in as the owner.
2. Open **Settings → About**.
3. Find the part **Installation** and press **Switch to many companies** there.
4. Type the **Address name of the company**. It needs 2 or more of the characters a to z, 0 to 9 and hyphen. `acme` gives `acme.example.com`.
5. Read the two addresses the panel shows: the new address of the company, and the address of the operator's panel.
6. Tick the box and press **Switch**. **Cancel** leaves everything as it was.

The panel first copies the whole database to its data volume and shows how many tables are done. This can take a few minutes. If the copy fails, the screen says why and nothing is switched.

The copy is a file in `/data/backups`, named with the date and time. It holds the database only: no uploaded files, no pages, no `.env`. The panel does not delete it. The [self-hosted guide](../../../../selfhosted/README.md#restore-the-database-copy-taken-before-a-switch) has the commands that restore it.

After the switch:

- The company is at its new address. Tell its users. They sign in as before.
- The address you used so far is the operator's panel. Sign in with the same e-mail and password, and with the same two-factor code if you use one.
- If the company [requires two-factor sign-in](users.md#require-two-factor-sign-in), the operator's panel requires it too. If you have not set it up yet, the panel asks you to at your first sign-in.
- You are still the owner of the company at its new address.

The **Switch** button is grey until the address name is valid and the box is ticked. The warning about the domain appears when `EDABLO_DOMAIN` is empty: companies would then live under `localhost`, which works on one computer only.
