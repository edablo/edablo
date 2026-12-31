<!-- covers:  -->
<!-- settings: components/RecordFormModal.jsx, components/StandingFormLinkModal.jsx, components/RecordLayoutsPanel.jsx, components/recordDesigner/AlsoSetButton.jsx -->
# Forms

A form is a window for a new record. It asks only for the fields that you choose, in the order that you choose. You can also give a form to people without an account, as a public link.

![The form designer with the settings of the field From open](../../../screenshots/setup-form-designer.png)

## Where forms open

- **Create record** in a table, list, calendar or timeline. See [Interactions](interactions.md#row-operations).
- A [button](buttons.md#action-create-record-form) with the action Create record (form).
- **+ New** in the search window of a link field. The new record is then linked at once.
- The [multi-step form](../widgets/wizard.md) widget on a page.
- A [public link](#public-links).

If a place has no form chosen, nothing opens. If the chosen form was deleted, people see a message.

## Make a form

1. Open the window Record layouts and forms. See [Record layouts](record-layouts.md#the-list-of-layouts).
2. Go to the tab Forms, click Add form, type a name and press **Enter**.
3. Click the pencil **Design** in the row of the form. The form is empty.
4. Click **+** and add the fields. Drag them to their places, as on a record card.
5. Switch to **Preview** to try it. Saving in the preview makes a real record.
6. Close the form and choose it in the place that opens it, for example under **Create record** on the **Interactions** tab. A new form is not chosen by itself.
7. [Publish](publishing.md).

In the list, each form has two icons of its own: **Create a record with this form** opens it at once and makes a real record, and **Public link** makes an address for people outside. **Duplicate** and **Delete** work as for layouts.

### What can be on a form

- Every field that people can fill in, once each. Calculated fields cannot be used: formula, lookup, rollup, count, autonumber, UUID, and the fields for who and when.
- Sections, text, buttons and linked records.
- History, comments, stat and stages are not for forms, because the record does not exist yet.

## Fields of a form

Click a field. The group Form field on the Data Source tab has these settings:

| Setting | What it does | Default |
|---|---|---|
| Required | People cannot save before they fill it in. | Off |
| Editable | When it is off, the field is locked: people see the value and cannot change it. The value is still saved. A locked field needs a default value. | On |
| Show on public form | For a locked field, and for a field that visitors cannot fill in: a link to other records, a people field, a formula. On a public form a locked field with a value is left off the page, and the value is still saved. Turn it on to list it above the fields. On a link that updates one record, all these fields are left off until you turn this on. See [below](#fields-that-visitors-only-see). | Off |
| Default | Where the first value comes from. See the next table. | Static, empty |

| Default | What it does |
|---|---|
| Static | The value that you type or pick. |
| Auto | A value that the panel fills in: today or tomorrow for a date, now for a date with time, the open record for a link back to it, the signed-in person for a person field, or a value copied from the record the form was opened from (text, number, date, single select, e-mail and phone fields). A link field offers two choices: **Parent record** and **Signed-in person**. The server fills in the person, so nobody can pretend to be somebody else. |
| None | The field always starts empty, also when the panel could guess a value. |

**Parent record in a link to another table.** A hand-over is opened from a booking. The field Booking takes the booking itself. Give the field Machine the default **Parent record** too: it takes the machine that the booking links to. The same works for the customer. The parent record must have exactly one link to that table; with two the field stays empty and is picked by hand. People can change the value, unless the field is locked.

**Field of the parent record.** The button **Order more** on an article opens an order form. Give the field Quantity the default **Auto**, then choose the field of the article that holds the usual order quantity. The form opens with that number, and people can change it. The list offers fields of the tables this table links to. A single select, an e-mail and a phone field take their value from a field of the same type; a choice that the form's field does not have is left empty. When the form is opened on its own, or on a public page, the field starts empty. A locked field cannot use this default.

**Signed-in person in a link field.** Use it for a field such as "Created by" that links to your Employees table. It works only for a link to the People table, which the owner sets in [Roles](../administration/roles.md#first-the-people-table). The person is found by the e-mail they sign in with. For a found person the field cannot be changed in the form, and it is saved also when the role may not edit it. An account that is not in the People table, for example one shared by a workshop, gets an empty field and picks the person by hand. The rights of the role apply to that choice. Keep the field editable for such accounts: a locked field stays empty. If two people have the same e-mail, the form is not saved and a message says why. A form that updates a matching record leaves the first person in place.

Without a default, the panel fills in what it knows: the record from which the form was opened, or the filter of the view. If people make a rental from a list that is filtered to one customer, the customer is already there.

When several values are possible, this order counts: the place that was clicked, for example a day in the calendar. Then your default. Then the value that the panel guesses.

### Fields that visitors only see

A visitor who opens a [link for one record](#a-link-for-one-record) cannot change a locked field, or a field that a public form cannot edit, for example a link to a customer. **Show on public form** decides if they see it.

- **On**: the name and the value stand above the fields, read-only.
- **Off**: neither the name nor the value leaves the server.

A new form starts with the switch off. A form saved before this switch existed keeps showing its links, people and formulas, and there the switch is on. Turn it off for everything that visitors should not see, and publish. A copy of such a form behaves the same. A field that you add later starts with the switch off.

On a link that adds records, only locked fields can be shown. The others have no value yet.

### Show a field only when it is needed

On the tab Visible, switch a field from Always to Conditional and add conditions. Example: show "Deposit paid by" only when Deposit is checked.

A date field can be compared with an exact date, for example Delivery date **is before** 1 September 2026. Relative dates such as **today** are not offered here.

- The field appears and disappears while people fill in the form.
- A hidden field is not required, and its value is not saved.
- If a field depends on a hidden field, it is hidden too.
- The server checks the same rules.

## The footer of a form

| Setting | What it does | Default |
|---|---|---|
| Submit button | The text of the button. Click it in the designer to change it. | Create |
| Match on | Updates an existing record instead of making a new one. Choose a key field, for example Email. If a record has the same value, it is updated. You can choose text, number, email, URL and phone fields that are on the form. | Off, always add |
| **Linked records** | Sets fields in the records that the new record links to, when the form is sent. Example: the form Hand over sets the booking to Out. The person needs the right to edit those records, unless a button opened the form; if one is not allowed, nothing is saved. A public form link does not do this. See [Also set in linked records](buttons.md). | Nothing |
| Clear form | Empties the form and puts the default values back. | |

After saving, a message says if the record was created or updated. It also says if some fields were left out because the person may not edit them.

When a [button](buttons.md#who-may-press-may-do-all-that-the-button-does) opens the form, people can fill in every field that is on it and that they see, also one that is locked for their role. Opened in another way, the same form leaves locked fields out.

## Forms in steps

In the [multi-step form](../widgets/wizard.md) each section is one step. The title of the section is the name of the step.

- **Next** goes to the following step, after the required fields of this step are checked. **Back** goes to the step before and keeps what was typed.
- People can click an earlier step to return to it.
- A step whose fields are all hidden is still shown, as an empty step. Put at least one field without a condition into each step.

## Good to know about filling in

- If a person closes a form by mistake, the panel keeps what they typed and offers it the next time.
- In Designer mode the window has a switch Edit and Preview. Click the title to rename the form: the hint is **Rename this form**, and the box that opens is **Form name**. **Enter** accepts.
- If saving takes longer than 90 seconds, a message says so. Look if the record exists before you try again.

## Public links

A public link is a web address that opens one form. The person does not need an account and sees nothing else of your panel. Use it for rental requests, damage reports or registrations.

![Window for a public link of the form New booking, with two existing links below](../../../screenshots/setup-public-link.png)

1. Publish the form first. A form that was never published cannot have a link.
2. In the list of forms, click **Public link**.
3. Choose the settings and click **Create link**.
4. Click **Copy link** and send it. Use **Create another** for a second link with other settings.

| Setting | What it does | Default |
|---|---|---|
| **Expires** | How long the link works: **7 days**, **30 days**, **90 days** or **1 year** from now. | **30 days** |
| **Max submissions** | How many times the form can be sent with this link. Empty means no limit. | Empty |
| **Max per day** | How many times the form can be sent with this link in one day. See [A limit for each day](#a-limit-for-each-day). | **200** |
| **Require sign-in** | Only people with an account in your panel can use the link. | Off |
| **Password** | Visitors type it before they see the form. See [A password on a link](#a-password-on-a-link). | None |
| **Update a matching record instead of adding** | If the key field of the form (Match on) has the same value in the table, that record is updated. The key field must be on the form and not locked. | Off |
| Label | A name for the link. You see it in the list, up to 120 characters. | Name of the form |

### Try it first

**Preview public form** shows the page as visitors see it, from your draft. If you send it, a real record is made: you read **Saved — a real record was created.** and have to delete it yourself. **Submit another** opens the empty form again. **Back to link settings** returns to the window.

### Tell visitors something first

A text block of the form is not shown on the public page. To say something above the fields, for example what you use an e-mail address for:

1. Add a long text field to the table and give it a name that works as a heading, for example "Before you send".
2. Put it on the form, switch **Editable** off, type the sentences as the **Static** default and turn on **Show on public form**.

Visitors read it above the fields. An address that begins with https:// can be clicked, for example your privacy page. The text is saved with every record, so you can see later what they were told.

### Existing links

**Existing links for this form** shows every link that still works and the 100 newest ended ones, with the state (active, used, exhausted, expired or revoked), the number of uses and the last day. Click **Revoke** to stop a link at once. Records that were already sent stay.

A link uses the form as it is published now. If you change the form and publish, all its links show the new form. You do not need new links.

### A limit for each day

Every link takes a limited number of submissions in one day, normally 200. It protects your table if somebody sends the form again and again. The day starts at midnight UTC.

- When the day is full, visitors read that the form has taken all the answers it can take today and that they should come back tomorrow. If somebody was typing at that moment, the text stays in the form.
- Every owner, and the person who made the link, gets one notification for that day.
- To change the limit of a link, write a new number in **Max per day** next to the link in the list and press Enter. It works at once. An empty box brings back 200.

Do you expect more than 200 answers in one day, for example after a mailing? Raise the number before you send the link.

### A password on a link

Whoever has the address can open a link. With a password they also need the password, for example when only one client should send the form.

1. Type it in **Password** before you click **Create link**. It needs at least 6 characters. Capital and small letters are different.
2. Send the password to your client in another way than the link, for example by phone.

The visitor sees a page that asks for the password, and nothing of the form, not even its name. It stays open in that browser tab for 12 hours.

For a link that exists, use the button next to it in the list:

- **Set password** or **Change password**: type the new one and click **Save**. It works at once. Whoever had the form open with the old password has to type the new one.
- **Remove password**: the link opens without one again.

The panel cannot show a password later, because it keeps only a fingerprint of it. In the list, a link with a password says **password**. If you forget it, set a new one.

After 5 wrong passwords, the visitor has to wait a minute, and longer each time. With **Require sign-in**, people sign in first and then type the password.

### The line under the form

On your own server, a small line stands under every public form: "Built on edablo by EDAB Automation", with links to the website, the source code and the licence. The licence of edablo requires it. Visitors see it on the form and on the page after sending; you see it in **Preview public form**.

With a [commercial licence](../support.md#commercial-licence-rollouts-and-other-matters) you may remove it: write the licence number in `.env` as `EDABLO_COMMERCIAL_LICENCE` and run `sudo docker compose up -d`. The line in **Settings > About** and on the sign-in page stays. On an installation that we host, public forms have no such line.

### A link for one record

People can also make a link from the menu of a row, if you switch on **Public form link (row menu)** under [Interactions](interactions.md#row-operations).

| Kind | What it does |
|---|---|
| Update this row | The visitor corrects exactly this record. You choose which fields they can change and which they only see. With a designed form they see a field they cannot change only if **Show on public form** is on for it. It normally works once. |
| Collect new rows | Every submission makes a new record. You can set fixed values that the visitor does not see. |

Choose a designed form, or pick the fields by hand. Such a link works 1, 3, 7 or 30 days.

## Are public links safe?

Anybody who has the address can use the link, so treat it like a key. This is what the server makes sure of:

- **Only the page of the form can send it.** Every open form gets a code from your server that works once, for this link, for 30 minutes. The browser solves a small calculation for it, which nobody notices. A program that only sends data to the address is refused. So is one that fills in every box, because the form has a box that people cannot see, and one that sends within 3 seconds.
- **People do not notice it.** There are no pictures to click. If somebody leaves the form open for longer, the page gets a new code by itself and nothing they typed is lost.
- **No other company is involved.** Your own server does all of this. Nothing is sent to Google or anyone else, and you need no key.
- **The address cannot be guessed.** It has a long random part. One address can be tried at most 30 times a minute from one connection.
- **Only the fields of the form.** Visitors can only write into fields that are on the form and not locked. If somebody sends another field, the whole submission is refused.
- **Locked and hidden fields.** Locked values are set by the server. Values of hidden fields are thrown away. Required fields and the rules of the fields are checked again.
- **A link that adds records can do no more than the person who made it.** If that person may no longer see the table or one of its fields, or their account is switched off, sending the form can fail: the visitor reads that it could not be saved. Make a new link from an account that has access.
- **A link for one record ends with its author.** If the account of the person who made it is switched off or deleted, or they may no longer see the table or one of the fields on the link, the link is dead at once: it does not open and it saves nothing.
- **A dead link tells nothing.** If it expired, was revoked or is used up, the visitor only reads "This link is not active."
- **The limit of uses is exact**, also when two people send at the same moment. A submission that fails does not count.

This stops simple programs, which send most of the spam. It is no proof that a person is there: a program that opens the page in a real browser can still send the form, slowly. The limit for each day is there for that case. To let in only the people you choose, set a [password](#a-password-on-a-link). If you need to know who writes, use **Require sign-in**.

A program of your own cannot send a public form either. Let it add records through the [API](../administration/api-access.md).

What visitors can and cannot do:

- They see the names of the fields and can fill in text, long text, email, URL, phone, number, rating, checkbox, date, duration, select and files.
- Links to other records and people fields cannot be filled in on a public form. On a link that updates one record, visitors see them only with [Show on public form](#fields-that-visitors-only-see). Locked fields with a value are not listed on a public form unless you turn on Show on public form; the value is still saved. Do not lock anything secret in a form that shows it.
- A default value with the signed-in person is not possible, because nobody is signed in.
- One answer can have at most 10,000 characters. If a text is longer, the form names the field and nothing typed is lost.
- They can send up to 5 files for each file field, with at most 10 MB each, and 6 files a minute. The server checks what a file really is, not only its name.

About updating a matching record:

- Only the fields that are on the form are written, also for people who are signed in.
- Anybody who knows the key value, for example an email address, can change that record. Use it only with fields that are not a problem to change.
- Empty boxes do not delete anything. The key itself is not changed. A required box must be filled, also when a record matches.
- The visitor does not learn if the record existed.
- On a public link, a value that must be unique and is taken gets the general answer that nothing could be saved.
- If two records have the same key value, nothing is changed and the visitor sees an error. Make the key field unique.

In the history of a record, the change stands under the person who made the link, with a note that it came from a public link. With **Require sign-in** it stands under the signed-in person.
