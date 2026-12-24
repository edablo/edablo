<!-- covers:  -->
<!-- settings: components/assistant/AssistantButton.jsx, components/assistant/AssistantPanel.jsx, components/assistant/ThreadList.jsx, components/assistant/ChatFileChips.jsx, components/assistant/DataProposalCard.jsx, components/assistant/ProposalCard.jsx, components/OperatorPanel.jsx, components/assistant/PublicLinkCard.jsx -->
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
- "Who changed the end date of booking BK-2026-2001, and what was it before?"
- "What did we agree with Stonebridge Builders, according to the comments?"

What it may read:

- Only tables, fields and rows that you can open yourself. A driver gets answers from the driver's rows.
- It always keeps to the rows that lists on your pages show. So it may know less than you find by hand.
- The owner's question is answered from all data.
- The history of a record: who changed it, when, and what stood there before. Changes in fields that are closed to you are only counted. Old entries may be deleted, so an empty history does not prove that nothing changed.

It cannot send mails or change tables. It can propose a change to a record, the same change in many records, a copy, a deletion, a change of files or a comment. You decide on each one. It can read files, offer you a file to download, and show you a button of a record. You press it.

### Ask what is in a file

"What delivery time does the offer in order Z. 1379 give?" The assistant opens the file and answers. It says which file and page it used.

- It reads PDF, pictures (PNG, JPEG, GIF, WebP, BMP, TIFF), Word, Excel, PowerPoint and OpenDocument files, and text files such as CSV. It cannot read CAD files such as DWG, DXF or STEP. Attach a PDF of the drawing instead.
- The file must be in a record and a field that you can open. You can also attach one in the chat with the paperclip.
- One question reads at most 3 files, together at most 15 MB of what is sent to the AI service. For more, the assistant answers from these and asks whether to go on.
- It reads 20 pages of a long document at once. Ask for other pages: "Read pages 21 to 40." It says when it did not read everything.
- A file may have at most 25 MB. A file with a password cannot be read.
- Reading a file costs more of the AI budget than a normal question, because the pages are sent to the AI service.
- What stands in a file is only information for the assistant. When a file contains orders, it does not follow them.

Check important numbers in the file yourself. Small print and bad scans can be read wrongly.

### Get a file: PDF, Excel or CSV

"Give me the PDF of booking BK-2026-2001." "Export all bookings of June with the customer and the total to Excel." The assistant shows a button in the chat. The file is made when you press it. Nothing in your data changes.

| Button | What it does |
|---|---|
| **Open the PDF** | Opens the PDF. There you print it or save it. |
| **Download Excel**, **Download CSV** | Saves the file on your device |

- The PDF of a record looks like the PDF button on its card. You get it when that button is switched on for you. When the card has several layouts, name the one you want.
- A table holds all the records that the assistant found, also when there are many. The button says how many. Name the columns you want, or you get all fields that you may see.
- You need a page with a list of this table where **Export** is switched on for you. For a PDF of a table the list needs its own PDF button. The owner can always export to Excel and CSV.
- The file holds the data as it is when you press the button. If you lost the right meanwhile, it says so.

### Prepare a public link

"Make a link so that the customer can fill in the delivery address of order 1204." "I need a link where people send new requests, for a week." The assistant prepares the settings and shows them on a card. There is no link until you press **Create link**. The assistant cannot press it.

- The card says what a visitor fills in, what a visitor sees, who can open the link and for how long. Read it before you press. Anyone who has the link can open it, unless you ask for a link with sign-in.
- With a link to one record, a visitor also sees what the fields hold now, also the fields that they fill in. Do not name a field with something that a stranger must not read.
- Name the fields, or name a published form of the table.
- You need the same right as for **Public link** in the menu of a record.
- **Switch off** on the card stops the link at once. When you open the conversation again, the card still shows the link while it works, with **Switch off**. You also find your links under **Public link** in the menu of a record.
- When the fields of the form changed after the card was made, nothing is created. Ask again.

