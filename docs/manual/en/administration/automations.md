<!-- covers: screen:automations -->
# Automations

An automation does something on its own when your data changes, on a schedule, or when another program calls. Open **Workspace → Automations**.

![Automations screen](../../../screenshots/screen-automations.png)

## Who can use it

The owner and people with the switch **Designer**. It cannot be given to another role.

**An automation runs without a role.** It reads and writes all tables, fields and rows, also those that its author cannot see in the panel. What this means for your data is in [Permissions](permissions.md#automations-and-webhooks-have-no-role).

## Where to read more

| Chapter | What is in it |
|---|---|
| [Overview](../automations/overview.md) | The list, the editor, drafts and publishing, a first automation step by step, building with AI |
| [Triggers](../automations/triggers.md) | What can start an automation |
| [Actions](../automations/actions.md) | Every step with every field, conditions and loops |
| [Formulas](../automations/formulas.md) | Values from earlier steps, all functions |
| [Runs](../automations/runs.md) | Test, history and repair |

A webhook sees the old values of a row. An automation sees only the row as it is now. See [Webhooks](webhooks.md).
