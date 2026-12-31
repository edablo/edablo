<!-- covers: screen:users -->
<!-- settings: pages/UsersPage.jsx, components/UserAccountsPanel.jsx, components/TwoFactorPolicyPanel.jsx -->
# Users

Here you decide who can sign in, and with which roles. Open **Workspace → Users**. Only the **owner** can open this screen. It cannot be given to a role or to a designer.

![Users screen](../../../screenshots/screen-users.png)

The screen **Users** has two parts: **Require two-factor sign-in** and **User accounts**.

## Add a user

Example: Northfield Rentals hires Anna as a driver.

1. Click **Add user**, above the list on the right.
2. Fill in the form.
3. Click **Add user** at the bottom. **Cancel** closes the form without an account.
4. The account exists now. If the installation can send mail, the invitation goes out at once. You also see the one-time link and can send it yourself.

| Setting | What it does | Default |
|---|---|---|
| **Name** | Shown in the history, in comments and in lists. If you leave it empty, the e-mail is shown. | Empty |
| **Email** | The sign-in name. It must be unique in the workspace. | Empty, required |
| **Roles this user holds** | One or more [roles](roles.md). At least one is needed. The role owner gives all rights. | None |
| **Designer** | Lets the person build like the owner: pages, sections, widgets, tables, fields and automations, and publish them. **A designer sees all data**, also hidden fields and rows outside row rules. Users, roles, table access, tokens and security settings stay with the owner. See [Permissions](permissions.md#who-can-open-the-workspace-screens). Give it only to people you trust with all data. | Off |
| **Developer** | Includes **Designer**. Shown only where the makers of edablo develop it. | Off |

![Adding Anna Reed as a driver](../../../screenshots/admin-users-add.png)

### The invitation link

- If the installation can send mail, you see **Invite email sent**. If not, you see **Invite link ready**. In both cases the link is shown. Click **Copy** to put it on the clipboard, then **Done** to close.
- It works once and for 72 hours. A new link makes the old one useless. So does a change of the password or of the e-mail, and **Sign out everywhere**.
- The person opens it, chooses a password and is signed in: [The first sign-in](account.md#the-first-sign-in).
- Whoever has the link can set the password. Send it only to the person.

![The invitation link after a new account was saved](../../../screenshots/admin-users-invite.png)

## The list of accounts

| What you see | Meaning |
|---|---|
| Green or grey dot | **Online now** or **Offline**. The number of people with **Online** stands above the list. |
| (you) | Your own account |
| Role names | The roles of the person. Click them to **Edit roles**. |
| **Designer**, **Developer** | The person has this switch |
| **2FA** | Two-factor sign-in is on for this person |
| **Deactivated** | The account cannot sign in |
| Last sign-in | Hover it to see the network address, and how many changes the person made in the last 7 and 30 days |

Find people with the search box (**Search users**: name, e-mail or role, **Clear search** empties it) and with the filter by role. **Sort users** has three orders:

| Order | What comes first |
|---|---|
| **Sort: Name** | Alphabetical |
| **Sort: Last sign-in** | People who signed in most recently |
| **Sort: Most active** | People with the most changes in 30 days |

## Change an account

Click the pencil in the row. The window **Edit user** opens. **Upload photo** sets the picture and **Remove** takes it away.

- A change of roles, **Designer** or **Developer** works at once. The person does not need to sign in again.
- After a change of the e-mail the person signs in again, with the new address.
- To change the e-mail of an owner, also your own, or of somebody with **Designer** or **Developer**, confirm with your own password, and with your two-factor code if you use one.
- You cannot switch off **Designer** for your own account. Another owner can.
- To give somebody the role owner, also in **Add user**, confirm with your own password, and with your two-factor code if you use one.
- To take the role owner, **Designer** or **Developer** from another person, confirm in the same way.

Changes are written with **Save**. The actions in the **Danger zone** work at once:

| Action | What it does |
|---|---|
| **New invite link** | Makes a link for a new password, valid 72 hours. If the installation can send mail, the person gets it by mail too. Otherwise copy the link and send it yourself. |
| **Deactivate user** | The person is signed out and cannot sign in. The last active owner cannot be deactivated. Personal tokens of the account stop too. Records, comments and history stay. |
| **Reactivate user** | Opens the account again with the same roles and password. |
| **Reset two-factor auth** | Shown when the person has two-factor sign-in. Removes it, for example after a lost phone. The person then signs in with the password only and sets it up again if the rule below names them. |
| **Delete account** | Asks once more. **Delete forever** removes the account. It cannot be undone. You cannot delete your own account. |

**New invite link** and **Reset two-factor auth** work with one click for ordinary users. For another owner, and for a person with **Designer** or **Developer**, edablo asks for your own password, and for your two-factor code if you use one. For your own account they are switched off: change your password and turn off two-factor sign-in in [Your account](account.md).

![Danger zone of an account](../../../screenshots/admin-users-danger.png)

**Somebody leaves the company?** Choose **Deactivate user**, not **Delete account**. The name then stays readable in the history. Then do two more things: check [API access](api-access.md) for tokens of this person, and change the shared secrets the person knew. Data tokens do not belong to a person, so they keep working after the account is closed.

When you deactivate or delete somebody, or switch off their **Designer**, the **Send email (edablo)** steps they added get a new key. A live automation with no unpublished changes is published again by itself. Every other one that was published is named in a message: its old key keeps working until you publish it. Publish only when the changes in it are ready. An automation published before this was added is named too, because edablo cannot tell whether it has changes. Other automation keys keep working.

## Require two-factor sign-in

Here the owner decides who must use a second step, a code from an app on the phone.

![Require two-factor sign-in](../../../screenshots/screen-users-2fa.png)

| Choice | Who must use it |
|---|---|
| **Owners** | Everybody with the role owner |
| **Designers** | Everybody with the switch **Designer** (or **Developer**) |
| **Developers** | Everybody with the switch **Developer**. Shown only where that switch exists. |

Nothing is ticked at first. You cannot require it from an ordinary role, but each person can turn it on in [Your account](account.md#two-factor-sign-in).

- You must first turn on two-factor sign-in for your own account. Otherwise the rule cannot be switched on.
- A person named by the rule who has no authenticator app yet sees a setup screen after signing in. Nothing else works until it is set up.
- The section lists the active accounts that have no two-factor sign-in, and marks the ones that need it.
- With **Remember me** the code is asked only when signing in, not every day.
- API tokens, automation keys and connectors are not affected.

### When nobody can get in

Usually another owner helps with **Reset two-factor auth** (see above). If there is no other owner, the person who runs your own server has two tools. Both are used on the server, in the folder with the file `.env`.

| What happened | What to do on the server |
|---|---|
| The only owner lost the phone and the recovery codes | `sudo docker compose exec panel edablo reset-2fa owner@example.com` |
| The rule stops people at the setup screen and no owner can switch it off | Put `EDABLO_TWOFA_RULE=off` in `.env`, then run `sudo docker compose up -d` |

- **The command** removes the second step of this one person. The password is still needed. If your installation serves many companies, add the name from the company's address: `edablo reset-2fa owner@example.com acme`.
- **The switch** suspends the rule for everybody, in every company of the installation. It does not change the two-factor sign-in of people who already use it: they still enter a code. The saved choice stays, and this screen says that the rule is not in force.
- Afterwards set up two-factor sign-in again, remove the line from `.env` (or write `on`) and run `sudo docker compose up -d` again.

On an installation that we host these two tools do not exist. Contact support there.

## Good to know

- Wrong passwords lock an account for a short time: [Too many attempts](account.md#too-many-attempts). It opens by itself.
- In an installation for many companies each company has its own list of accounts. The same e-mail in two companies means two accounts with two passwords.
- New owner, designer and developer rights can be reported to a Telegram chat: [Telegram alerts](integrations.md#telegram-alerts).
