<!-- covers:  -->
<!-- settings: components/widgetConfig/AiExtractTab.jsx -->
# AI Extract

AI Extract reads a document or some fields of a record and fills in other fields. Example: you upload a supplier invoice as PDF, and the number, the date and the amount are filled in for you. You see the result before anything is saved.

The designer sets it on the **AI Extract** tab of the setup window. It works in tables and lists.

![AI Extract settings of the table Documents](../../../screenshots/setup-ai-extract.png)

## Before you start

- AI must be switched on for the workspace. See [AI](../administration/ai.md). Each extraction uses your AI budget.
- The widget must have a table.
- For documents, the table needs a file field.

## Set it up

1. Open the setup window and go to **AI Extract**.
2. Choose the **Source** and the fields that belong to it.
3. Click **Add mapping**. Choose a target field and write what the AI should look for.
4. Repeat step 3 for every field that you want to fill.

There is no switch. The command appears in the row menu as soon as the source and one mapping are set. To end it, remove the mappings.

## Settings

| Setting | What it does | Default |
|---|---|---|
| **Source** | **Attachment** reads a PDF or a picture. **Other fields** reads the text of fields in the same record, for example an email that was pasted into a text field. | **Attachment** |
| **Model** | How clever and how expensive the AI is. **Haiku (fast)** is the cheapest and good for simple documents. **Sonnet** is a good balance. **Opus (best)** is for difficult documents and costs the most. | **Sonnet** |
| **Source attachment field** | The file field with the document. The list starts with **— select —**, and it is empty when the table has no file field. Only for the source **Attachment**. | Not set |
| **Context fields (what the AI reads)** | The fields that the AI reads. Tick at least one. Files, links, multiple selects and passwords are not offered. Only for the source **Other fields**. | None |
| **What to extract** | The list of mappings: a target field and an instruction for each. | Empty |
| **Add mapping** | Adds a target field to the list. | |
| **Remove** | Takes a mapping out of the list. The field itself stays. | |
| **Auto-run** | Fills the fields without a click when the source changes. See below. | Off |

### Target fields

You can fill text, long text, number, date, single select, multiple select, link, email, URL and phone number. Calculated fields cannot be targets.

### Write good instructions

The instruction tells the AI what to look for. Write it as for a new colleague:

- "Invoice number. It stands at the top right, next to the date."
- "Total amount with tax, without the currency."
- "The name of the supplier, as in the letterhead."

You do not need to explain formats. Dates and numbers are converted for you. In the window, a date is shown in the format of its field, for example 21/09/2026. For a select, only existing options are used. For a link, only existing records are used, and the AI chooses from the first 200 records. A new option or record is never made.

## Use it

![Suggested values before they are saved](../../../screenshots/daily-ai-extract.png)

1. Right-click a row and choose **AI extract**.
2. Wait a few seconds. A window shows the old and the new value for each field.
3. Remove the tick from values that are wrong.
4. Click **Apply**. All ticked values are saved at once. **Ctrl+Z** takes them all back.

If the AI does not find a value, it says so, and the field stays as it is.

## Auto-run

With **Auto-run** the fields are filled when somebody changes the source in the panel, for example uploads a document.

- It fills only empty fields and fields that the AI filled before. What a person typed is never overwritten.
- Fields that the person may not edit are left out.
- If the source changes again within 15 seconds, it does not run twice.
- The page must be published. In the draft nothing runs by itself.
- Changes from outside, such as an import by another system, do not start it.

## Good to know

- If a field holds several files, only the first one is read.
- A document can have at most 25 MB.
- One extraction fills at most 25 fields.
- An instruction has at most 4,000 characters.
- The AI can make mistakes. Check amounts and bank details yourself.
- To let one field fill itself in every widget, use **AI fill** in the field editor instead. See [Fields](../database/fields.md).
