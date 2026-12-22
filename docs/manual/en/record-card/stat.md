<!-- covers: record:stat -->
# Stat

Stat shows one big number about the records linked to this record. It can count them or work out a sum, an average and more.

![A large number with the label below it](../../../screenshots/record-stat.png)

## When to use it

- A customer card should show how much was invoiced.
- An order should show how many items it has.

## Add it

1. The table needs a link field, or a lookup of a link field.
2. In the record layout designer, press **+** and pick **Stat**.
3. In **Data Source**, choose the **Linked field**.

Stat cannot be added to a form.

## Main settings

![The setup of a stat that adds up the linked invoices](../../../screenshots/card-stat-setup.png)

**Data Source**
- **Linked field**: which linked records to count.
- **Type**: **Count** (default), **Summary** or **Multi**. In **Multi**, each source reads either the **Whole table** or "This record via" one of the link fields.
- For **Summary**: **Field** and **Summary type**, such as **Sum**, **Average**, **Median**, **Min** or **Max**.
- **Format**: how the number is written. **Auto (from field)** follows the field.

**Filters**
- **Tile filter**: count only the records that match.

**Display**, **Colours** and **Interactions**
- Set the size and position of the value, its colours and what a click does.

**Title & frame** also has the group **Frame and export**: the border of the tile, and whether it is printed.

The goal, the comparison, the sparkline, the number format and the colour rules work as on a page. They are described in [Stat Tile](../widgets/stat.md).

## Good to know

- A click on the number can open the list of exactly the records that were counted. This is not available for a lookup field.
- In the designer the tile may show **Scoped to the viewed record**. The value appears when you view the card as a user.
- If the link field is deleted, the tile says **This link field no longer exists**.
