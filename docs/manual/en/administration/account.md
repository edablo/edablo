<!-- covers:  -->
<!-- settings: components/AccountTab.jsx, pages/Login.jsx, pages/InvitePage.jsx, components/NotificationsPanel.jsx, components/NotifRulesPanel.jsx -->
# Your account, signing in and notifications

Everybody who uses edablo has these settings, whatever the role. You change only your own account here. Your name, e-mail and roles are managed by the owner in [Users](users.md).

Click your name at the bottom of the menu and choose **Account & settings**. The window **Settings** has three tabs: **Account**, **Language** and **About**.

![Own account settings](../../../screenshots/admin-account.png)

## Profile

| Item | What it does |
|---|---|
| **Photo** | Shown next to your name and on your changes. **Change photo** takes JPG, PNG, WebP or GIF up to 2 MB. **Remove photo** brings back your initials. |
| **Display name** | Your name. Only the owner can change it. |
| **Email** | The address you sign in with. Only the owner can change it. |
| **Workspace** | The company you are signed in to. |

## Change your password

1. Click **Change password** next to your password.
2. Fill in **Current password**, **New password** and **Confirm new password**. The new one needs at least 8 characters.
3. Click **Update password** to save it.

Your other devices are signed out. This one stays signed in. **Cancel** keeps the old password. API tokens of your account keep working unless you tick **Also revoke my access tokens**; the message says how many stay or how many were revoked.

![Changing your own password](../../../screenshots/admin-account-password.png)

## Two-factor sign-in

