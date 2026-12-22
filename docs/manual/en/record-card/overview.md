<!-- covers: feature:record:card -->
<!-- settings: widgets/recordWidgets/registry.js -->
# Record card

The record card is the view of one record that opens on top of your page. You design it once for a table, and every record of that table uses the same layout. It can show fields, linked records, buttons, comments, history and more.

![A record card opened on the right side of a page](../../../screenshots/feature-record-card.png)

## When to use it

- People need to see and edit one record in full.
- A table row has too little room for all the details.
- You want the actions for a record, such as Confirm or Cancel, next to its data.

## Add it

1. Open the **Record layouts and forms** window of the table. You can reach it with **Manage layouts** in a widget setup, or from **Workspace > Databases**.
2. On the **Layouts** tab, add a layout and press **Design**.
3. Press the pointer icon, **Open this layout when a row is clicked**. A table has one such layout.
4. In the setup of a table widget, open **Interactions** and switch on **Open record details**.

In Designer mode, the open card is also the layout designer. Click a field to set it up, or drag and resize it. Changes are saved automatically. Publish to make them live for users. See [the designer](../designer.md).

## Main settings

- A card is made of **sections**. Use **Add section** to add one. Each section has settings such as **Title & frame**, **Access**, **Visible**, **Buttons** and **Badges**.
- When the card has more than one titled section, a bar at the top jumps between them.
- The **+** button inside a section offers every field of the table and the widgets in the table below.
- Linked records can also be shown as [Chart](linked-chart.md), [Master detail](linked-master-detail.md) or [Pivot](linked-pivot.md).
- The strip at the top of the card holds fields and Text.

A card is 24 columns wide. The size is what a widget gets when you add it, in columns and rows. You can drag it to another size later.

![The + menu of a card section](../../../screenshots/card-add-widget-menu.png)

| Widget | What it is for | Size when added |
|---|---|---|
| **Field** | One field of the record. See [Field](field.md). | 12 × 4 |
| **Linked records** | The records linked to this one, in many shapes. See [Linked records](linked.md). | 24 × 12 |
| **Text** | Your own words mixed with values. See [Text](text.md). | 12 × 4 |
| **Buttons** | Actions for this record. See [Buttons](buttons.md). | 12 × 4 |
| **Stat** | One number about linked records. See [Stat](stat.md). | 6 × 6 |
| **History** | Who changed what. See [History](history.md). | 24 × 20 |
| **Comments** | A discussion about the record. See [Comments](comments.md). | 24 × 20 |
| **Signature** | A pad to sign with a finger. In beta. See [Signature](signature.md). | 8 × 6 |
| **Stages** | The progress of the record as steps. In beta. See [Stages](stages.md). | 24 × 6 |
| **Section Header** | The title bar of a section. Each section has one, so you do not add it by hand. See [sections](../designer/sections.md). | 24 × 4 |
| **Tabs** | Several groups of linked records in one place. Not in the **+** menu. See [Tabs](tabs.md). | 24 × 16 |

All widgets on a card have the tabs **Title & frame**, **Access** and **Visible**. They work as on a page: see [widgets](../designer/widgets.md) and [visibility](../designer/visibility.md). More about designing cards: [record layouts](../designer/record-layouts.md).

## Good to know

- Arrows at the top of an open card go to the previous or next record.
- You can copy a link to the record, and print it or save it as PDF.
- Press Esc to go back.
- Press Ctrl+Z in the designer to undo a change.
- Attached files open in a viewer. See [File previews](file-previews.md).
