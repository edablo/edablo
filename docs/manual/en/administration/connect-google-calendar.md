<!-- covers:  -->
# Connect Google Calendar through n8n

*[Polski](../../pl/administration/connect-google-calendar.md) · [Deutsch](../../de/administration/connect-google-calendar.md) · [Español](../../es/administration/connect-google-calendar.md) · [Italiano](../../it/administration/connect-google-calendar.md)*

This chapter is one complete example. Your appointments in edablo and one Google calendar stay the same, in both directions. Change a record in edablo, and its event in Google changes. Move, rename or remove the event in Google, and the record follows within about a minute.

It is an example to copy, not a switch in edablo. [n8n](https://n8n.io) does the work with one workflow: [n8n-google-calendar.json](../../../examples/n8n-google-calendar.json). There is no password inside.

You need a [self-hosted edablo](../../../../selfhosted/README.md), your own n8n and a Google account. What we tried, and what not, is under [What was tested](#what-was-tested).

## What goes where

| You do this | This happens |
|---|---|
| Add a record with a start | A new event in Google |
| Change title, start or end in edablo | The event changes |
| Move or rename the event in Google | The record changes, only in the fields that differ |
| Make the event all-day in Google | The record runs from midnight to midnight. The other way round it works too. |
| Remove the event in Google | **The record stays.** `Google note` says when the event was removed. You can choose to delete the record instead, see [Keep or delete the record](#keep-or-delete-the-record). |
| Empty `Google note` | The event comes back |
| Delete the record in edablo | The event is removed from Google |
| Add an event in Google by hand | It stays in Google. No record is made. |

- A record without a start gets no event. Without an end, the event lasts one hour.
- Only title, start and end go to Google. Think about what stands in the title, for example names of patients.
- A colour or a description that you add in Google stays there.
- The workflow invites no guests and asks Google to send no mails.

## Before you start

**The table.** It needs four fields. The names can be different, see [Your own fields](#your-own-fields).

| Field | Type |
|---|---|
| `Title` | Text |
| `Start`, `End` | Date with time |
| `Google note` | Text |

**The calendar.** Make a new, empty calendar in Google. In its settings, under **Integrate calendar**, copy the calendar ID.

**A token for n8n.** Run this on the server. The token is shown once and works with the rights of the person whose e-mail you write at the end. That person must be able to see and change all four fields. More in [API access](api-access.md#personal-tokens).

```
docker compose exec panel edablo api-token "Google Calendar" office@example.com
```

**A secret.** Make one up with `openssl rand -hex 32`. If your buttons call n8n already, take the `N8N_WEBHOOK_SECRET` from `.env`.

## Set up the workflow

1. In n8n make a new workflow, open the menu **…** next to its name and choose **Import**, then the file.
2. **Settings**: write the address of your panel, the number of the table, the calendar ID and your time zone, for example `Europe/London`.
3. **Changed in edablo**: make a new **Header Auth** credential. Name: `X-EDABLO-Secret`. Value: the secret.
4. **Read the record** and **Write to edablo**: a new **Bearer Auth** credential with the token.
5. **Changed in Google** and **Removed in Google**: write the calendar ID in both and choose your Google Calendar credential. n8n explains [how to make it](https://docs.n8n.io/integrations/builtin/credentials/google/oauth-single-service/).
6. **Read the event** and **Write to Google**: the same Google credential.
7. Click **Publish**. Open **Changed in edablo** again and copy the **Production URL**. n8n starts to watch Google about a minute after you publish, so make your first test there a little later.

## Let edablo call n8n

**After every change: a webhook.** In [Workspace → Webhooks](webhooks.md) add a webhook on your table:

1. **URL**: the Production URL. **Method**: **POST**.
2. Events: **Rows created**, **Rows updated** and **Rows deleted**. For **Rows updated** choose the four fields, so that other changes send nothing.
3. **Custom headers**: name `X-EDABLO-Secret`, value: the secret.

**Or by hand: a button.** Add a [button](../record-card/buttons.md) with the action **Run webhook (n8n)** and the Production URL. The server needs two lines in `.env` for it, see [Integrations](integrations.md#n8n). A button sends one record when somebody presses it. It cannot report a deleted record.

Records that are already in the table are not sent by themselves. Change them once or press the button.

## Good to know

- After you remove an event in Google, wait for the note, or until the record is gone. If the record is sent before that, for n8n it is a change in edablo and the event comes back.
- One change makes one or two runs in n8n. The second one finds both sides equal and writes nothing. So there is no endless loop.
- Use the calendar only for this table. Do not change events of this workflow into repeating ones.

## Keep or delete the record

Open the node **Compare**. Right under `FIELDS` stands `REMOVED_IN_GOOGLE`. It says what happens to a record when its event is removed in Google:

| Value | What happens |
|---|---|
| `'note'` | The default. The record stays and gets the note. |
| `'delete'` | The record is deleted in edablo. |

Click **Publish** again after the change. Any other value stops the workflow with an error, and nothing is written.

Before you choose `'delete'`:

- **More than 5 at once are not deleted.** If more than 5 events are removed in one run, for example because somebody cleared the calendar, no record is deleted. Each gets the note instead. n8n looks once a minute, so events that you remove slowly, a few each minute, do delete their records. The number is `MOST_DELETED`.
- **Moving counts as removing.** Google reports an event that you move to another calendar as removed from this one.
- A record that already has a `Google note` stays.
- **The token needs the right to delete.** The token of an owner or a designer has it. For any other person, **Delete** must be switched on in a table or on a button of this table that the person can open, see [Permissions](permissions.md#api-and-tokens).

**Bring a record back.** The panel has no list of deleted records. The record stays in the trash of the database for 30 days, unless the person who runs your server set another time (`BASEROW_TRASH_HOURS`). An owner can fetch it from there:

1. In n8n open the run and the node **Compare**. `row` is the number of the record.
2. Sign in to edablo as an owner, open the console of the browser (F12) and run this with the number of your table and of the record:

   ```
   fetch('/api/trash/restore', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ table_id: 12, row_id: 345 }) }).then((r) => r.json()).then(console.log)
   ```

3. The answer `restored: true` means that the record is back, with its old number. Change it once or press your button, and its event comes back too.

## Your own fields

Open the node **Compare**. The list `FIELDS` at the top says which field is which. On the right stand the names in your table.

## What was tested

On 26 December 2026 with n8n 2.45.7 and a real Google calendar in the time zone Europe/Warsaw: everything in the table above (with `'note'`), dates in winter and in summer time, and the number of runs after a change.

- The changes in Google were made through Google's programming interface, not with the mouse.
- With the real Google calendar, edablo called n8n with the button. In a second test on the same day, on a fresh self-hosted edablo with n8n 2.50.18, the table webhook sent created, changed and deleted records by itself. All three arrived within two seconds. Google was simulated in that second test.
- `'delete'` was added later on the same day and tested with a simulated Google and a real table in edablo: one record, five and six at once, a wrong value, bringing a record back, and that no further change follows. That Google reports a removed event was proven before, with the real calendar. n8n itself, version 2.50.18, ran the workflow in this test.
- Moving an event to another calendar in Google was not tried.
- A change on both sides within the same minute was tried only with a simulated Google. There the value from edablo stayed when edablo called first.
- Not tested: repeating events, several calendars, and emptying the start of a record that already has an event.
