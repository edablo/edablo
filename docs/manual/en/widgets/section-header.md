<!-- covers: widget:section_header -->
<!-- settings: widgets/SectionHeader/SectionTitle.jsx, widgets/SectionHeader/index.jsx -->
# Section Header

A Section Header is the title bar of a group of widgets. People can fold the group away to keep a long page tidy.

![Section header with a title and a description](../../../screenshots/widget-section-header.png)

## When to use it

- To split a long page into named parts.
- To give several widgets one shared filter or one shared PDF.

## Add it

On a page, every section has its own header, so you do not pick it in the **Add widget** window.

1. Add a section. See [sections](../designer/sections.md).
2. In Designer, click the section header to open **Page section**.
3. Type a **Title**.

## Settings

![The Title & frame tab of a section](../../../screenshots/setup-section-header-frame.png)

**Title & frame**

| Setting | What it does | Default |
|---|---|---|
| **Title** | The name of the section, with an optional icon. It can be shown, hidden or shown only as an information icon. | empty |
| **Description** | A text under the title, with the same three choices. | empty |
| **Default state** | **Expanded** or **Collapsed** when the page opens. | **Expanded** |
| **Frame** | None, Border or Card around the whole section. | |
| **Background** | The colour behind the section. | none |

**Other tabs**

| Tab | What it does |
|---|---|
| **User Filters** | Choose a **Filter source** table. Its tabs and dropdowns filter every widget in the section that reads this table. See [user filters](../designer/user-filters.md). |
| **Badges** | Small numbers on the header, such as a count or a sum, with their own colour rules. Up to 10. See [badges](../designer/badges.md). |
| **Buttons** | Action buttons on the header. See [buttons](../designer/buttons.md). |
| **Interactions** | Printing and saving the section as PDF. See [print and export](../designer/print-export.md). |
| **Access** and **Visible** | Who sees the section and when. See [visibility](../designer/visibility.md). |

![Filter tabs and badges of the section Reports, with the User Filters tab open](../../../screenshots/setup-section-header-filters.png)

## On the page

- The arrow reads **Expand section** or **Collapse section**. Click it to fold the group.
- When the title or the description is only an icon, the icons read **Show title** and **Show description**. Point at them or tap them to read the text.
- **Print or save this section as PDF** shows when the designer turned it on.

## Good to know

- Badges stay visible while the section is folded.
- Buttons and filters are hidden while the section is folded.
- Widgets on other tables are not changed by the section filters.
