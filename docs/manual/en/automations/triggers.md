<!-- covers:  -->
<!-- settings: components/automations/TriggerCard.jsx -->
# Triggers

The trigger starts the automation. Each automation has exactly one. Choose it with **Add trigger** in the [editor](overview.md#the-editor). The owner and designers can set it.

| Trigger | When it starts | What later steps get |
|---|---|---|
| **Rows are created** | Rows were added to the table: by a person, a form, an import, the API or another automation | The new rows |
| **Rows are updated** | Any field of a row in the table changed | The rows with their new values |
| **Watched fields change** | The value of one of the fields you chose changed | The watched fields and the row ID |
| **Rows are deleted** | Rows were deleted | The deleted rows with their last values |
| **Periodic trigger** | On a schedule | Nothing. Read the data with a step. |
| **HTTP trigger** | Another program calls a web address | The data that was sent |
| **Manual trigger** | You press **Run now**, or another automation starts it | Nothing. Read the data with a step. |

![Choosing a trigger](../../../screenshots/auto-trigger-menu.png)

## Rows are created, updated, deleted

| Setting | What it does | Default |
|---|---|---|
| **Table** | The table to watch. Choose it at **Select a table**. | None, required |

- They look at all fields. If only some fields matter, use [Watched fields change](#watched-fields-change).
- An import or a bulk edit can bring many rows in one start. A value of the trigger row is then the value of the **first** row. Use [Iterate on items](actions.md#iterate-on-items) to handle each of them.
- A person who fills in a new record slowly starts "created" with an almost empty row, and then "updated" several times. Let a status start the work, for example Status is Out.
- If a step writes to the table the trigger watches, the automation starts itself again, for each row it writes. The editor shows a warning above the steps. Several runs then work at the same time, and a row can be done twice. Use [Watched fields change](#watched-fields-change) and watch only fields that no step writes.

## Watched fields change

Like "Rows are updated", but only for the fields you choose. Use it when an automation also writes to the same table: a change it makes in another field does not start it again.

| Setting | What it does | Default |
|---|---|---|
| **Table** | The table to watch | None, required |
| **Watched fields** | A change in any of these fields starts the automation. If you choose none, it never starts. | None, required |

- Later steps get only the watched fields and the row ID. For the other fields add [Get single row](actions.md#get-single-row).
- Another table clears the choice of fields.
- A new row does not start it. Use "Rows are created" for that.

## Periodic trigger

| Setting | What it does | Default |
|---|---|---|
| **Every** | Minute, Hour, Day, Week or Month | Day |
| **On** (for Week) | The day of the week | Monday |
| **On day** (for Month) | The day of the month, 1 to 31 | 1 |
| **At hour** | 0 to 23. Shown for Day, Week and Month. | 0 |
| **At minute** (for Hour) or **Minute** | 0 to 59. Not shown for the choice Minute. | 0 |

Example: Every Day, At hour 7, Minute 30 runs at 7:30. The hour counts in the **Time zone** shown under the settings. It is UTC until you change it: press **Use** with the name of your own zone next to it. To try it without waiting, press [Run now](runs.md#test-run).

![A daily schedule](../../../screenshots/auto-trigger-periodic.png)

## HTTP trigger

The automation starts when a program sends a `POST` to its address.

1. Choose **HTTP trigger**. Click its box to open the settings.
2. **Webhook URL** shows the address. **Copy URL** puts it on the clipboard. If there is no address yet, click **Save draft** once.
3. Enter it in the other program. Send the data as JSON.
4. To try the draft, press **Save draft** and **Test run** and send the data to the address with `?test=true` at its end. Without that ending only the published automation answers.
5. In later steps the data is under "Request data". After the first call every value also stands in Variables by its name, under "Data of the last call".

On your own server the address is the panel's own, for example `https://panel.example.com/api/webhooks/…`. It works for every program that can open your panel. The rest of the database service stays closed to the outside. A message may have at most 2 MB, and one automation takes 120 calls a minute; more are answered with the code 429.

![The address of an incoming webhook](../../../screenshots/auto-trigger-http.png)

**Whoever knows the address can start the automation.** There is no sign-in: the long code in the address is the secret. Treat it like a password, give it only to the program that calls it, and check the data with a condition before you write it into a table. To replace an address that became known, make a new automation.

## Manual trigger

The automation has no event of its own. It starts in two ways:

- You press **Run now** in the editor. This runs the saved draft once.
- Another automation starts it with the step [Start another automation](actions.md#start-another-automation). This runs the published version.

It has no settings.