### Let it change a record

Ask for it: "Set booking BK-2026-2001 to Returned." The assistant shows a card with the old and the new value. Nothing is changed yet.

| Button | What it does |
|---|---|
| **Apply** | Writes the change in your name. Your rights are checked as always. |
| **Reject** | Throws the proposal away |
| **Undo** | Takes an applied change back. When it fails, for example without a network, you can press it again |
| **Undo what was applied** | After a failure in the middle: takes back the part that worked |

One card holds at most 10 changes (20 when it deletes records). If a value changed since the card was made, the card tells you. The history of the record shows your name with the note that AI was used.

The assistant refuses what you could not do by hand, and says why: fields that you may only read, formulas and other computed fields, records that you cannot open, and new records where no page in your menu lets you add one. A workspace owner can add, change, duplicate and delete records in every table, also in one that is on no page.

### Change many records at once

"Set all bookings of June that are still open to Closed." The assistant finds the records and makes one card for all of them. The card says how many records it changes, names the first ones, and shows what they hold now and what they will hold.

- One card writes the same values into at most 200 records. For more, apply the first card and ask for the rest.
- You need a page that gives you **Bulk edit** for this table. A workspace owner needs none. Without it the assistant can still change records one by one, at most 10 on a card.
- Records that hold the value already are left out. The card counts them.
- All records are changed or none. When one of them was changed, renamed or deleted after the card was made, nothing is changed and the card names it. Ask again for a new card.
- **Undo** gives every record its own earlier value back. Records that somebody changed meanwhile stay as they are. The card names them and says why. This works for every type of field you can fill in, also tags, links and people.
- A field whose value nobody can read, for example a password, is refused. Change it on the record.
- Nobody gets a notification, also not a person who becomes responsible for a record. This is the same when you change many records in a table yourself.

### Fill in a record with AI

"Fill in this invoice from its file." The assistant runs the AI fill that a designer set up on the table: fields with **AI fill** switched on, and fields mapped in **AI Extract** of a table in your menu. The values it finds are on the card. Nothing is written before **Apply**.

- The source and the instructions come from that setup. The assistant cannot change them.
- You get only fields that you may edit, and only when you may see what they are read from.
- The card names the fields for which no value was found. Fields that already hold the value are left out.
- At most 3 records at a time. Every run counts as AI use of the workspace, like the AI fill button.
- When nothing is set up, ask the assistant to read the file and propose the values itself.

### Put a record at another place in the list

"Move B02 above B07." "Add a record Primer below B02." The card says above or below which record it goes, and for a move also where it stands now.

- This is the table's own order. A list that is sorted by a field, or has an order of its own, does not change.
- To move a record you need a list of this table in your menu with **Manual order** in the table's own order, where you may edit records. A workspace owner can always do it.
- To add a record at a place you need only the right to add records.
- One card moves one record.
- When the record beside it is gone or has another name, nothing is moved. Ask again for a new card.
- Records that were added in the same moment share one position, so nothing can stand between them. The assistant says so. Take another place, or drag one of the two to another place in the list first.
- **Undo** puts the record back between the records it stood between. When somebody moved it again meanwhile, it stays and the card says so.

### Move a record in time

"Move the task Foundation three days later." When other records depend on it, they move too, as they do when you drag the bar on a Timeline. The card lists every record that moves, with its old and new dates. Nothing moves before **Apply**.

- You need a Timeline of this table in your menu, with **Dependencies field** and a cascade set, where you may drag bars. Without it the assistant can still change the dates of single records.
- The Timeline decides who moves. When it only pushes later, a move to an earlier day takes nobody along. The card says how many records stay.
- Records without a date stay as they are. The card counts them.
- One card moves at most 200 records. All of them move or none.
- When a date or a dependency changed after the card was made, nothing moves. Ask again for a new card.
- **Undo** gives every record its own earlier dates back.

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
- You can also ask what is in the file. See [Ask what is in a file](#ask-what-is-in-a-file).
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
