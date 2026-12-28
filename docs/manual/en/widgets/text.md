<!-- covers: widget:text -->
# Text

The Text widget shows a heading or an explanation. On a page the words are fixed. On a [record card](../record-card/text.md) the text can change with the record: it takes in values of its fields, functions and conditions.

![Text block that introduces a dashboard](../../../screenshots/widget-text.png)

## When to use it

- To explain what a page is for.
- To give short instructions next to the data.

## Add it

1. Add **Text** to the page. See [Designer](../designer.md).
2. Open its setup and write the **Title** and the **Description**.

## Settings

![The setup of a text widget](../../../screenshots/setup-text-frame.png)

**Title & frame**

| Setting | What it does | Default |
|---|---|---|
| **Title** | The heading, with an optional icon. | empty |
| **Description** | The text itself. You can use bold, italic and links. | empty |
| Size, alignment and visibility | For the title and the description separately. | |
| **Frame** | None, Border or Card. | |
| **Background** | The colour behind the text. | none |
| **Include in PDF export** | Prints the text when the page is saved as PDF. | on |

Details of these settings are in [widgets](../designer/widgets.md).

**Buttons** adds action buttons under the text, for example a link to a price list. See [buttons](../designer/buttons.md). **Access** and **Visible** choose who sees the text and when. See [visibility](../designer/visibility.md).

## Good to know

- Point at the text to see the copy button.
- If you give the widget a fixed height, long text scrolls.
- On a page the text is the same for everybody and does not read data. To show values that change, put the Text on a record card: "Booked for {{Customer}} until {{To}}". See [Text on a record card](../record-card/text.md).

![Above: what you type. Below: what the card shows for one booking](../../../screenshots/tile-text.png)
