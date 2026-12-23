<!-- covers:  -->
<!-- settings: components/widgetConfig/BadgesTab.jsx -->
# Badges

A badge is a small number on a section header, for example "Overdue 2". It stays there when the section is folded. People see that something needs attention before they open the section.

![Settings of the badge Overdue, and the badge on the header of the section Bookings](../../../screenshots/setup-badges.png)

## Add a badge

1. In Designer, click the header of a section. The setup window opens.
2. Go to the **Badges** tab and click **Add badge**, which adds a row to the list.
3. Choose the table. On a record card, choose the **Linked field** instead.
4. Choose what to count, add a filter, and type a label.

A section shows at most 10 badges. With 10, the button is grey.

## Settings

| Setting | What it does | Default |
|---|---|---|
| Table | On a page: the table that the badge counts. | Not set |
| **Linked field** | On a record card: the badge counts only records that are linked to the open record. A field of the type **Link** to table is needed. The list starts with **— select link field —**, which means that nothing is counted yet. | Not set |
| Type | What the number is: a count, a sum or another summary, or a calculation from several sources. It is the same editor as in the [stat tile](../widgets/stat.md). | Count |
| **Filter** | Counts only the records that match. All operators are in [Filters](filters.md). It appears when the table is known. | All records |
| **Appearance** | The icon and the label of the badge. Leave the label empty to show only the icon and the number. | Label only |
| **Rules** | Colours that depend on the number, for example red above 0. See below. | No rules |

## Arrange the list

- Drag the handle to change the order. The hint is **Drag to reorder**, and screen readers say **Drag to reorder badge** for the same handle.
- Click a row to open or fold it.
- **Duplicate badge** makes a copy right below the original and opens it.
- The bin deletes the badge.

A badge without a label is listed under the name of its icon, or as "unnamed".

## Colour rules

Rules are checked from top to bottom. The first rule that fits gives the colour. A rule can also make the badge blink, or hide it: **Hide when matched** removes the badge while the rule fits.

The most useful rule is: when the number is 0, hide the badge. A section without open tasks then shows nothing.

## Good to know

- The number follows the rights of the person who looks. Records that a role may not see are not counted.
- The user filters of the section do not change the number. It counts with its own **Filter** only.
- If several badges have only an icon, people cannot tell them apart. Give them labels.
- A click on a badge of a folded section opens the section. To open the list of records behind a number, use a [stat tile](../widgets/stat.md).
