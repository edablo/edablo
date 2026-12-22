<!-- covers: widget:text -->
# Text

The Text widget shows a fixed heading or explanation on a page. It does not need a table.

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
| **Description** | The text itself. It supports simple formatting such as bold, italic and lists. | empty |
| Size, alignment and visibility | For the title and the description separately. | |
| **Frame** | None, Border or Card. | |
| **Background** | The colour behind the text. | none |
| **Include in PDF export** | Prints the text when the page is saved as PDF. | on |

Details of these settings are in [widgets](../designer/widgets.md).

**Buttons** adds action buttons under the text, for example a link to a price list. See [buttons](../designer/buttons.md). **Access** and **Visible** choose who sees the text and when. See [visibility](../designer/visibility.md).

## Good to know

- Point at the text to see the copy button.
- If you give the widget a fixed height, long text scrolls.
- The text is the same for everybody and does not read data. To show a value from a record, use a [field on a card](../record-card/field.md).
