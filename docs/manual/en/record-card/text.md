<!-- covers: record:text -->
<!-- settings: components/widgetConfig/RecordTextAi.jsx -->
# Text

Text shows your own words mixed with values from the record. For example, a sentence can name the customer and the dates.

![A sentence built from the values of a record](../../../screenshots/record-text.png)

## When to use it

- You want a short summary in plain words.
- A section should read like a simple document, for example a confirmation.
- You want instructions or action buttons on the card.

## Add it

1. In the record layout designer, press **+** and pick **Text**.
2. In **Title & frame**, type your text in **Description**.

## Main settings

![A text with values from the record](../../../screenshots/card-text-setup.png)

- **Insert field…** puts a field into the text. It is written as a code with the number of the field, such as {{field_20558}}, and **Preview** shows the value. Renaming the field later does not break the text.
- **Add function…** changes the last value, for example **unique** or **sort**. After a condition this is the last field in the text, not `{{end}}`. See [functions](#functions-for-values).
- **Preview:** shows the text for the record open in the designer. **Bold** and *italic* marks are shown as they will look, not as asterisks.
- **Height**: **Auto** grows with the text. **Fixed** keeps one size.
- **Buttons**: an optional row of actions. See [Buttons](buttons.md).
- **Access** and **Visible**: who sees it and when. See [visibility](../designer/visibility.md).
- Title, size, alignment and frame work as in the [Text widget](../widgets/text.md) on a page.

### Let AI write the text

**AI assist**, above **Description**, writes the text from your own words. It is there for owners and designers.

![A proposal from AI, with the text for the open record](../../../screenshots/card-text-ai.png)

1. Press **AI assist** and say what the text should show. For example: "Say which machine the customer has and until when. If there is no address, say they collect it."
2. Press **Generate**. You get a **Proposal**. Nothing on the card has changed yet.
3. **For the open record:** shows what the card will say for the record open in the designer. **Text with fields:** shows the same text with its fields, conditions and functions.
4. **Accept** puts the text into **Description**. **Discard** drops it. **Regenerate** asks for another version.

- When there is a text already, AI changes only what you ask for, for example "make it shorter". The rest stays as it is.
- **Undo AI change** brings back the text from before. It is there until you change the text yourself.
- **Explain** says in one to three sentences what a text shows. It changes nothing.
- AI uses only the fields of this table and only the conditions and functions listed below. When you ask for a field that does not exist, or for a condition such as "if the date has passed", it says so and writes nothing.
- AI sees the names of the fields, their types and their options. It does not see the values of your records.
- The text is written in the language you ask in.

### Conditions

A condition shows a text only for some records: `{{if Deposit}} Deposit paid {{else}} No deposit {{end}}`. You can also write `{{if not Deposit}}`, `{{if Status = "Out"}}` and `{{if Status != "Out"}}`. More in [widgets](../designer/widgets.md).

### Functions for values

A function stands after the field, behind a vertical line. You can use several, one after another. Example: `{{Machines | unique | sort | join(", ")}}` shows each machine once, in order, with commas between. **How tokens work** shows the list in the panel.

| Function | What it does |
|---|---|
| `unique` | Drops repeated values |
| `sort`, `sort(desc)` | Orders the values from A to Z or by number, or the other way round |
| `join(", ")` | Puts the values in one line with the sign you give between them |
| `lines` | One value per line |
| `count` | How many values there are |
| `first`, `last` | Only the first or the last value |
| `upper`, `lower` | Capital or small letters |
| `default(text)` | The text to show when the field is empty |
| `replace("from", "to")` | Swaps a part of the text in every value |

## Good to know

- Numbers and dates look as set in the field itself. Change that under **Edit field…**.
- Text can be put in the strip at the top of the card.
- The same text is printed when you save the record as PDF.
- A token cannot reach into other tables. Lookups and rollups of this table work.
