<!-- covers:  -->
# Health Centre

The Health Centre tells you that something in your panel is broken, and where. Examples: a formula reads a deleted field, a widget sorts by a field that is gone, an automation failed last night.

## Where you find it

Look for a warning triangle with a number in the top bar. It is there only while something is broken. No triangle means that nothing was found.

- Only people with the switch **Designer** see it, also in **Live**. An owner who wants to see it switches **Designer** on for their own account in [Users](users.md).
- It is hidden while you preview a role with **View-As**.
- It needs a wide screen. On a phone or a small tablet the triangle is not shown.

## What the colours mean

The triangle has the colour of the worst problem in the list.

| Colour | Meaning |
|---|---|
| Red | Something does not work, and the panel knows what: a field points at a deleted field, a page setting points at a deleted field, the last run of an automation failed, or a webhook was switched off. |
| Amber | A weaker sign: a field is broken but the name of the deleted field was not kept, or a webhook failed lately but is still on. |

## Read the list

Click the triangle. The panel **Health** opens. The problems are in groups:

| Group | What is in it |
|---|---|
| **Broken fields** | Formulas, rollups, counts and lookups that read a field which no longer exists |
| **Broken interface settings** | A filter, sort, group, colour rule, visibility rule, chart axis, Kanban stack or card field that points at a deleted field |
| **Automations** | Automations whose last real run failed, with the time. Test runs do not count. |
| **Webhooks** | Webhooks that could not deliver, with the number of failures |

Click a row to open where it can be fixed: the table, the page, a record with the broken layout, or the screen Automations or Webhooks. If you are in **Live**, the panel switches to **Designer** for you. Drag the bottom right corner to make the list bigger.

## Draft, Draft + Live, Publish

A broken interface setting has a small mark. It says which version of the page is broken.

| Mark | Meaning | What to do |
|---|---|---|
| **Draft** | Broken in what you are editing. Users do not see it yet. | Repair it in Designer. |
| **Draft + Live** | Broken in what you are editing and in what users see. | Repair it in Designer, then publish. |
| **Publish** | Already fixed in Designer. It is still broken for users. | [Publish](../designer/publishing.md). |

## Good to know

- The Health Centre reports. It does not repair anything by itself.
- A row disappears after the repair. For an automation this means after the next successful run.
- It does not find settings that work but are wrong, for example a filter that nobody wanted.
- Owners also get a message under the bell about a new problem: [Configuration problems](account.md#notifications).
- To see the problems of one table, use [Dependencies](../database/editor-tools.md#dependencies-of-a-table).
