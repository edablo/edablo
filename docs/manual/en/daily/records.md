<!-- covers:  -->
<!-- settings: components/LinkedRecordPicker.jsx, components/RichTextEditor.jsx, components/AiExtractModal.jsx, components/table/PublicLinkModal.jsx -->
# Working with records

This chapter shows how to add, open and change a record, how to link records, and how to send a link to a person without an account.

## Add a record

| Way | What happens |
|---|---|
| **Create record** in the toolbar | Opens a form with the important fields. |
| **Add row** under a table | Adds an empty row that you fill cell by cell. |
| **Insert row above** or **Insert row below** in the [row menu](table.md#menu-of-a-row) | Adds an empty row in this place. |
| **Duplicate** in the row menu | Copies a record. Change what is different. Fields that you may not see or may not edit stay empty in the copy. |
| **New record** in a link field | Adds a record of the linked table and links it. |

You see only the ways that the designer allows for your role.

## Open a record

Click the icon **Open record** at the start of a row, or click a card. The record card shows all details, files, comments and the history. What it contains is decided by the designer. See [Record card](../record-card/overview.md).

A link to an open record can be copied from the address line of the browser and sent to a colleague. The colleague sees only what their role allows. The Back button of the browser closes the record.

## Edit every kind of field

A click on a value opens its editor. Changes are saved at once.

| Field | How to edit it |
|---|---|
| Text, email, phone | Type. **Enter** saves, **Esc** cancels. |
| Long text | Type. **Enter** can make a new line; click outside to save. |
| URL | Click to edit. To open the address, use the small arrow that appears on hover. |
| Number | Type with your decimal sign. A text that is not a number is ignored, and the old value stays. |
| Duration | Type hours and minutes, for example 2:30. |
| Rating | Click a sign. Click the same one again to clear it. |
| Boolean | Click the box. |
| Date | Choose a day in the calendar or type it in the shown order. Days that are not allowed are grey. Delete the text to clear the date. |
| Date with time | Choose the day and the time, then confirm. One button sets the current time. |
| Single select | Choose an option. "clear" at the top empties the field. Grey options are stages that your role cannot choose now. Hover one to read why. |
| Multiple select | Check several options. "clear all" empties the field. |
| People | Check one or more names. |
| Link to table | See [Link records](#link-records). |
| File | See [Files](files.md). |
| Location | See [Location and maps](location.md). |
| Checklist | See [Checklists](#checklists). |
| Formula, lookup, rollup, count and other computed fields | Cannot be changed here. Change the fields or records that they read. |

If the designer allows it, you can type a new option in a select field and add it, or change the list. See [Adding options](../database/field-rules.md#adding-options-and-records-from-a-picker).

### Checklists

A checklist holds small steps in one field. In a table, click the cell to open the list. In a record, the list is always open.

- Click the box to tick an item. Click its text to change it.
- Type in **Add item** and press **Enter**. Paste several lines to add several items at once.
- Drag the handle on the left to change the order. The cross on the right deletes an item.
- **Hide completed** hides the ticked items on your screen. They stay in the list.

Changes save by themselves after a moment.

### Undo

**Ctrl+Z** takes back your last change, and **Ctrl+Shift+Z** repeats it. The arrow buttons in the top bar do the same. Undo works for cells, rows, links, files and orders that you changed yourself. It does not take back a record that you made with a form: delete that record instead.

## Link records

A link connects this record with a record of another table, for example a booking with a customer.

![Picker with three linked bookings at the top](../../../screenshots/daily-link-picker.png)

1. Click the small chain icon in the link field. In a table it appears when you hover the cell. A window with a search box opens.
2. Type any words from the name. Their order, capital letters and accents do not matter.
3. Click a record to link it. Click a linked record to remove the link.
4. If the field takes several records, click **Done** when you are ready.

| Control | What it does |
|---|---|
| **List**, **Cards** | Change between a simple list and small cards with more details. |
| **Matched in other fields** | Records whose name does not contain your text, but another field does, for example the phone number. |
| **New record** (plus) | Opens a form for a new record of the linked table. After saving, it is linked. Shown only if it is allowed. |
| Add and your text in quotes | Appears when no record has exactly this name. Opens the same form with the name filled in. |
| Linked, with a number | The records that are linked now. Click the line to fold the list. |
| **Clear** | Removes the link. For fields with one record. |
| **Clear all** | Removes all links. For fields with several records. |
| **Remove** on a chip | Removes one link without opening the list. |
| **Cancel** | Closes a question and changes nothing. |
| Corner of the window | Changes its size. The panel remembers it. |

Removing a link does not delete the record.

**No access** in place of a name means: **Your role cannot see the linked table**. You cannot change such a link.

### Suggestions from AI

If the designer switched it on and the search finds nothing, AI looks for records that fit your text, for example "small excavator up to 2 tons". You see one of these titles:

- **Matching by parameters...** while AI is looking,
- **Matches by parameters** above records that fit,
- **No exact match - suggestions** above records that are only similar.

## Formatted text

Some long texts have formatting. Click the text to open the toolbar.

![Toolbar for formatted text](../../../screenshots/daily-richtext-toolbar.png)

| Button | What it does |
|---|---|
| **Bold**, **Italic**, **Underline**, **Strikethrough** | Change the look of the marked text. |
| **Heading 1**, **Heading 2**, **Paragraph** | Make a big title, a small title or normal text. |
| **Bullet list**, **Numbered list** | Make a list with dots or with numbers. |
| **Align left**, **Align centre**, **Align right** | Move the text to a side or to the middle. |
| **Insert link** | Asks for the address and makes a link of the marked text. The link opens in a new tab. An address that is not a web page, an e-mail (`mailto:`), a phone number (`tel:`) or a page of the panel is not used. |
| **AI** | The hint says **AI assist — improve or write**. AI changes or writes the text. |

When you paste text from a web page or Word, edablo keeps simple formatting and removes the rest.

### Write with AI

1. Click **AI** in the toolbar.
2. Choose a ready task from the table below. Or write your own wish, for example "translate to English", and press **Ctrl+Enter**.
3. Read the proposal. Accept puts it into the field. You can also ask for another version or discard it. The field does not change before you accept.

| Task | What it does |
|---|---|
| Improve | Makes the text clearer and smoother. The meaning and the concrete values stay. |
| Fix grammar | Corrects only spelling, grammar and punctuation. |
| More professional | Changes the tone to a business one. |
| Shorten | Makes the text shorter and keeps the key information and values. |

If the field is empty, the ready tasks are switched off. Describe what to write instead, for example "a short professional quote intro".

## Let AI fill a record

If the designer set it up, the menu of a row has AI actions:

![Values that AI found in a file, before they are saved](../../../screenshots/daily-ai-extract.png)

| Action | What it reads |
|---|---|
| **AI extract** | A file of the record, for example an invoice. The window has the title **AI extract**. |
| **AI fill fields** | The source of each field that has [AI fill](../database/field-rules.md#ai-fill): a file or other fields of the record. All these fields of the table are filled at once. The window has the title **AI fill**. |

1. Choose the action. Wait while AI reads.
2. Compare the old and the new values. Uncheck the ones that you do not want.
3. Click the button that applies the values, or **Cancel**.

If AI finds nothing for a field, the line says "No value found in source". All values are saved together, so one **Ctrl+Z** takes them all back. How to set it up: [AI extract](../designer/ai-extract.md).

## Public links

A public link lets a person without an account change one record or send you new records. Example: a customer confirms the delivery address, or reports damage on a machine. The designer decides who may make such links.

Right-click a row and choose **Public link**.

![Window that makes a link for one booking](../../../screenshots/daily-public-link.png)

### Make a link

1. Choose what the link is for:

   | Choice | What the person can do |
   |---|---|
   | Update this row | See and change chosen fields of this record. |
   | Collect new rows | Send new records into this table. |

2. Choose what the person sees:

   | Choice | What it means |
   |---|---|
   | **Designed form** | A form made by a designer. Choose it under **— pick a form —**. A form marked "not published" cannot be used yet. |
   | **Pick fields manually** | You choose the fields that the person can change, the fields that they can only read, and values that are filled in already. To fill in a value, choose the field at **— field —**, type the value and click the plus. |

3. Set the limits:

   | Setting | What it does | Default |
   |---|---|---|
   | **Expires** | The link stops working after **1 day**, **3 days**, **7 days** or **30 days**. | 1 day |
   | **Single use** | The link works for one answer only. For the update of a row. | On |
   | **Max submissions** | How many records can be sent. For collecting rows. Empty means no limit. | No limit |
   | **Max per day** | How many records can be sent in one day. For collecting rows. When the day is full, the page asks people to come back tomorrow. | 200 |
   | **Require sign-in** | Only people with an account can open the link. | Off |
   | Label | A text of up to 120 characters that the person sees. | Empty |

4. Click **Create link**. The panel shows the new address.
5. Click **Copy** and send the link. **Create another** starts again.

### Links that exist

The same window lists earlier links with their state, the number of answers and the end date: under **Existing links for this row**, or under **Existing collect links for this table** when you collect new rows.

- **Copy link** copies it again.
- **Revoke** stops it at once. The person then sees that the link is not valid.

### Good to know about public links

- Everybody who has the link can use it. Send it only to the right person.
- The person sees only the fields that you chose, nothing else from the panel.
- A link to update a row works as long as the person who made it can see that row.
- Required fields and other [rules for values](../database/field-rules.md) work here as well.
