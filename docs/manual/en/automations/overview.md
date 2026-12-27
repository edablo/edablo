<!-- covers:  -->
<!-- settings: pages/AutomationsPage.jsx, components/automations/AutomationRow.jsx, components/automations/AutomationEditor.jsx, components/automations/GenerateDialog.jsx, components/automations/GraphView.jsx -->
# Automations: overview

An automation is a chain: one **trigger** starts it, and then **actions** run one after another. Use it for work that a person would do the same way each time.

Examples at Northfield Rentals:

- A booking gets the status Returned: add a check of the machine.
- Every day at 7: send Office a mail with the number of unpaid invoices.
- Another program calls edablo: add a customer.

The owner and people with the switch **Designer** can open **Workspace → Automations**. Other roles cannot. An automation itself has no role: it can read and write everything. Changes in the history carry the name of the automation, so give it a clear name.

## The list

![Automations screen](../../../screenshots/screen-automations.png)

The screen **Automations** shows one line for each automation, with what starts it and what it does.

| Control | What it does |
|---|---|
| **Refresh** | Reads the list again |
| **New automation** | Opens the editor with an empty automation |
| **Generate with AI** | Makes a draft from a description, see [below](#build-with-ai) |
| Click a line | Unfolds it: **Trigger** and **Actions**. **No trigger set yet** and **No actions** show what is missing. |
| **Pause automation (keep it, stop running)** | Stops it. Events that happen meanwhile are not repeated later. |
| **Resume automation** | Starts a paused one again |
| **Edit** | Opens the editor |
| **History** | Opens the [runs](runs.md) |
| **Delete** | Asks first. **Yes, delete** removes it for good, **Cancel** keeps it. |

| State | Meaning |
|---|---|
| **Draft** | Never published. It does not run. |
| **Live** | Published, it runs at each trigger |
| **Paused** | Somebody stopped it |
| **Disabled** | It was switched off by the system, usually after many failures. Repair it and publish again. |

The line uses short names for what is inside. They are the same steps as in [Actions](actions.md):

| In the list | Step |
|---|---|
| **On a schedule**, **On incoming webhook**, **When a watched field changes**, **Started by hand** | Kinds of [triggers](triggers.md) |
| **Create row**, **Update row**, **Delete row** | Change one row |
| **Create many rows**, **Update many rows** | Change a list of rows |
| **Get row**, **List rows**, **Aggregate**, **Read a CSV file** | Read data for the next steps |
| **HTTP request**, **Send email**, **Send email (edablo)**, **Slack message** | Send something out. In the list of automations the mail step has a letter icon, the HTTP request a plug icon. A Slack step can only come from an older automation, the editor does not offer it. |
| **Router**, **Loop**, **AI agent**, **Start automation** | Branches, repeat for each item, ask an AI model, start another automation |

## Build your first automation

When a booking becomes Returned, add a row in Service orders, so that the workshop checks the machine.

1. Click **New automation** and type a name at the top.
2. Press **Add trigger** and choose "Rows are updated". Choose the table Bookings.
3. Press the plus below and choose the step Router. Build the condition Status is Returned.
4. Inside this branch add "Create a row", table Service orders. Set Equipment from the trigger row, Kind to "Interval service" and Status to "Planned".
5. Click **Save draft**.
6. Click **Test run**, change one booking to Returned, and look at the result.
7. Click **Publish**. Now it runs.

![A finished automation as a graph](../../../screenshots/auto-editor-graph.png)

**Why the condition?** "Rows are updated" starts after each change in the table, not only after a change of the status. This automation would add a second check if somebody edits the same booking later. To prevent that, add a checkbox "Check created" to Bookings, let the automation also tick it, and add "Check created is not checked" to the condition.

## The editor

| Control | What it does |
|---|---|
| Name | The name in the list and in the history of records |
| **Graph view** | Shows the steps as boxes with lines. You can zoom in and out. This is the default. |
| **Steps view** | Shows the same steps as a list from top to bottom, better on a small screen |
| **Test run** | Waits up to 5 minutes for a real event and runs the saved draft once. **stop** ends the waiting. With a Periodic or Manual trigger the button is **Run now** and starts at once. See [Runs](runs.md#test-run). |
| **Save draft** | Stores your work. A live automation goes on with the published version. |
| **Publish** | Makes the saved version live. Needs a trigger and complete steps. Wait a moment before you expect the first run. |

### In the graph

| Control | What it does |
|---|---|
| **Trigger** | The first box. Click it to change its settings. |
| **Add action** or **Insert a step here** (plus on a line) | Adds a step at this place |
| **Rename this step** | Gives the step its own name. Enter stores, Esc cancels. Names help when you pick values later. |
| **Delete step** | Removes the step. A loop and a router must be empty first: **Remove the steps inside the loop first**, **Clear the actions in its branches first**. |
| **This run** | After a run each box shows its result, so that you see where it stopped. Click a box: this part of its settings shows what the step read or wrote. |

### Branches and loops

| Control | What it does |
|---|---|
| **Conditional branches** | The box of the Router |
| **If** | One branch with its condition and its own steps |
| **Add branch** | Adds one more condition. They are checked from top to bottom, and the first that fits runs. |
| **Otherwise** | Runs when no condition fits. It may stay empty. |
| **Remove branch** | Removes one branch. If it has steps, you see **Remove this branch’s actions first**. |
| **Remove branches** | Removes the whole Router |
| **For each item** | The steps of a loop stand inside this frame |
| **Trigger row** | In a condition: the row that started the automation |

Branches do not join again. Steps that must always run belong before the Router. More in [Actions](actions.md#router).

## Build with AI

Available when the owner switched [AI](../administration/ai.md) on.

1. Click **Generate with AI**.
2. Describe when it starts and what it does, with the names of your tables. From 3 to 2000 characters. Example: "When the status of a booking changes to Returned, create an interval service for the same machine in Service orders."
3. Click **Generate** to get a proposal.
4. Read it. **When** is the trigger and **Do** the actions. Yellow notes say what it could not do.
5. Accept it. It opens in the editor as a draft. Check it, test it, publish it yourself.

![A proposal made from a description](../../../screenshots/auto-generate.png)

It knows these steps: rows created, updated or deleted, a schedule, create, update and delete a row, send an email, an HTTP request and conditions. Loops, reading steps and the incoming webhook you add by hand. At most 12 actions and 5 branches.

## Good to know

- An automation sees the new values of a row, not the old ones. "Changed from Out to Returned" cannot be checked. Use a helper field, or a [webhook](../administration/webhooks.md), which sends both.
- Avoid circles: automation A changes a table that starts B, and B changes the table that starts A. Always add a condition that becomes false after the change.
- Automations run on the server. Nobody needs to have the panel open.
- A failed automation also appears in the [Health Centre](../administration/health-center.md).
- If one step fails, the run stops there. Steps before it stay done.
- Your automations are part of [My copy](../administration/my-copy.md#automations-after-a-move), without the keys and secret addresses that edablo recognises in them. Restored on another server, they come in switched off.
- After you delete a field or table, look at the automations that use it. [Dependencies](../administration/databases.md) of a table shows them.
