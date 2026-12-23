<!-- covers: record:signature -->
<!-- settings: widgets/recordWidgets/SignatureWidget.jsx -->
# Signature

Signature is a pad on the card. A person signs with a finger or the mouse, and the drawing is saved as a picture in an attachment field of the record.

![A saved signature shown in a box](../../../screenshots/record-signature.png)

## When to use it

- A customer confirms that they received or returned something.
- A worker signs off a job on a phone or tablet.

## Add it

1. Make sure the table has an attachment field.
2. In the record layout designer, press **+** and pick **Signature**.
3. In **Data Source**, choose the **Attachment field**.

Signature is in beta, so the **+** menu offers it only on the beta channel. Once it is on a card, it works for everybody.

## Main settings

![The setup of a signature pad](../../../screenshots/card-signature-setup.png)

| Setting | What it does | Default |
|---|---|---|
| **Attachment field** | Where the picture is stored. Required. | not set |
| **A new signature** | **replaces the previous one**, or **is added next to the previous ones**. | **replaces the previous one** |
| **Pen width (px)** | How thick the line is, from 1 to 8. | 2.2 |
| **Viewers may sign** | When off, the stored signature is shown but the pad is not. | on |
| **Roles that can sign here** | Limits who may sign. | everybody |

**Title & frame**, **Display**, **Access** and **Visible** work as on other widgets.

## On the card

Draw in the box marked **Sign here** with a finger, a pen or the mouse.

| Button | What it does |
|---|---|
| **Save** | Stores the picture in the attachment field: **Save the signature on this record**. |
| **Clear** | **Clear the pad** and start again. |
| **Cancel** | Closes the pad without a change: **Keep the stored signature**. |
| **Sign again** | **Draw a new signature** when one is already stored. |

## Good to know

- The picture is saved with a white background.
- Signing does not need the card to be in edit mode.
- The rules that say who may edit the attachment field still apply.
- With **replaces the previous one**, only the earlier signature is removed. Photos and other files in the field stay, also a file whose name only looks like a signature.
- edablo marks each signature it saves. A signature saved by an older version has no mark, so it stays in the field; delete it by hand if you do not need it.
