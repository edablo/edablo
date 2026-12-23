<!-- covers: record:tabs -->
<!-- settings: widgets/recordWidgets/TabsWidget.jsx -->
# Tabs

Tabs puts several groups of linked records in one place. Each tab shows one link field, as a list or a table.

![Two tabs, Handovers and Invoices, over a table of linked records](../../../screenshots/record-tabs.png)

## When to use it

- A record has several kinds of linked records, such as documents, invoices and deliveries.
- You want to save room on the card.

## Add it

Open the record card in the designer and click **+**, then choose **Tabs**. It is not offered on a form, because the linked records belong to a saved record. See [Record card](overview.md).

## Main settings

![The setup of two tabs, Handovers and Invoices](../../../screenshots/card-tabs-setup.png)

The tabs are set up in **Title & frame**. **Add tab** adds a tab at the end. **Remove tab** deletes one. For each tab:

| Setting | What it does | Default |
|---|---|---|
| **Linked field** | Which linked records the tab shows. | not set |
| **Tab label** | The name of the tab. | name of the field |
| **Display** | **List** shows the names of the records. **Table** shows columns. | **List** |
| **Visible fields** | The columns of a table tab. | all fields |
| **Attachments panel** | Shows files of the linked records next to them, under the title **Attachments**. | off |
| **Attachment field** | Which files the panel shows. | not set |
| **Mode** | **Thumbnails** shows small pictures. **List** shows file names. | **Thumbnails** |
| **Position** | The panel is on the **Right** or on the **Left**. | **Right** |

## Good to know

- Click a linked record to open it on top of the current one. This works only when its table has a card layout that opens on row click.
- An empty tab says **No linked records.**
- To add one link field with many view types, use [Linked records](linked.md).