With two-factor sign-in you enter a code from your phone after the password. A stolen password alone is then useless. Turn it on if you are an owner or a designer. The owner can also [require it](users.md#require-two-factor-sign-in).

1. Install an authenticator app, for example Google Authenticator, 1Password or Aegis.
2. Click **Set up 2FA** in the tab Account, type your current password and click **Continue**.
3. Scan the QR code with the app. If you cannot scan, type the key shown below it.
4. Type the 6 digits from the app into **Code** and click **Verify & enable**.
5. You get 8 recovery codes. Click **Copy codes** and keep them in a safe place, not on the same phone.
6. Click **I saved my recovery codes**. They are never shown again.

If you stop before step 4, nothing changes. You still sign in with the password only.

![Setting up two-factor sign-in](../../../screenshots/admin-account-2fa-setup.png)

Each recovery code signs you in once. The tab shows how many are left. **Turn off** asks for a current code or a recovery code. To get new recovery codes, turn it off and set it up again.

If you lose the phone, sign in with a recovery code. If you have none, ask the owner to use **Reset two-factor auth**. If you are the only owner, see [When nobody can get in](users.md#when-nobody-can-get-in).

## Sign out everywhere

**Sign out everywhere** ends all your other sessions, on other computers and browsers. This session stays open. Use it when you left a shared computer signed in or lost a device. A link for a new password that was sent to you before stops working too.

It does not stop API tokens unless you tick **Also revoke my access tokens** (off by default), here or when you change your password. The owner can also revoke them in [API access](api-access.md).

## Language

The tab **Language** changes menus, buttons and messages: English, Polski, Deutsch, Español or Italiano. Your data and the names that a designer typed are not translated. Screens for designers and administrators are in English.

## About

The tab **About** shows the version, whether a newer one is ready (**Refresh now** loads it), and links to the source code and the licence (AGPL-3.0). The owner of a self-hosted installation also sees [Installation](companies.md) here.

## Sign in

![Sign-in page](../../../screenshots/admin-login.png)

1. Open the address of your company.
2. Type your e-mail and password. The eye shows what you typed.
3. Tick **Remember me (30 days)** on your own computer only. Without it you are signed out after 8 hours.
4. Click **Sign in**.

If two-factor sign-in is on, type the 6-digit code or a recovery code and click **Verify**. You have 5 minutes and 5 tries, then you start again. **Back to sign in** returns to the first step. A code works once. For the next sign-in wait for a new one.

### Forgotten password

1. Click **Forgot password?** below the sign-in button.
2. Type your e-mail and click **Send reset link**.
3. Open the link in the mail within 72 hours. The page **Set a new password** opens: type the new password twice and click **Set password & continue**.

The mail is in the language of the page where you asked for it. A reset link that the platform owner sends to a company is in their panel language. All mails come in English, Polish, German, Spanish or Italian; any other language gets English.

The screen gives the same answer for every address. It does not say whether an account exists. You can ask 3 times an hour. If the installation sends no mail, ask the owner for a link.

### The first sign-in

The invitation opens the page **Set your password**. Type a password of at least 8 characters twice and click **Set password & continue**. You are signed in at once. The page, also in its error state, is shown in English, Polish, German, Spanish or Italian, after the language of the browser (or the one chosen earlier in this browser). The invitation mail is written in the panel language of the person who sent the invitation.

**Link invalid or expired** means that the link is older than 72 hours, was already used, was replaced by a newer one, or that the password or e-mail of the account changed after it was sent. Ask the owner for a new link. **Back to sign in** opens the normal page.

![Choosing a password after an invitation](../../../screenshots/admin-invite.png)

### Too many attempts

After 5 wrong passwords within a minute the account is locked for 60 seconds. The same happens to a network address after 10 wrong attempts. Each further series doubles the wait, up to 15 minutes. A correct sign-in clears the count. Nobody can unlock it by hand, so wait for the time the screen shows.

A browser that has signed in to your account before is counted on its own, so wrong passwords typed elsewhere do not lock it.

With two-factor sign-in, after 10 wrong codes in a row the code step also waits: 15 minutes, then longer each time, at most a day. It does not hold a browser that has signed in before. A new password (**Forgot password**) starts the count again. When the wait starts, you get one mail about it: somebody typed your password, so change it if that was not you.

## Notifications

The bell at the top collects messages for you. A red number shows how many are unread (**9+** for more than nine).

![Notifications with the switches for e-mail copies](../../../screenshots/admin-notifications.png)

You get a message when:

| Kind | When it comes |
|---|---|
| **Assignments** | Somebody puts you into a link field that points to the users of the workspace |
| **Due-date alerts** | A date in a record comes near (the owner sets this up, see below) |
| **Configuration problems** | A field or page setting broke. Only owners get it. See [Health Centre](health-center.md). |
| **Mentions** | Somebody wrote your name with @ in a comment |
| **Public forms that are full for the day** | A public link took all the submissions it can take in one day. Every owner and the person who made the link get it. See [A limit for each day](../designer/forms.md#a-limit-for-each-day). |

- Click a message to open its record (**Open the record**).
- **Mark all as read** clears the number.
- The gear (**Notification settings**) controls e-mail. **E-mail copies** switches all mails on or off. An invited person gets no such mails until the first sign-in, only the invitation. Below it you switch single kinds. All are on at first.

These switches change only e-mail. The list under the bell always shows everything, the 30 newest. You never get a message about your own action.

## Due-date reminders

A reminder tells a role or a person that a date in a table comes near. Example: one day before the date To of a booking, tell Office. Only the **owner** can set them.

1. Open **Workspace → Databases** and the table.
2. Press the button **Reminders** above the rows. The window **Due-date reminders** opens.
3. Click **Add a reminder** and choose the settings.
4. Click **Add reminder**. **Cancel** closes the form.

![Due-date reminders of the table Bookings: one is set, the next one is being added](../../../screenshots/admin-due-reminders.png)

| Setting | What it does | Default |
|---|---|---|
| Date field | The date that counts. Only real date fields are offered, no formulas. The list starts with **— pick a date field —**. | None |
| When | **7 days before**, **3 days before**, **1 day before**, **on the day**, **1 day after**, or another number of days. A minus means after the date. You can choose up to 12, between 366 days before and 366 days after. | 3 days before and on the day |
| Who | **a role** (choose it at **— pick a role —**) or **one person** (type the e-mail the person signs in with) | a role |
| **Active** | Off keeps the reminder and stops sending | On |

**Delete this reminder** (the bin) removes it.

Good to know:

- Dates are checked once an hour.
- Each reminder is sent once per record and date. If you move the date, the reminders count again for the new date.
- A reminder goes to the whole role, not to the person in the record.
- The reminder contains the name of the record. Choose only roles that may see the table.
