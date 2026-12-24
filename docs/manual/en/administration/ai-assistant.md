<!-- covers:  -->
<!-- settings: components/assistant/AssistantButton.jsx, components/assistant/AssistantPanel.jsx, components/assistant/ThreadList.jsx, components/assistant/ChatFileChips.jsx, components/assistant/DataProposalCard.jsx, components/assistant/ProposalCard.jsx, components/OperatorPanel.jsx -->
# AI assistant

The assistant answers questions about your data and helps designers to build. You write in your own words, in any language. Press the button **Assistant** at the top, or **Ctrl+.** on the keyboard.

The button is there only when the owner switched AI on: [AI](ai.md). Owners and designers have it then. Other people have it when **Data assistant for all users** is on.

![The assistant answers a question about deliveries](../../../screenshots/admin-assistant-ask.png)

## The panel

| Control | What it does |
|---|---|
| **Assistant mode** | **Ask** (questions about data) or Designer (building, for owners and designers) |
| **Conversation history** | Your earlier **Conversations**. Only you see them. An unnamed one is called **Untitled conversation**. **Delete conversation** removes one for good. **Back** returns. |
| **New conversation** | Starts empty. Use it for a new topic: it is faster and cheaper. |
| **Drag to resize** | Pull the left edge to make the panel wider. The browser remembers the width. |
| **Close (Esc)** | Closes the panel. The conversation stays. |
| **Send** or Enter | Sends. Shift+Enter makes a new line. |
| **Stop** | Stops the answer |

The panel **AI assistant** shows at the bottom how much of today's limit and of the monthly budget is used. After a break of 30 minutes it starts a new conversation by itself. The old one is in the history. When you change the topic it may offer **Start new conversation**. **Dismiss** hides the offer.

## Ask about your data

The mode **Ask about your data** reads records and answers. It links the records it used, so that you can check. If a link says "This table has no record layout yet", a designer must first make a [record card](../record-card/overview.md) for the table.

Good questions:

- "Which bookings end this week and have no paid invoice?"
- "How many damage reports did we close in May, by kind?"
- "What did we agree with Stonebridge Builders, according to the comments?"

What it may read:

- Only tables, fields and rows that you can open yourself. A driver gets answers from the driver's rows.
- It always keeps to the rows that lists on your pages show. So it may know less than you find by hand.
- The owner's question is answered from all data.

It cannot send mails or change tables. It can propose a change to a record, the same change in many records, a copy, a deletion, a change of files or a comment. You decide on each one. It can also show you a button of a record. You press it.

### Let it change a record

Ask for it: "Set booking BK-2026-2001 to Returned." The assistant shows a card with the old and the new value. Nothing is changed yet.

| Button | What it does |
|---|---|
| **Apply** | Writes the change in your name. Your rights are checked as always. |
| **Reject** | Throws the proposal away |
| **Undo** | Takes an applied change back. When it fails, for example without a network, you can press it again |
| **Undo what was applied** | After a failure in the middle: takes back the part that worked |

One card holds at most 10 changes (20 when it deletes records). If a value changed since the card was made, the card tells you. The history of the record shows your name with the note that AI was used.

The assistant refuses what you could not do by hand, and says why: fields that you may only read, formulas and other computed fields, records that you cannot open, and new records where no page in your menu lets you add one.

### Change many records at once

"Set all bookings of June that are still open to Closed." The assistant finds the records and makes one card for all of them. The card says how many records it changes, names the first ones, and shows what they hold now and what they will hold.

- One card writes the same values into at most 200 records. For more, apply the first card and ask for the rest.
- You need a page that gives you **Bulk edit** for this table. Without it the assistant can still change records one by one, at most 10 on a card.
- Records that hold the value already are left out. The card counts them.
- All records are changed or none. When one of them was changed, renamed or deleted after the card was made, nothing is changed and the card names it. Ask again for a new card.
- **Undo** gives every record its own earlier value back. Records that somebody changed meanwhile stay as they are. The card names them and says why. This works for every type of field you can fill in, also tags, links and people.
- A field whose value nobody can read, for example a password, is refused. Change it on the record.
- Nobody gets a notification, also not a person who becomes responsible for a record. This is the same when you change many records in a table yourself.

### Let it duplicate a record

"Make a copy of booking BK-2026-2001." The card names the record. The copy is made as the record is when you click **Apply**, with its links and files. You need a page that lets you duplicate records of this table.

Fields that you may see but not edit stay empty in the copy. The card lists them. To change something in the copy, apply first, then ask for the change.

**Undo** deletes the copy. When somebody edited the copy meanwhile, it stays. If your role may copy or add records here but not delete them, there is no Undo. The card says so before you click **Apply**.

### Let it delete records

"Delete the three test bookings." The assistant shows a red card with the name of every record. Nothing is deleted until you press **Delete**.

