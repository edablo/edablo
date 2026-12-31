<!-- covers: screen:ai, screen:ai_proposals -->
<!-- settings: pages/AiSettingsPage.jsx, pages/AiProposalsPage.jsx, pages/AiProposalPage.jsx, components/assistant/AssistantProfileForm.jsx -->
# AI

AI can fill fields, build filters from a sentence, write formulas and the text of a record card, answer questions about your data and prepare new pages. This chapter is for the owner, who switches AI on, and for designers, who review what AI prepared. How to talk to the assistant is in [AI assistant](ai-assistant.md).

Everything is **off** until the owner turns it on. A self-hosted installation uses its own key: see [Integrations](integrations.md#ai).

On your own server you can also build a table that learns overnight from what your people write: see [Let AI learn from your data overnight](ai-learning.md).

## Who may use what

| AI feature | Who |
|---|---|
| Filter from a sentence, text help, filling fields, Ask in a table | Every signed-in person, where the designer put it. It uses only data this person may see. |
| Data assistant ("Ask about your data") | Owners and designers. Everybody, if **Data assistant for all users** is on. |
| Help with formulas, [the text of a record card](../record-card/text.md#let-ai-write-the-text), automations from a description, building with the assistant | Owners and designers |
| Settings on this page | Owner only |
| Review of AI proposals | Owners and designers |

## Settings

Open **Workspace → AI**. Only the **owner** can open it. Changes of the switches and budgets are stored with **Save**.

![AI settings](../../../screenshots/screen-ai.png)

The first line shows the budget of the month: the AI credits set for your company, or in a self-hosted installation the estimated cost against the limit set on the server.

### AI features

| Setting | What it does | Default |
|---|---|---|
| **AI features are available in this workspace** | The main switch. Off refuses every AI request, also those already built into widgets and fields. | Off |
| **AI may propose high-risk structure changes** | Allows proposals that change the type of a field or delete a field or a table. Each one is a separate proposal. A person confirms it by typing the name, and a backup is made first. | Off |
| The owner's designer connector may apply them itself | Works only together with the switch above. A connector with a designer token of an **owner** may then apply such a change, but only after a person approved it on the proposal's page with **Approve for the assistant** (the name typed; good for 15 minutes and one apply). A yes in the chat is not enough: an assistant cannot approve its own proposal. Tokens of other designers still need this panel. | Off |
| **The owner's designer connector may change who sees a table or a field** | A connector with a designer token of an **owner** may then change [who sees a table](permissions.md#close-a-whole-table) and who may see or edit [a field](permissions.md#close-fields). Giving more people access always waits for the owner's click on **Approve for the assistant**. Taking access away is done after your yes in the chat. When this is off, the assistant can still prepare such a proposal and you apply it on its page. Works without the two switches above. | Off |
| **Data assistant for all users** | Everybody who is signed in can ask the assistant about the data. It reads only what that person may open, and it uses the same budget. | Off |

### Daily budgets

A budget protects you from surprises. **0** means no limit. All limits count at the same time, and the day starts again at midnight. A request over the limit is refused, not shortened.

| Setting | What it counts | Default |
|---|---|---|
| **Calls per day** | All AI requests of the workspace | 0 |
| **Tokens per day** | The amount of text read and written by AI. One token is about four letters. | 0 |
| **Calls per day, per user** | Requests of one person | 0 |

**Daily budgets** stand beside the monthly budget. At 80% and at 100% of the monthly budget the owner gets an e-mail. At 100% AI pauses until the next month.

### Company profile

**Company profile** is a short text that the assistant reads at the start of each conversation. It then uses your words. It has its own button **Save profile**.

| Setting | What to write | Limit |
|---|---|---|
| **Industry** | The closest match. **Not set** tells the assistant nothing. | One choice |
| **About the company** | What you sell, to whom, how a day goes. "We rent building machines to small builders. Drivers deliver in the morning." | 1200 characters |
| Your vocabulary | Words an outsider would not understand, with their meaning. "Wet hire: rental with a driver". **Add term** adds a line, **Remove term** deletes it. | 30 terms |
| **Hints for the data assistant** | Where to look for what, one hint per line. "Open damage: table Service orders, Status is not Done, Kind is Damage repair" | 1500 characters |

![Company profile for the assistant](../../../screenshots/admin-ai-profile.png)

Do not write secrets here. Every answer may use this text.

## AI proposals

AI never changes your pages or tables by itself. It prepares a proposal and a person decides. Open **Workspace → AI proposals**. It is open to the owner and to designers. The number in the menu shows how many wait. The button **Assistant** in the top bar shows the same number. If proposals were already waiting when you open the panel, one message tells you, with the button **Review**.

![AI proposals](../../../screenshots/screen-ai-proposals.png)

| Tab | What is there |
|---|---|
| **Waiting** | Nobody has decided yet |
| **Needs attention** | Applying stopped in the middle or failed |
| **Applied** | Somebody accepted it and it was written |
| **Rejected** | Somebody said no |
| **Undone** | Was applied and taken back |
| **Superseded** | A newer proposal replaced it |
| **All** | Everything. Finished proposals are deleted after 12 months. |

**Source** shows proposals from one place: **Any source**, **Connector (MCP)** (Claude or another connector), **Panel** or **Assistant**.

### Review a proposal

1. Click a proposal in **AI proposals**. Its page opens with the title **AI proposal —** and a short summary.
2. Read **What will change**. For pages you see the page before and after, also as a role.
3. Read **Impact — what this does to data** and **Before you apply**, if they are shown.
4. Apply or reject.

![Review of one AI proposal: two tiles for the page Invoices](../../../screenshots/admin-ai-proposal.png)

| Part or button | What it does |
|---|---|
| **Low risk** or **Medium risk** | How the AI itself rates the change. It is a hint, so read the changes anyway. |
| **High risk** | Set by the panel when data could be lost, for example when a field type changes or a field or table is deleted, or when more people would see or edit something |
| **Before you apply** | Warnings, for example that the page changed since the proposal was made |
| Apply to draft | Writes the change. New tables and fields exist at once. Page changes go to the draft, and users see them after you [publish](../designer/publishing.md). |
| Apply this change | The button for high risk. First **Type the exact name** of the field or table. The server makes a backup of the data, then applies. No publishing is needed. A change of who sees a table or a field has the same button, without a name to type and without a backup. |
| Reject | Says no. The field **Why?** is optional and says **(optional — the AI gets this as feedback)**. It reads your words and can do better next time. |
| **Open the page** | Goes to the page in question |

### A whole small app in one proposal

When you ask for something that needs several things, the AI puts them into one proposal: new tables, their fields, links between them, a page, its menu entry and a few example records. You approve once.

| Part or button | What it does |
|---|---|
| **One proposal:** | The line under the summary counts the whole, for example "2 new tables, 9 fields, 1 page, 5 example records" |
| **What will change** | Every part on its own line, in the order it will be made |
| **Take out** (**Take this part out of the proposal**) | Removes one part before you apply. The button is grey when a later part needs it, and the line **Stays in:** says which part |
| Preview of a new page | A page on a table that does not exist yet has no picture before you apply. The page says so and lists its widgets. After applying, the preview is there |

Everything is checked before anything is written: names, field types, links, your rights and the record limit of your plan. If one part fails while applying, everything this proposal already made is taken back and the proposal says which step failed and why. Nothing that existed before is touched.

**Undo** takes the whole back in one click, also the example records. If somebody has added records to a new table or edited an example record, nothing is undone and the page says why. Delete such a table yourself in **Databases** if it should go.

A new page arrives as a draft. Publishing stays your decision. Deleting a field, changing a field type and automations are never part of such a proposal.

### Who sees a table

An AI can propose to open or close a table for roles. Only the owner can ask for it and apply it. One proposal can cover several tables, or a new table together with its page. For each table the proposal says:

- who sees it before and after
- which roles newly see it, or no longer see it, and how many people have them
- how many records the table has
- which hidden fields and record limits stay in force

The same works for one field: who may see it, who may edit it, and who may add options or linked records in it.

Nobody gets more access without your click. In the panel you click **Apply this change**. For an assistant in a chat you click **Approve for the assistant**: once for the whole proposal, good for 15 minutes and one apply.

The change works at once. Pages in the same proposal go to the draft and need [publishing](../designer/publishing.md). If somebody changed the access after the proposal was made, it is refused and the AI makes a new one. **Undo this proposal** brings the former access back. When that opens a table again, only a person can do it, not the assistant.

Which roles see a page, a tab, a section or a widget is part of the draft. A proposal that changes it says so, for example "Page "Orders": who sees it: every role (before: Office). NEW after Publish: Driver". It works for your team when you publish.

### After applying

| Button or part | What it does |
|---|---|
| **Undo this proposal** | Takes the change back. Rows that people added to a new table are protected: then it is not removed. Work done after the proposal is never overwritten. A record edited since keeps its values. An option that records use now stays in the field. After a field type change, only cells nobody edited since get their earlier value back. Above the button you see, per field, how many cells go back and how many edited cells are kept. |
| **Last attempt** | Shows what worked and what failed |
| **Undo the applied steps** | After a failure: takes back the part that worked |
| **Apply the rest** | When the server was busy and only the first steps were saved: runs the steps that were not sent. The line above the button says how many were saved and how many were not. One Undo then takes back all of them. |
| **Apply again** | After a failure where no finished steps are on record: runs the whole proposal again from the first step. You tick a box to confirm that you checked the data. |
| **Release** | Frees a proposal that hangs in "being applied" for more than 10 minutes, for example because a browser was closed. Check the data before you apply again. When every step is in the data, the panel closes the proposal as applied by itself after about a minute, with Undo. |
| **Download backup** | High risk only: the saved data as a file |
| **Why it was closed** or **Why it was rejected** | The reason somebody wrote, or why the panel closed it |

- Ctrl+Z and **Undo** at the top of the panel do the same as **Undo this proposal**, and the proposal then reads as undone. There is no Redo after it: ask for a new proposal. When this Undo is refused, for example because a record was edited since, the panel says why, and the next Ctrl+Z goes on to your earlier change. Designers get a button **Open proposal** there. When the server did not answer, the step stays, so you can press Ctrl+Z again.
- Deleted tables and fields also go to the trash. The date until which you can bring them back stands there.
- A backup for a high-risk change holds up to 20,000 rows. A larger table is refused: make a [snapshot](snapshots.md) and change it by hand.
- Only one change of the structure can run in a workspace at a time. If another one is running, the panel refuses yours and names it. Apply yours when it has finished.
- You cannot apply while you preview a role with **View-As**. Return to Designer first.
- Every applied change stands in the history under the person who applied it.

### Changes to records

The data assistant can also propose a change to a record, for example a new status. You accept these in the chat itself, not here: see [AI assistant](ai-assistant.md#let-it-change-a-record).

## What leaves your server

AI runs at Anthropic. The text of the request and the data needed to answer it are sent there, and nothing else. If you may not send certain data to an outside service, hide those fields from the roles that use AI, or keep AI off.
