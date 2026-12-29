<!-- covers: record:buttons -->
# Buttons

Buttons is a row of action buttons for the record. A button can open a web address, start a workflow, create a new record, delete this record or set field values.

![Four buttons: Hand over, Take back, Create invoice and Cancel](../../../screenshots/record-buttons.png)

## When to use it

- People repeat the same step, such as Confirm or Cancel.
- You want one press to fill in several fields.

## Add it

1. In the record layout designer, press **+** and pick **Buttons**.
2. Open its setup. The list of buttons is in **Title & frame**. Press **Add button**.

Buttons can also sit in a card section and in a [Text](text.md) widget.

## Main settings

![The setup of one card button](../../../screenshots/card-buttons-setup.png)

For each button:

- **Action**: **Open URL**, **Run webhook (n8n)**, **Create record (form)**, **Delete record** or **Set field values**.
- **Visibility**: **Visible** or **Hidden**.
- **Place**: **On the bar**, or in a dropdown that you made with **Add dropdown**.
- **Colour**: **Default**, **Orange**, **Blue**, **Green**, **Red**, **Purple** or **Dark**.
- **Roles**: which roles see the button.
- **Show when**: **Always** or **Conditional**, to show it only for records that match a rule.
- **Ask for confirmation** and **Confirmation message**: a question shown before the action runs.

For **Create record (form)**, choose the table and the **Form**. All settings of each action are in [buttons](../designer/buttons.md).

## Good to know

- **Delete record** asks for confirmation by default.
- A webhook address set for real use is called on every real press.
- The roles of a button are checked by the server too.
- Whoever may press a button may do all that it does, also change a field that is locked for them. See [buttons](../designer/buttons.md#who-may-press-may-do-all-that-the-button-does).
- A widget with no buttons shows **No buttons**.