- One card deletes at most 20 records. A deletion never comes together with other changes.
- You need a page that lets you delete records of this table.
- If a record on the card was renamed or deleted meanwhile, nothing is deleted and the card says why.
- The records go to the trash. **Undo** brings them back with their links. If you are not the owner, you can do this within 24 hours. The owner can also restore them under [Recovery](snapshots.md#recovery).

### Let it change files

- "Copy the photos from damage report 12 to booking BK-2026-2001."
- "Remove old-contract.pdf from this customer."
- "Rename scan001.pdf to Contract 2026."
- "Put the signed contract first."

The card names every file, the record it comes from and the record that gets it. **Apply** and **Undo** work as for any other change.

- A new name keeps the ending of the file, such as .pdf. When you name only some files for the new order, the others follow.
- Files that are already in the record stay. The same file is not added twice; the card says which ones are already there.
- You must be able to open both records and to edit the file field that changes. A limit of files per field is kept.
- The files are taken as they are when you click **Apply**. If a file is no longer in the first record, nothing is changed and the card says so.
- Removing a file from one record leaves it in the others.
- When somebody changed the files of the record after **Apply**, **Undo** does not overwrite that. It tells you.

### Attach a file in the chat

Press the paperclip **Attach files**, drop files on the panel or paste them. Then say where they go: "Add these photos to damage report 12." The card shows the files and the record. Only **Apply** puts them there.

- One message takes at most 10 files. The size limit is the same as in a file field. **Remove the file** takes one out before you send.
- The assistant sees the name, the type and the size of a file. It does not read what is inside.
- You can use the paperclip when you may edit a file field somewhere.
- Only you can use the files that you attached.

### Read and write comments

"What was said about booking BK-2026-2001?" The assistant reads the comments of a record that you can open. It reads the newest 50 or fewer, and says when there are older ones.

It can also write a comment, answer one, and mark one as resolved or open again:

- "Comment on damage report 12 that the glass is ordered."
- "Tell Anna in a comment that the van is back."
- "Answer that comment: yes, on Friday."
- "Mark Anna's comment as resolved."

The card shows the whole text and who gets a notification. The comment is posted in your name.

- A person gets a notification only when the comment mentions them. Such a comment always has a card of its own. A newer card for the same people on the same record replaces the open one.
- Somebody who cannot open the record gets no notification. The card names them too.
- **Undo** removes the comment. It does not take the notification back.
- When somebody edited or answered the comment meanwhile, **Undo** leaves it and tells you.

### Press a button of a record

A record card can have [buttons](../record-card/buttons.md), for example one that starts an automation or makes a document. "Send the confirmation for booking BK-2026-2001." The assistant shows the button of that record in the chat. **You press it.** The assistant never does, and it does not know whether you did.

- You see only buttons that you may press on the record card itself, for this record.
- When two different buttons of the record have the same name, the chat shows both. Next to each stands its place on the card: the section, and the layout when there are several.
- A button that asks for a confirmation asks here too.
- A button that deletes the record is not shown. Ask the assistant to delete the record: that card has **Undo**.
- What a button sends cannot be taken back in the chat.

![A proposed change to a booking, waiting for Apply or Reject](../../../screenshots/admin-assistant-change.png)

## Help me build

The mode **Help me build** is for owners and designers. Describe what you need: "Build a page with open damage reports and a tile that counts them." The assistant looks at your tables and pages and makes a proposal card.

| Button | What it does |
|---|---|
| **See preview** | Opens the proposal with a picture before and after |
| **Open** | Opens a proposal that is already decided |
| **Review** | Stands above the chat when proposals wait for a decision |

You can ask for a whole small app in one sentence: "We keep losing tools. Build us a table for them, who has which tool, and a page in the menu." The assistant then makes one proposal with the tables, fields, the page, the menu entry and a few example records, and you approve once. See [A whole small app in one proposal](ai.md#a-whole-small-app-in-one-proposal).

Nothing changes until somebody applies it. After that, page changes are in the draft until you publish. The steps are in [AI proposals](ai.md#ai-proposals).

## Ask in a table

Where the designer switched it on, a table has a button with a spark. The same question box is in the search at the top. Describe the view you want, for example "overdue invoices from before December, largest amount first".

1. Type the description and press **Ask**, or Ctrl+Enter.
2. **Proposed view** shows the filters, sorting, grouping and columns it understood.
3. Press **Show** to use it now, for you only.

| Button | What it does |
|---|---|
| **Save as my filter** | **Keep this filter under "My filters"**: only you see it. See [User filters](../designer/user-filters.md). |
| **Add to page** | For designers: **Add it to the page draft for everyone** as a filter tab. Users see it after publishing. Sorting and columns are not included. |

![Building a view of Invoices from a sentence](../../../screenshots/admin-assistant-table.png)

It can use only fields you may see. Check the filters before you trust the numbers.

## When it does not answer

| Message | What to do |
|---|---|
| The AI assistant is turned off for this workspace | The owner switches it on in **Workspace → AI** |
| You have used all of today's AI requests | Wait until midnight, or ask the owner to raise the budget |
| This workspace has used all AI credits | AI comes back on the 1st of the next month |
| The AI assistant is not set up on this server yet | The person who runs the server adds a key: [Integrations](integrations.md#ai) |
| The AI service is busy | Wait a moment and send again |

A message may have up to 8000 characters. AI can be wrong. Open the linked records before you decide something important.
